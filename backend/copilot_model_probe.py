"""Single-use CLI model-list probe, executed inside the target Linux Sandbox."""

import json
import os
import shutil
import signal
import subprocess
import tempfile


class ProbeError(Exception):
    def __init__(self, code: int):
        self.code = code


def rpc(process: subprocess.Popen, request_id: int, method: str) -> dict:
    payload = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": {}}).encode()
    process.stdin.write(f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload)
    process.stdin.flush()
    for _ in range(100):
        header = process.stdout.readline(128)
        if not header.startswith(b"Content-Length:"):
            raise ProbeError(35)
        size = int(header.split(b":", 1)[1])
        if not 0 < size <= 1024 * 1024 or process.stdout.readline(128) != b"\r\n":
            raise ProbeError(35)
        body = process.stdout.read(size)
        response = json.loads(body)
        if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
            raise ProbeError(35)
        if response.get("id") != request_id:
            if "id" in response:
                raise ProbeError(35)
            continue
        if "error" in response:
            raise ProbeError(32)
        result = response.get("result")
        if not isinstance(result, dict):
            raise ProbeError(35)
        if "error" in result:
            raise ProbeError(32)
        return result
    raise ProbeError(35)


def probe() -> None:
    cli = shutil.which("copilot")
    if not cli:
        raise ProbeError(30)
    with tempfile.TemporaryDirectory(prefix="copilot-model-check-") as directory:
        env = os.environ.copy()
        env.update(
            HOME=directory, COPILOT_HOME=directory, XDG_CONFIG_HOME=directory, XDG_CACHE_HOME=directory,
            COPILOT_DISABLE_KEYTAR="1",
        )
        # Retain the preset's injected auth/proxy environment, never a user-configured BYOK provider.
        for key in list(env):
            if key.startswith(("COPILOT_PROVIDER_", "COPILOT_MODEL_PROVIDER", "ANTHROPIC_", "OPENAI_", "AZURE_OPENAI_")):
                del env[key]
        process = subprocess.Popen(
            [cli, "--headless", "--stdio", "--no-auto-update", "--no-custom-instructions",
             "--disable-builtin-mcps", "--log-level", "none"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=directory, env=env, start_new_session=True,
        )
        try:
            version = rpc(process, 1, "ping").get("protocolVersion")
            if type(version) is not int or version < 1:
                raise ProbeError(35)
            if rpc(process, 2, "auth.getStatus").get("isAuthenticated") is not True:
                raise ProbeError(31)
            models = rpc(process, 3, "models.list").get("models")
            if (
                not isinstance(models, list) or not models
                or any(not isinstance(model, dict) or not isinstance(model.get("id"), str) or not model["id"].strip()
                       or not isinstance(model.get("name"), str) or not model["name"].strip() for model in models)
                or not any(model["id"] != "auto" for model in models)
            ):
                raise ProbeError(33)
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # The single-use child has already exited.
            process.wait(timeout=5)


def main() -> int:
    def timed_out(_signum, _frame):
        raise ProbeError(34)

    signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(40)
    try:
        probe()
    except ProbeError as error:
        return error.code
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return 35
    finally:
        signal.alarm(0)
    print("copilot-model-list=passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
