import logging
import io
import json
import os
import subprocess
import sys
import threading

import pytest

from backend.device_flow import DeviceFlowError
from backend.host_process import HostProcessError, run_host
from backend.sandbox_host import check_copilot_model_list, start_pat_host
from backend import copilot_model_probe


ENVIRONMENT_ID = "121c9144-9fd9-488b-b361-c13d788f319c"


@pytest.mark.parametrize(("authenticated", "models", "error", "expected"), [
    (True, [{"id": "test-model", "name": "Test Model"}], None, None),
    (False, [{"id": "test-model", "name": "Test Model"}], None, 31),
    (True, [], None, 33),
    (True, [{"id": "auto", "name": "Auto"}], None, 33),
    (True, [{"id": "test-model", "name": "Test Model"}], {"code": -32000, "message": "private-token"}, 32),
])
def test_model_list_probe_uses_fresh_cli_and_rejects_error_fallbacks(monkeypatch, authenticated, models, error, expected):
    def frame(request_id, result=None, rpc_error=None):
        body = json.dumps({
            "jsonrpc": "2.0", "id": request_id,
            **({"error": rpc_error} if rpc_error else {"result": result}),
        }).encode()
        return f"Content-Length: {len(body)}\r\n\r\n".encode() + body

    class Process:
        pid = 123456
        stdin = io.BytesIO()
        stdout = io.BytesIO(
            frame(1, {"protocolVersion": 2})
            + frame(2, {"isAuthenticated": authenticated})
            + frame(3, {"models": models}, error)
        )

        def wait(self, timeout):
            assert timeout == 5

    process = Process()
    observed = {}
    killed = []

    def popen(args, **kwargs):
        observed.update(args=args, **kwargs)
        return process

    monkeypatch.setattr(copilot_model_probe.shutil, "which", lambda _name: "/usr/bin/copilot")
    monkeypatch.setattr(copilot_model_probe.subprocess, "Popen", popen)
    monkeypatch.setattr(copilot_model_probe.os, "killpg", lambda pid, _signal: killed.append(pid), raising=False)
    monkeypatch.setattr(copilot_model_probe.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "synthetic-preset-token")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-other-provider")
    if expected is not None:
        with pytest.raises(copilot_model_probe.ProbeError) as failure:
            copilot_model_probe.probe()
        assert failure.value.code == expected
    else:
        copilot_model_probe.probe()
    assert killed == [process.pid]
    assert observed["cwd"] == observed["env"]["HOME"]
    assert not os.path.exists(observed["cwd"])
    assert observed["env"]["COPILOT_GITHUB_TOKEN"] == "synthetic-preset-token"
    assert "OPENAI_API_KEY" not in observed["env"]
    requests = process.stdin.getvalue()
    assert b"session.create" not in requests and b"session.send" not in requests
    assert b"private-token" not in requests and b"synthetic-preset-token" not in requests
    assert (b"models.list" in requests) is authenticated


@pytest.mark.parametrize("stdout,stderr,accepted", [
    ("copilot-model-list=passed\n", "", True),
    ("Test Model", "", False),
    ("copilot-model-list=passed", "private error", False),
])
def test_model_list_transport_requires_only_validated_evidence(stdout, stderr, accepted, caplog):
    class Client:
        def execute_command(self, sandbox_id, *, command, args, working_directory):
            assert sandbox_id == "original" and command == "python3" and working_directory == "/tmp"
            assert "models.list" in args[1] and "github_pat_" not in args[1]
            return {"stdout": stdout, "stderr": stderr}

    if accepted:
        check_copilot_model_list(Client(), "original")
    else:
        with pytest.raises(ValueError):
            check_copilot_model_list(Client(), "original")
    assert "private error" not in caplog.text


def test_model_list_rpc_error_takes_precedence_over_residual_models():
    body = json.dumps({
        "jsonrpc": "2.0", "id": 3,
        "result": {"models": [{"id": "test", "name": "Test"}], "error": "authorization failed"},
    }).encode()
    class Process:
        stdin = io.BytesIO()
        stdout = io.BytesIO(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
    with pytest.raises(copilot_model_probe.ProbeError) as failure:
        copilot_model_probe.rpc(Process(), 3, "models.list")
    assert failure.value.code == 32


def test_pat_remote_host_uses_transient_systemd_without_credentials():
    class Client:
        def execute_command(self, sandbox_id, *, command, args):
            self.call = sandbox_id, command, args
            return {"exitCode": 0}

    client = Client()
    start_pat_host(client, "sandbox-1", ENVIRONMENT_ID, "Example_SandBox_Env")
    sandbox_id, command, args = client.call
    assert sandbox_id == "sandbox-1" and command == "bash" and args[0] == "-c"
    assert "systemd-run" in args[1]
    assert "--property=Restart=on-failure" in args[1]
    assert "--host-environment Example_SandBox_Env" in args[1]
    assert "ahpEnvironment.allowCreatingNewSessions true" in args[1]
    assert "systemctl stop copilot-sandbox-121c91449fd9488bb361c13d788f319c.service" in args[1]
    assert "github_pat_" not in args[1]
    with pytest.raises(ValueError):
        start_pat_host(client, "sandbox-1", ENVIRONMENT_ID, "bad;name")


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        ("copilot-cli before=1.0.105 update=yes after=1.0.114\n", "before=1.0.105 update=yes after=1.0.114"),
        ("copilot-cli before=1.0.114 update=no after=1.0.114\n", "before=1.0.114 update=no after=1.0.114"),
        ("copilot-cli before=1.0.105 update=yes after=1.0.114\nnot-for-diagnostics\n", "evidence unavailable"),
    ],
)
def test_pat_host_logs_only_validated_version_evidence(caplog, stdout, expected):
    class Client:
        def execute_command(self, sandbox_id, *, command, args):
            return {"exitCode": 0, "stdout": stdout, "stderr": "not-for-diagnostics"}

    with caplog.at_level(logging.INFO, logger="backend.sandbox_host"):
        start_pat_host(Client(), "sandbox-1", ENVIRONMENT_ID, "Example_SandBox_Env")
    assert expected in caplog.text
    assert "not-for-diagnostics" not in caplog.text


@pytest.mark.skipif(sys.platform == "win32", reason="Requires a POSIX shell.")
@pytest.mark.parametrize(("stop_failure", "expected_exit"), [(False, 14), (True, 15)])
def test_pat_host_failed_initial_start_stops_service(tmp_path, stop_failure, expected_exit):
    class Client:
        def execute_command(self, sandbox_id, *, command, args):
            self.command = [command, *args]
            return {"exitCode": 0}

    client = Client()
    start_pat_host(client, "sandbox-1", ENVIRONMENT_ID, "Example_SandBox_Env")
    scripts = {
        "id": "echo 0",
        "copilot": """if [ "$1 $2" = "--no-auto-update --version" ]; then
  echo "GitHub Copilot CLI 1.0.114"
fi""",
        "sleep": "exit 0",
        "systemd-run": "exit 0",
        "systemctl": """case "$1:$*" in
  show:*LoadState*) echo not-found ;;
  show:*ActiveState*) echo activating ;;
  stop:*) touch "$MARKER"; exit "$STOP_EXIT" ;;
  *) exit 1 ;;
esac""",
    }
    for name, script in scripts.items():
        executable = tmp_path / name
        executable.write_text(f"#!/bin/sh\n{script}\n")
        executable.chmod(0o755)
    marker = tmp_path / "stopped"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "MARKER": str(marker),
        "STOP_EXIT": "1" if stop_failure else "0",
    }
    result = subprocess.run(client.command, env=env, capture_output=True, timeout=10)
    assert result.returncode == expected_exit
    assert marker.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Requires a POSIX shell.")
@pytest.mark.parametrize(
    ("before", "after", "update_exit", "expected_exit", "should_update"),
    [
        ("1.0.114", "1.0.114", 0, 0, False),
        ("1.0.105", "1.0.114", 0, 0, True),
        ("1.0.105", "1.0.105", 0, 18, True),
        ("1.0.105", "1.0.114", 1, 17, True),
        ("unrecognized", "1.0.114", 0, 18, False),
    ],
)
def test_pat_host_updates_and_rechecks_actual_cli(tmp_path, before, after, update_exit, expected_exit, should_update):
    class Client:
        def execute_command(self, sandbox_id, *, command, args):
            self.command = [command, *args]
            return {"exitCode": 0}

    client = Client()
    start_pat_host(client, "sandbox-1", ENVIRONMENT_ID, "Example_SandBox_Env")
    scripts = {
        "id": "echo 0",
        "sleep": "exit 0",
        "timeout": 'shift; exec "$@"',
        "systemd-run": 'touch "$HOST_STARTED"',
        "systemctl": """case "$1:$*" in
  show:*LoadState*) echo not-found ;;
  show:*ActiveState*) echo active ;;
  show:*SubState*) echo running ;;
  show:*MainPID*) echo "$TEST_PID" ;;
  *) exit 1 ;;
esac""",
        "copilot": """case "$1 $2" in
  '--no-auto-update --version') printf 'GitHub Copilot CLI '; cat "$CLI_VERSION" ;;
  'update ') touch "$UPDATED"; printf '%s\\n' "$UPDATE_VERSION" > "$CLI_VERSION"; exit "$UPDATE_EXIT" ;;
  *) exit 0 ;;
esac""",
    }
    for name, script in scripts.items():
        executable = tmp_path / name
        executable.write_text(f"#!/bin/sh\n{script}\n")
        executable.chmod(0o755)
    version = tmp_path / "version"
    version.write_text(before + "\n")
    updated = tmp_path / "updated"
    host_started = tmp_path / "host-started"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "CLI_VERSION": str(version),
        "UPDATED": str(updated),
        "UPDATE_VERSION": after,
        "UPDATE_EXIT": str(update_exit),
        "HOST_STARTED": str(host_started),
        "TEST_PID": str(os.getpid()),
    }
    result = subprocess.run(client.command, env=env, capture_output=True, timeout=10)
    assert result.returncode == expected_exit
    assert updated.exists() is should_update
    assert host_started.exists() is (expected_exit == 0)
    if expected_exit == 0:
        update = "yes" if should_update else "no"
        assert result.stdout.decode() == f"copilot-cli before={before} update={update} after={after}\n"
    else:
        assert result.stdout == b""


@pytest.fixture
def sandbox_home(tmp_path):
    home = tmp_path / "home"
    (home / ".copilot").mkdir(parents=True)
    return home


def test_host_configures_and_supervises_the_confirmed_cli_command(sandbox_home, capsys):
    program = (
        "import os,sys,time; "
        "assert 'GH_TOKEN' not in os.environ and 'AZURE_CLIENT_SECRET' not in os.environ; "
        "args=sys.argv[1:]; "
        "is_config=args == ['config','ahpEnvironment.allowCreatingNewSessions','true']; "
        "is_host=args == ['--no-auto-update','--host-environment','Example_SandBox_Env','--log-level','debug']; "
        "assert is_config or is_host; "
        f"print('Environment host started: Example_SandBox_Env\\nEnvironment ID: {ENVIRONMENT_ID}', flush=True) if is_host else None; "
        "time.sleep(30) if is_host else None"
    )
    cancelled = threading.Event()
    observed = []

    def started(environment_id):
        observed.append(environment_id)
        cancelled.set()

    result = run_host(
        sandbox_home, "Example_SandBox_Env", started, cancelled,
        executable=(sys.executable, "-u", "-c", program),
        source_environment={
            "PATH": os.environ.get("PATH", ""), "GH_TOKEN": "fake-secret", "AZURE_CLIENT_SECRET": "fake-azure-secret",
        },
        verify_store=lambda _env: None,
    )
    assert observed == [ENVIRONMENT_ID]
    assert result.state == "cancelled" and result.started
    captured = capsys.readouterr()
    assert ENVIRONMENT_ID not in captured.out + captured.err
    assert "fake-secret" not in captured.out + captured.err


def test_host_configuration_failure_never_reports_start(sandbox_home):
    with pytest.raises(HostProcessError, match="host_configuration_failed"):
        run_host(
            sandbox_home, "Example_SandBox_Env", lambda _id: pytest.fail("Not started."), threading.Event(),
            executable=(sys.executable, "-c", "import sys; sys.exit(1)"),
            verify_store=lambda _env: None,
        )


def test_host_refuses_unavailable_secure_store(sandbox_home):
    def unavailable(_env):
        raise DeviceFlowError("credential_store_unavailable")

    with pytest.raises(HostProcessError, match="credential_store_unavailable"):
        run_host(
            sandbox_home, "Example_SandBox_Env", lambda _id: pytest.fail("Not started."), threading.Event(),
            executable=(sys.executable, "-c", "pass"), verify_store=unavailable,
        )


def test_host_startup_timeout_is_not_reported_as_success(sandbox_home):
    program = (
        "import sys,time; "
        "time.sleep(20) if sys.argv[1] != 'config' else None"
    )
    with pytest.raises(HostProcessError, match="host_start_timeout"):
        run_host(
            sandbox_home, "Example_SandBox_Env", lambda _id: pytest.fail("Not started."), threading.Event(),
            startup_timeout_seconds=1, executable=(sys.executable, "-u", "-c", program),
            verify_store=lambda _env: None,
        )


def test_host_exit_after_start_is_reported_to_supervisor(sandbox_home):
    program = (
        "import sys,time; "
        f"print('Environment host started: Example_SandBox_Env\\nEnvironment ID: {ENVIRONMENT_ID}', flush=True) "
        "if sys.argv[1] != 'config' else None; "
        "time.sleep(0.5) if sys.argv[1] != 'config' else None"
    )
    observed = []
    result = run_host(
        sandbox_home, "Example_SandBox_Env", observed.append, threading.Event(),
        executable=(sys.executable, "-u", "-c", program), verify_store=lambda _env: None,
    )
    assert observed == [ENVIRONMENT_ID]
    assert result.state == "exited" and result.started


def test_wrong_reported_host_name_is_not_accepted(sandbox_home):
    program = (
        "import sys,time; "
        "print('Environment host started: Wrong_Env', flush=True) if sys.argv[1] != 'config' else None; "
        "time.sleep(20) if sys.argv[1] != 'config' else None"
    )
    with pytest.raises(HostProcessError, match="host_identity_mismatch"):
        run_host(
            sandbox_home, "Example_SandBox_Env", lambda _id: pytest.fail("Not started."), threading.Event(),
            executable=(sys.executable, "-u", "-c", program), verify_store=lambda _env: None,
        )
