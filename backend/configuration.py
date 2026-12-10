"""Shared configuration rules; local launch options are not application modes."""

import os
import warnings
from collections.abc import Mapping


class ConfigurationError(RuntimeError):
    pass


DATABASE_KEYS = {"DATABASE_URL", "DATABASE_TLS_REQUIRED", "DATABASE_TLS_CA_FILE"}
AZURE_KEYS = {
    "AZURE_AUTH_MODE", "AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET",
    "AZURE_MANAGED_IDENTITY_CLIENT_ID", "AZURE_REGION", "AZURE_SUBSCRIPTION_ID",
    "AZURE_RESOURCE_GROUP", "AZURE_SANDBOX_GROUP", "AZURE_SANDBOX_API_VERSION",
}
API_KEYS = DATABASE_KEYS | AZURE_KEYS | {
    "APP_SECRET", "JWT_SECRET", "DEVICE_CODE_KEY", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET",
    "ADMIN_GITHUB_LOGINS", "PUBLIC_BASE_URL", "COOKIE_SECURE", "APPROVAL_ONLY",
    "PAT_ACTIVATION_AVAILABLE", "PAT_RENEWAL_AVAILABLE", "WECHAT_BINDING_AVAILABLE", "WECHAT_QR_KEY",
    "CONDITIONAL_KEEPALIVE_ENABLED",
}
WORKER_KEYS = DATABASE_KEYS | AZURE_KEYS | {
    "DEVICE_CODE_KEY", "AZURE_SANDBOX_DISK_IMAGE", "AZURE_SANDBOX_DISK_IMAGE_PUBLIC",
    "AZURE_SANDBOX_CPU", "AZURE_SANDBOX_MEMORY", "AZURE_SANDBOX_IDLE_SECONDS",
    "AZURE_CREATE_DIAGNOSTIC_RESOURCE_ID",
    "WECHAT_BINDING_AVAILABLE", "WECHAT_QR_KEY", "APPROVAL_ONLY", "CONDITIONAL_KEEPALIVE_ENABLED",
}
KEEPALIVE_KEYS = DATABASE_KEYS | AZURE_KEYS | {"CONDITIONAL_KEEPALIVE_ENABLED"}
LOCAL_KEYS = {
    "RUN_MODE", "WEB_PORT", "API_PORT", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD",
    "MYSQL_ROOT_PASSWORD", "WEB_BIND_ADDRESS", "WEB_HTTPS_PORT", "TLS_CERT_FILE", "TLS_KEY_FILE",
    "KEEPALIVE_AZURE_AUTH_MODE", "KEEPALIVE_AZURE_TENANT_ID",
    "KEEPALIVE_AZURE_CLIENT_ID", "KEEPALIVE_AZURE_CLIENT_SECRET",
    "KEEPALIVE_AZURE_MANAGED_IDENTITY_CLIENT_ID",
}
CONFIG_KEYS = API_KEYS | WORKER_KEYS | KEEPALIVE_KEYS | LOCAL_KEYS
DEFAULTS = {
    "APPROVAL_ONLY": "false",
    "PAT_ACTIVATION_AVAILABLE": "false",
    "PAT_RENEWAL_AVAILABLE": "false",
    "WECHAT_BINDING_AVAILABLE": "false",
    "CONDITIONAL_KEEPALIVE_ENABLED": "false",
    "DATABASE_TLS_REQUIRED": "false",
    "AZURE_AUTH_MODE": "client_secret",
    "AZURE_SANDBOX_DISK_IMAGE_PUBLIC": "true",
    "AZURE_SANDBOX_IDLE_SECONDS": "1800",
    "AZURE_SANDBOX_API_VERSION": "2026-09-01-preview",
    "WEB_PORT": "8080",
    "API_PORT": "5000",
    "WEB_BIND_ADDRESS": "127.0.0.1",
}
BOOLEAN_KEYS = {
    "COOKIE_SECURE", "APPROVAL_ONLY", "PAT_ACTIVATION_AVAILABLE", "PAT_RENEWAL_AVAILABLE",
    "DATABASE_TLS_REQUIRED", "AZURE_SANDBOX_DISK_IMAGE_PUBLIC",
    "WECHAT_BINDING_AVAILABLE",
    "CONDITIONAL_KEEPALIVE_ENABLED",
}


def normalize_settings(values: Mapping[str, str | None]) -> dict[str, str]:
    result = {key: value for key, value in values.items() if key in CONFIG_KEYS and value is not None}
    for key, default in DEFAULTS.items():
        if not result.get(key, "").strip():
            result[key] = default
    for key in ("WEB_PORT", "API_PORT", "AZURE_SANDBOX_IDLE_SECONDS"):
        try:
            number = int(result[key])
        except ValueError:
            raise ConfigurationError(f"{key} must be a positive integer.") from None
        if number < 1 or (key.endswith("PORT") and number > 65535):
            raise ConfigurationError(f"{key} is outside its supported range.")
        result[key] = str(number)
    if not result.get("PUBLIC_BASE_URL", "").strip():
        result["PUBLIC_BASE_URL"] = f"http://127.0.0.1:{result['WEB_PORT']}"
    if not result.get("COOKIE_SECURE", "").strip():
        result["COOKIE_SECURE"] = "true" if result["PUBLIC_BASE_URL"].startswith("https://") else "false"
    for key in BOOLEAN_KEYS:
        value = result[key].strip().lower()
        if value not in ("true", "false"):
            raise ConfigurationError(f"{key} must be true or false.")
        result[key] = value
    return result


def require_settings(values: Mapping[str, str], keys) -> None:
    for key in sorted(keys):
        if not values.get(key, "").strip():
            raise ConfigurationError(f"{key} is required.")


def validate_azure(values: Mapping[str, str], *, worker: bool = True) -> None:
    from .azure_sandboxes import API_VERSION

    required = {
        "AZURE_REGION", "AZURE_SUBSCRIPTION_ID", "AZURE_RESOURCE_GROUP", "AZURE_SANDBOX_GROUP",
    }
    if values["AZURE_AUTH_MODE"] == "client_secret":
        required |= {"AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET"}
    elif values["AZURE_AUTH_MODE"] != "managed_identity":
        raise ConfigurationError("AZURE_AUTH_MODE must be client_secret or managed_identity.")
    if worker:
        required.add("AZURE_SANDBOX_DISK_IMAGE")
    require_settings(values, required)
    if values["AZURE_SANDBOX_API_VERSION"] != API_VERSION:
        raise ConfigurationError("AZURE_SANDBOX_API_VERSION is unsupported.")
    if bool(values.get("AZURE_SANDBOX_CPU")) != bool(values.get("AZURE_SANDBOX_MEMORY")):
        raise ConfigurationError("AZURE_SANDBOX_CPU and AZURE_SANDBOX_MEMORY must be supplied together.")
    for key in ("AZURE_SANDBOX_CPU", "AZURE_SANDBOX_MEMORY"):
        if values.get(key) and not values[key].strip():
            raise ConfigurationError(f"{key} must not contain only whitespace.")


def load_local_settings(root, env_file=".env") -> dict[str, str]:
    try:
        from dotenv import dotenv_values
        from dotenv.parser import parse_stream
        from sqlalchemy.engine import make_url
        from sqlalchemy.exc import ArgumentError
    except ImportError:
        raise ConfigurationError("Install requirements.txt in the active project virtualenv.") from None
    path = (root / env_file).resolve()
    try:
        with path.open(encoding="utf-8") as stream:
            bindings = list(parse_stream(stream))
        if any(binding.error for binding in bindings):
            raise ConfigurationError("The configuration contains invalid dotenv syntax.")
        keys = [binding.key for binding in bindings if binding.key is not None]
        if len(keys) != len(set(keys)):
            raise ConfigurationError("The configuration contains duplicate keys.")
        values = dotenv_values(path, interpolate=False)
    except (OSError, UnicodeError):
        raise ConfigurationError("The configuration file could not be read; prepare .env first.") from None
    if set(values) - CONFIG_KEYS:
        raise ConfigurationError("Unsupported configuration keys: " + ", ".join(sorted(set(values) - CONFIG_KEYS)))
    config = normalize_settings(values)
    if config.get("RUN_MODE") not in ("native", "container"):
        raise ConfigurationError("RUN_MODE is required and must be native or container; it does not select Azure.")
    require_settings(config, {
        "DATABASE_URL", "APP_SECRET", "JWT_SECRET", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET",
        "ADMIN_GITHUB_LOGINS",
    })
    for key in ("APP_SECRET", "JWT_SECRET"):
        if len(config[key]) < 32:
            raise ConfigurationError(f"{key} must contain at least 32 characters.")
    if config["APP_SECRET"] == config["JWT_SECRET"]:
        raise ConfigurationError("APP_SECRET and JWT_SECRET must be distinct.")
    if config["APPROVAL_ONLY"] != "false":
        raise ConfigurationError("APPROVAL_ONLY=true is not a complete platform mode.")
    if config["PAT_RENEWAL_AVAILABLE"] == "true" and config["PAT_ACTIVATION_AVAILABLE"] != "true":
        raise ConfigurationError("PAT_RENEWAL_AVAILABLE=true requires PAT_ACTIVATION_AVAILABLE=true.")
    if config["WECHAT_BINDING_AVAILABLE"] == "true" or config.get("WECHAT_QR_KEY"):
        from .wechat_codes import WechatCodeError, WechatQrCipher

        try:
            WechatQrCipher(config.get("WECHAT_QR_KEY", ""))
        except WechatCodeError:
            raise ConfigurationError("A valid independent WECHAT_QR_KEY is required.") from None
        if config["WECHAT_QR_KEY"] in (config.get(key) for key in ("APP_SECRET", "JWT_SECRET", "DEVICE_CODE_KEY")):
            raise ConfigurationError("WECHAT_QR_KEY must be independent of other secrets.")
    validate_azure(config)
    if config["API_PORT"] == config["WEB_PORT"]:
        raise ConfigurationError("API_PORT and WEB_PORT must differ.")
    expected_origin = f"http://127.0.0.1:{config['WEB_PORT']}"
    if config["PUBLIC_BASE_URL"].rstrip("/") != expected_origin or config["COOKIE_SECURE"] != "false":
        raise ConfigurationError("PUBLIC_BASE_URL and COOKIE_SECURE must match the loopback HTTP WEB_PORT.")
    if config["WEB_BIND_ADDRESS"] != "127.0.0.1":
        raise ConfigurationError("Local startup requires WEB_BIND_ADDRESS=127.0.0.1.")
    try:
        url = make_url(config["DATABASE_URL"])
        valid = url.drivername == "mysql+pymysql" and bool(url.database and url.username and url.password)
        if config["RUN_MODE"] == "native":
            valid = valid and url.host in ("127.0.0.1", "localhost", "::1")
        else:
            require_settings(config, {"MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD"})
            valid = valid and (
                url.host == "mysql" and url.port in (None, 3306)
                and url.database == config["MYSQL_DATABASE"] and url.username == config["MYSQL_USER"]
                and url.password == config["MYSQL_PASSWORD"] and url.username != "root"
            )
        if not valid:
            raise ConfigurationError("DATABASE_URL must target the selected mode and match its dedicated account.")
    except (ArgumentError, ValueError):
        raise ConfigurationError("DATABASE_URL must be a valid mysql+pymysql connection URL.") from None
    if config.get("DATABASE_TLS_CA_FILE") and config["DATABASE_TLS_REQUIRED"] != "true":
        raise ConfigurationError("DATABASE_TLS_CA_FILE requires DATABASE_TLS_REQUIRED=true.")
    if any(config.get(key) for key in LOCAL_KEYS if key.startswith("KEEPALIVE_AZURE_")):
        warnings.warn("KEEPALIVE_AZURE_* settings are ignored; keepalive uses the worker AZURE_* settings.",
                      UserWarning, stacklevel=2)
    return config


def base_environment() -> dict[str, str]:
    return {
        key: value for key, value in os.environ.items()
        if key not in CONFIG_KEYS
        and not key.startswith(("AZURE_", "GITHUB_", "MYSQL_", "DATABASE_", "KEEPALIVE_", "PAT_", "VITE_", "FLASK_",
                                "DEVICE_", "WECHAT_", "WORKER_", "CONDITIONAL_", "COPILOT_NATIVE_", "COMPOSE_", "DOCKER_"))
        and key != "GH_TOKEN"
    }


def component_environment(config: Mapping[str, str], role: str) -> dict[str, str]:
    keys = {"api": API_KEYS, "worker": WORKER_KEYS, "keepalive": KEEPALIVE_KEYS,
            "migration": DATABASE_KEYS}[role]
    return {
        **base_environment(), **{key: value for key, value in config.items() if key in keys},
        "FLASK_SKIP_DOTENV": "1", "FLASK_DEBUG": "0", "PYTHONIOENCODING": "utf-8",
    }


def redact(message, config: Mapping[str, str]) -> str:
    result = str(message)
    secrets = [config.get(key, "") for key in (
        "DATABASE_URL", "APP_SECRET", "JWT_SECRET", "GITHUB_CLIENT_SECRET",
        "AZURE_CLIENT_SECRET", "KEEPALIVE_AZURE_CLIENT_SECRET",
        "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "DEVICE_CODE_KEY", "WECHAT_QR_KEY",
    )]
    if config.get("DATABASE_URL"):
        from sqlalchemy.engine import make_url

        secrets.append(make_url(config["DATABASE_URL"]).password or "")
    for value in sorted(set(secrets), key=len, reverse=True):
        if value:
            result = result.replace(value, "[redacted]")
    return result
