"""Owned, loopback-only development services using the existing application."""

import json
import os
from pathlib import Path
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

from backend.configuration import (
    ConfigurationError as NativeStartError,
    base_environment,
    component_environment,
    redact,
)


def check_port(port):
    with socket.socket() as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            raise NativeStartError(f"Loopback port {port} is unavailable; choose an explicit unused port.") from None


def spawn(command, cwd, environment):
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {
        "start_new_session": True,
    }
    return subprocess.Popen(command, cwd=cwd, env=environment, **options)


def stop_process(process):
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(process.pid, signal.SIGTERM)
    except OSError:
        print(f"Graceful stop failed for owned PID {process.pid}; terminating it.", file=sys.stderr)
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        print(f"Owned PID {process.pid} did not stop in time; forcing its process tree to exit.", file=sys.stderr)
        if os.name == "nt":
            script = (
                "$ErrorActionPreference='Stop'; "
                "function Stop-OwnedTree([int]$ownedId) { "
                "Get-CimInstance Win32_Process -Filter ('ParentProcessId = ' + $ownedId) | "
                "ForEach-Object { Stop-OwnedTree $_.ProcessId }; "
                "if (Get-Process -Id $ownedId -ErrorAction Ignore) { Stop-Process -Id $ownedId -Force } }; "
                f"Stop-OwnedTree {process.pid}"
            )
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def wait_ready(url, run_id, processes, timeout=60):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + timeout
    last_error = "no health response"
    while time.monotonic() < deadline:
        for name, process in processes:
            if process.poll() is not None:
                raise NativeStartError(f"{name} exited before readiness (code {process.returncode}).")
        try:
            with opener.open(url, timeout=1) as response:
                payload = json.load(response)
                if (
                    response.status == 200
                    and response.headers.get("X-Copilot-Native-Run") == run_id
                    and isinstance(payload, dict)
                    and payload.get("status") == "ok"
                ):
                    return
                last_error = "health payload or native-run identity did not match"
        except (URLError, OSError, ValueError) as error:
            last_error = type(error).__name__
        time.sleep(0.2)
    raise NativeStartError(
        f"Native health readiness timed out ({last_error}); check database/schema and child-process diagnostics."
    )


def run_native(root, config, *, migrate=False):
    environment = component_environment(config, "migration" if migrate else "api")
    port, api_port = int(config["WEB_PORT"]), int(config["API_PORT"])
    if migrate:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root,
            env=environment, capture_output=True, encoding="utf-8",
        )
        output = redact(result.stdout + result.stderr, config)
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        if result.returncode:
            raise NativeStartError(f"Explicit migration failed (code {result.returncode}); services were not started.")
        return 0
    vite = root / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.is_file():
        raise NativeStartError("Vite is missing; run npm --prefix frontend ci before starting.")
    node = shutil.which("node")
    if node is None:
        raise NativeStartError("Node.js is required for native frontend development.")
    check_port(port)
    check_port(api_port)
    from sqlalchemy.exc import SQLAlchemyError
    from werkzeug.serving import WSGIRequestHandler, make_server
    from backend.app import create_app

    class SafeRequestHandler(WSGIRequestHandler):
        def log_request(self, code="-", size="-"):
            self.log("info", "%s %s %s", self.command, urlsplit(self.path).path, code)

    processes = []
    server = None
    server_thread = None
    app = None
    previous_environment = os.environ.copy()
    with tempfile.TemporaryDirectory(prefix="copilot-native-") as temporary:
        run_id = uuid4().hex
        worker_environment = component_environment(config, "worker")
        keepalive_env = component_environment(config, "keepalive")
        heartbeat = Path(temporary) / "worker.heartbeat"
        worker_environment["WORKER_HEARTBEAT_PATH"] = str(heartbeat)
        os.environ.clear()
        os.environ.update(environment)
        try:
            app = create_app()

            @app.after_request
            def native_headers(response):
                response.headers["X-Copilot-Native-Run"] = run_id
                response.headers.setdefault("Referrer-Policy", "no-referrer")
                return response

            server = make_server("127.0.0.1", api_port, app, threaded=True,
                                 request_handler=SafeRequestHandler)
            server_thread = threading.Thread(target=server.serve_forever, daemon=True)
            server_thread.start()
            wait_ready(f"http://127.0.0.1:{api_port}/api/health", run_id, processes)
            frontend_environment = base_environment()
            frontend_environment.update(
                COPILOT_NATIVE_DEV="true", COPILOT_NATIVE_ENV_DIR=temporary,
                VITE_API_PROXY_TARGET=f"http://127.0.0.1:{api_port}",
            )
            processes.append(("frontend", spawn(
                [node, str(vite), "--host", "127.0.0.1", "--port", str(port), "--strictPort"],
                root / "frontend", frontend_environment,
            )))
            wait_ready(f"http://127.0.0.1:{port}/api/health", run_id, processes)
            print("Starting the platform worker; it may process existing Azure tasks even when PAT is disabled.")
            worker_process = spawn([sys.executable, "-m", "backend.worker"], root, worker_environment)
            processes.append(("worker", worker_process))
            processes.append(("keepalive", spawn(
                [sys.executable, "-m", "backend.keepalive"], root, keepalive_env,
            )))
            deadline = time.monotonic() + 60
            while not heartbeat.is_file():
                if any(process.poll() is not None for _, process in processes) or time.monotonic() >= deadline:
                    raise NativeStartError("Worker did not become ready; no overall startup success.")
                time.sleep(0.2)
            print(f"Native portal ready: http://127.0.0.1:{port} (Ctrl+C stops owned services)")
            print(
                f"PAT activation={config['PAT_ACTIVATION_AVAILABLE']}; "
                f"renewal={config['PAT_RENEWAL_AVAILABLE']}; worker=running."
            )
            while True:
                for name, process in processes:
                    if process.poll() is not None:
                        raise NativeStartError(f"{name} exited (code {process.returncode}); stopping this session.")
                if not server_thread.is_alive():
                    raise NativeStartError("The native API server stopped; stopping this session.")
                time.sleep(0.5)
        except (OSError, ValueError, RuntimeError, SQLAlchemyError) as error:
            raise NativeStartError(redact(error, config)) from None
        finally:
            cleanup_failed = False
            try:
                for _, process in reversed(processes):
                    try:
                        stop_process(process)
                    except (OSError, subprocess.SubprocessError):
                        cleanup_failed = True
                        print(f"Cleanup failed for owned PID {process.pid}.", file=sys.stderr)
            finally:
                if server is not None:
                    if server_thread is not None and server_thread.is_alive():
                        server.shutdown()
                        server_thread.join(timeout=5)
                    server.server_close()
                if app is not None:
                    app.extensions["db_engine"].dispose()
                os.environ.clear()
                os.environ.update(previous_environment)
            if cleanup_failed:
                raise NativeStartError("Owned-process cleanup failed; inspect the reported PIDs.") from None
