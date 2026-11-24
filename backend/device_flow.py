"""Device-login primitives intended to run inside an isolated Sandbox."""

import json
import os
import queue
import re
import secrets
import stat
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Literal, Mapping, Protocol, Sequence


VERIFICATION_URI = "https://github.com/login/device"
MAX_DEVICE_FLOW_SECONDS = 600
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_VERIFICATION_URI = re.compile(
    r"(?<![A-Za-z0-9./_-])https://github\.com/login/device(?=$|[\s),;])",
    re.IGNORECASE,
)
_USER_CODE = re.compile(
    r"\b(?:enter\s+(?:one-time\s+)?code|(?:one-time\s+)?code)\s*:?\s*"
    r"([A-Z0-9]{4}-[A-Z0-9]{4})(?![A-Z0-9-])",
    re.IGNORECASE,
)
_RUNTIME_ENVIRONMENT = {
    "PATH", "LANG", "LANGUAGE", "TZ", "TMPDIR", "TMP", "TEMP", "SYSTEMROOT", "WINDIR",
    "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
}


@dataclass(frozen=True)
class DeviceFlowStatus:
    state: Literal["starting", "awaiting_user", "authorized", "expired", "cancelled", "failed"]
    user_code: str | None = None
    expires_at: datetime | None = None
    error_code: str | None = None
    observed_login: str | None = None


class DeviceFlowError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class DeviceFlowDriver(Protocol):
    """A remote driver must distinguish a confirmed failure from an uncertain side effect."""

    def start(self, client: object, sandbox_id: str, operation_id: str) -> None: ...

    def status(self, client: object, sandbox_id: str, operation_id: str) -> DeviceFlowStatus: ...

    def cancel(self, client: object, sandbox_id: str, operation_id: str) -> None: ...


def strip_terminal_escapes(output: str) -> str:
    return _ANSI_ESCAPE.sub("", output)


def parse_device_code(output: str) -> str | None:
    clean = strip_terminal_escapes(output)
    for line in clean.splitlines():
        if _VERIFICATION_URI.search(line):
            match = _USER_CODE.search(line)
            if match:
                return match.group(1).upper()
    return None


def isolated_environment(home: Path, source: Mapping[str, str]) -> dict[str, str]:
    if not home.is_absolute() or home.is_symlink():
        raise DeviceFlowError("sandbox_home_invalid")
    try:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and stat.S_IMODE(home.stat().st_mode) & 0o077:
            raise DeviceFlowError("sandbox_home_insecure")
    except OSError:
        raise DeviceFlowError("sandbox_home_unavailable") from None
    env = {key: value for key, value in source.items() if key in _RUNTIME_ENVIRONMENT or key.startswith("LC_")}
    env.update(
        HOME=str(home),
        COPILOT_HOME=str(home / ".copilot"),
        GH_CONFIG_DIR=str(home / ".config" / "gh"),
        XDG_CONFIG_HOME=str(home / ".config"),
        COPILOT_AUTO_UPDATE="false",
    )
    return env


def verify_secret_store(env: Mapping[str, str]) -> None:
    nonce = secrets.token_hex(16)
    probe = secrets.token_urlsafe(24)
    attributes = ["service", "copilot-sandbox-probe", "nonce", nonce]
    try:
        subprocess.run(
            ["secret-tool", "store", "--label=Copilot Sandbox credential store check", *attributes],
            input=probe, text=True, capture_output=True, check=True, timeout=5, env=dict(env),
        )
        try:
            result = subprocess.run(
                ["secret-tool", "lookup", *attributes],
                text=True, capture_output=True, check=True, timeout=5, env=dict(env),
            )
            if not result.stdout.isascii() or not secrets.compare_digest(result.stdout.rstrip("\n"), probe):
                raise DeviceFlowError("credential_store_unavailable")
        finally:
            subprocess.run(
                ["secret-tool", "clear", *attributes],
                text=True, capture_output=True, check=True, timeout=5, env=dict(env),
            )
    except (OSError, subprocess.SubprocessError):
        raise DeviceFlowError("credential_store_unavailable") from None


def contains_plaintext_credential(path: Path) -> bool:
    try:
        if path.is_symlink() or path.parent.is_symlink():
            raise DeviceFlowError("credential_storage_unverified")
        if not path.exists():
            return False
        if path.stat().st_size > 1024 * 1024:
            raise DeviceFlowError("credential_storage_unverified")
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise DeviceFlowError("credential_storage_unverified") from None

    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                if (
                    isinstance(key, str)
                    and key.lower() in {"token", "access_token", "oauth_token", "github_token"}
                    and isinstance(child, str)
                    and bool(child)
                ):
                    return True
                pending.append(child)
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str) and item.startswith(("gho_", "ghu_", "github_pat_", "ghp_")):
            return True
    return False


def run_device_login(
    home: Path,
    on_code: Callable[[DeviceFlowStatus], None],
    *,
    timeout_seconds: int = MAX_DEVICE_FLOW_SECONDS,
    cancel: threading.Event | None = None,
    source_environment: Mapping[str, str] | None = None,
    command: Sequence[str] = ("copilot", "login", "--device-code"),
    verify_store: Callable[[Mapping[str, str]], None] = verify_secret_store,
) -> DeviceFlowStatus:
    if not 0 < timeout_seconds <= MAX_DEVICE_FLOW_SECONDS or not command:
        raise ValueError("A valid bounded device-login command and timeout are required.")
    env = isolated_environment(home, os.environ if source_environment is None else source_environment)
    try:
        if any(home.iterdir()):
            raise DeviceFlowError("sandbox_home_not_fresh")
    except OSError:
        raise DeviceFlowError("sandbox_home_unavailable") from None
    verify_store(env)
    config_path = home / ".copilot" / "config.json"
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=timeout_seconds)
    deadline = time.monotonic() + timeout_seconds
    try:
        process = subprocess.Popen(
            list(command),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            bufsize=0,
        )
    except OSError:
        raise DeviceFlowError("copilot_cli_unavailable") from None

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
    published = False
    output = ""
    try:
        while True:
            if cancel is not None and cancel.is_set():
                return DeviceFlowStatus("cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return DeviceFlowStatus("expired")
            try:
                chunk = chunks.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                continue
            if chunk is None:
                break
            output = (output + chunk.decode("utf-8", errors="replace"))[-16384:]
            complete_lines = output.rsplit("\n", 1)[0] if "\n" in output else ""
            code = parse_device_code(complete_lines)
            if code and not published:
                on_code(DeviceFlowStatus("awaiting_user", user_code=code, expires_at=expires_at))
                published = True
        exit_code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        if exit_code != 0:
            return DeviceFlowStatus("failed", error_code="device_authorization_failed")
        if not published:
            return DeviceFlowStatus("failed", error_code="device_code_not_received")
        return DeviceFlowStatus("authorized")
    except subprocess.TimeoutExpired:
        return DeviceFlowStatus("expired")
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
        try:
            contains_plaintext = contains_plaintext_credential(config_path)
        except DeviceFlowError:
            if not config_path.parent.is_symlink() and (config_path.is_file() or config_path.is_symlink()):
                try:
                    config_path.unlink()
                except OSError:
                    raise DeviceFlowError("plaintext_cleanup_failed") from None
            raise
        if contains_plaintext:
            try:
                config_path.unlink()
            except OSError:
                raise DeviceFlowError("plaintext_cleanup_failed") from None
            raise DeviceFlowError("plaintext_credential_detected")
