"""Bounded command adapter for the fixed Sandbox runtime protocol."""

import base64
import gzip
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path

from .wechat_codes import aware, valid_qr

ASSETS = Path(__file__).with_suffix("")
ASSET_NAMES = ("adapter.mjs", "launcher.py", "bootstrap.py", "package.json", "package-lock.json")
OUTCOMES = {
    "setup_started", "setup_wait", "setup_ready", "starting", "awaiting_scan",
    "login_confirmed", "failed", "expired", "not_found",
}
ERROR_CODES = {
    "unsafe_runtime_path", "unsafe_runtime_file", "runtime_command_failed", "unit_identity_mismatch",
    "auth_profile_incompatible", "auth_profile_unavailable", "copilot_cli_incompatible",
    "download_redirect_rejected", "download_size_exceeded", "download_integrity_failed",
    "archive_size_exceeded", "archive_unsafe", "archive_layout_invalid", "setup_timeout",
    "setup_disk_limit", "setup_build_failed", "lock_integrity_failed", "dependency_review_required",
    "release_identity_mismatch", "release_integrity_failed", "runtime_incompatible",
    "runtime_identity_invalid", "instance_identity_mismatch", "onboarding_expired",
    "start_already_dispatched", "action_invalid", "bridge_exited", "runtime_control_failed",
    "setup_failed", "qr_protocol_incompatible", "login_timeout", "bridge_start_failed",
    "login_result_invalid", "acp_message_failed",
    "npm_tools_unavailable", "npm_engine_incompatible", "npm_registry_failed", "npm_integrity_failed",
    "npm_install_failed", "npm_package_incompatible", "work_directory_conflict",
    "work_directory_unknown", "prior_attempt_unverified", "qr_refresh_exhausted",
}


class WechatRuntimeError(ValueError):
    pass


@lru_cache(maxsize=1)
def runtime_assets() -> tuple[dict[str, str], dict[str, str], str]:
    files = {name: (ASSETS / name).read_bytes() for name in ASSET_NAMES}
    hashes = {name: hashlib.sha256(value).hexdigest() for name, value in files.items()}
    release = "wechat-v2-" + hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
    return {name: base64.b64encode(gzip.compress(value, mtime=0)).decode() for name, value in files.items()}, hashes, release


def parse_response(stdout: str, expected: dict) -> dict:
    if not isinstance(stdout, str) or len(stdout.encode("utf-8")) > 8192:
        raise WechatRuntimeError("Invalid runtime response.")
    try:
        result = json.loads(stdout)
    except ValueError:
        raise WechatRuntimeError("Invalid runtime response.") from None
    fields = {
        "protocol", "resource_id", "instance_id", "remote_operation_id", "runtime_instance", "outcome",
        "login_status", "process_status", "qr_generation", "qr_payload", "valid_until",
        "login_deadline", "login_confirmed_at", "observed_at", "error_code",
        "retryable_timeout",
    }
    if (
        not isinstance(result, dict) or set(result) - fields or type(result.get("protocol")) is not int
        or result["protocol"] != 1 or not isinstance(result.get("outcome"), str) or result["outcome"] not in OUTCOMES
        or any(result.get(key) != expected[key] for key in
               ("resource_id", "instance_id", "remote_operation_id", "runtime_instance"))
    ):
        raise WechatRuntimeError("Runtime ownership or protocol mismatch.")
    for key in ("valid_until", "login_deadline", "login_confirmed_at", "observed_at"):
        if key in result and (type(result[key]) not in (int, float) or not math.isfinite(result[key]) or result[key] <= 0):
            raise WechatRuntimeError("Invalid runtime timestamp.")
    if "error_code" in result and (not isinstance(result["error_code"], str) or result["error_code"] not in ERROR_CODES):
        raise WechatRuntimeError("Invalid runtime error.")
    if result.get("login_status", "not_started") not in ("not_started", "waiting", "confirmed", "failed", "expired", "unknown"):
        raise WechatRuntimeError("Invalid login status.")
    if result.get("process_status", "not_observed") not in ("not_observed", "starting", "running", "exited", "unknown"):
        raise WechatRuntimeError("Invalid process status.")
    if "qr_generation" in result and (type(result["qr_generation"]) is not int or not 0 <= result["qr_generation"] <= 2147483647):
        raise WechatRuntimeError("Invalid QR generation.")
    if "qr_payload" in result and (
        not valid_qr(result["qr_payload"]) or result.get("login_status") != "waiting"
        or result.get("process_status") != "running" or result.get("qr_generation", 0) < 1
        or not result.get("valid_until") or not result.get("login_deadline")
    ):
        raise WechatRuntimeError("Invalid QR result.")
    if result["outcome"] == "login_confirmed" and (
        result.get("login_status") != "confirmed" or not result.get("login_confirmed_at")
        or "qr_payload" in result
    ):
        raise WechatRuntimeError("Login confirmation evidence is missing.")
    if result.get("login_status") == "confirmed" and not result.get("login_confirmed_at"):
        raise WechatRuntimeError("Login confirmation evidence is missing.")
    if "retryable_timeout" in result and (
        result["retryable_timeout"] is not True or result["outcome"] != "expired"
        or result.get("error_code") != "login_timeout" or result.get("process_status") != "exited"
        or result.get("login_status") != "expired"
        or set(result).intersection(("qr_payload", "valid_until", "login_confirmed_at"))
    ):
        raise WechatRuntimeError("Invalid timeout evidence.")
    return result


class WechatRuntime:
    def execute(self, client, resource, instance, action: str, *, attempt) -> dict:
        if action not in ("setup", "start", "inspect"):
            raise WechatRuntimeError("Invalid runtime action.")
        assets, hashes, release = runtime_assets()
        if attempt.release_id != release or instance.current_attempt_id != attempt.id:
            raise WechatRuntimeError("The recorded WeChat runtime release is not available.")
        payload = {
            "resource_id": instance.resource_id, "instance_id": instance.id,
            "remote_operation_id": attempt.id, "runtime_instance": instance.runtime_instance,
            "azure_sandbox_id": instance.azure_sandbox_id, "environment_name": resource.environment_name,
            "instance_name": instance.instance_name, "previous_attempt_id": attempt.previous_attempt_id,
            "auth_type": resource.device_auth_status, "onboarding_deadline": aware(attempt.onboarding_deadline).timestamp(),
            "assets": assets, "hashes": hashes, "release_id": release,
        }
        encoded = base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode("ascii")
        script = (ASSETS / "bootstrap.py").read_text(encoding="utf-8")
        if len(encoded) + len(script.encode()) > 120000:
            raise WechatRuntimeError("Runtime command exceeds the release size limit.")
        result = client.execute_command(instance.azure_sandbox_id, command="python3",
                                        args=["-c", script, action, encoded], working_directory="/tmp")
        if result.get("stderr", "").strip() or result.get("exitCode", 0) != 0:
            raise WechatRuntimeError("Runtime command returned an invalid result.")
        return parse_response(result.get("stdout"), payload)
