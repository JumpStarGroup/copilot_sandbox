"""Supervise the Copilot environment host inside an isolated Sandbox."""

import os
import queue
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Mapping, Sequence

from .device_flow import (
    DeviceFlowError,
    contains_plaintext_credential,
    isolated_environment,
    strip_terminal_escapes,
    verify_secret_store,
)


_HOST_NAME = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
_HOST_STARTED = re.compile(r"^Environment host started:[ \t]*([^\r\n]+?)[ \t]*\r?\n", re.MULTILINE)
_ENVIRONMENT_ID = re.compile(
    r"^Environment ID:[ \t]*([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})[ \t]*\r?\n",
    re.MULTILINE,
)


class HostProcessError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class HostProcessResult:
    state: Literal["cancelled", "exited"]
    started: bool


def run_host(
    home: Path,
    environment_name: str,
    on_started: Callable[[str], None],
    cancel: threading.Event,
    *,
    startup_timeout_seconds: int = 60,
    source_environment: Mapping[str, str] | None = None,
    executable: Sequence[str] = ("copilot",),
    verify_store: Callable[[Mapping[str, str]], None] = verify_secret_store,
) -> HostProcessResult:
    if not _HOST_NAME.fullmatch(environment_name) or len(environment_name) > 100:
        raise HostProcessError("host_name_invalid")
    if not home.is_dir() or not (home / ".copilot").is_dir():
        raise HostProcessError("sandbox_home_invalid")
    if not 0 < startup_timeout_seconds <= 120 or not executable:
        raise ValueError("A valid bounded host startup timeout and command are required.")
    try:
        env = isolated_environment(home, os.environ if source_environment is None else source_environment)
        verify_store(env)
        if contains_plaintext_credential(home / ".copilot" / "config.json"):
            raise HostProcessError("plaintext_credential_detected")
    except DeviceFlowError as error:
        raise HostProcessError(error.code) from None
    try:
        configured = subprocess.run(
            [*executable, "config", "ahpEnvironment.allowCreatingNewSessions", "true"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=env, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        raise HostProcessError("host_configuration_failed") from None
    if configured.returncode != 0:
        raise HostProcessError("host_configuration_failed")
    try:
        process = subprocess.Popen(
            [*executable, "--no-auto-update", "--host-environment", environment_name, "--log-level", "debug"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, bufsize=0,
        )
    except OSError:
        raise HostProcessError("copilot_cli_unavailable") from None

    chunks: queue.Queue[bytes | None] = queue.Queue(maxsize=64)
    stop_reader = threading.Event()

    def read_output() -> None:
        assert process.stdout is not None
        while not stop_reader.is_set():
            chunk = process.stdout.read(1024)
            while not stop_reader.is_set():
                try:
                    chunks.put(chunk or None, timeout=0.1)
                    break
                except queue.Full:
                    continue
            if not chunk:
                return

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    deadline = time.monotonic() + startup_timeout_seconds
    output = ""
    started = False
    try:
        while True:
            if cancel.is_set():
                return HostProcessResult("cancelled", started)
            if not started and time.monotonic() >= deadline:
                raise HostProcessError("host_start_timeout")
            try:
                chunk = chunks.get(timeout=0.2)
            except queue.Empty:
                if process.poll() is not None:
                    if not started:
                        raise HostProcessError("host_start_failed")
                    return HostProcessResult("exited", started)
                continue
            if chunk is None:
                if not started:
                    raise HostProcessError("host_start_failed")
                return HostProcessResult("exited", started)
            if started:
                continue
            output = (output + chunk.decode("utf-8", errors="replace"))[-16384:]
            clean = strip_terminal_escapes(output)
            host_match = _HOST_STARTED.search(clean)
            id_match = _ENVIRONMENT_ID.search(clean)
            if host_match and host_match.group(1) != environment_name:
                raise HostProcessError("host_identity_mismatch")
            if host_match and id_match and process.poll() is None:
                on_started(id_match.group(1).lower())
                started = True
                output = ""
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        stop_reader.set()
        if process.stdout is not None:
            process.stdout.close()
        reader.join(timeout=1)
