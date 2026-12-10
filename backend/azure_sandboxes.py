"""Explicit-credential REST client for the ACA Sandboxes data plane."""

import os
import re
import shlex
from typing import Protocol
from urllib.parse import quote
from uuid import UUID

import requests
from azure.core.exceptions import AzureError


DATA_PLANE_SCOPE = "https://dynamicsessions.io/.default"
API_VERSION = "2026-09-01-preview"


class Token(Protocol):
    @property
    def token(self) -> str: ...


class Credential(Protocol):
    def get_token(self, *scopes: str) -> Token: ...


class AzureSandboxError(RuntimeError):
    pass


class AzureSandboxAuthenticationError(AzureSandboxError):
    """The configured Azure identity could not obtain a data-plane token."""


class AzureSandboxAccessDenied(AzureSandboxError):
    """The Azure Sandbox data plane rejected the request with HTTP 403."""


class AzureSandboxHttpError(AzureSandboxError):
    def __init__(self, status_code: int, diagnostic_category: str | None = None):
        self.status_code = status_code
        self.diagnostic_category = diagnostic_category
        super().__init__(f"Azure Sandbox API returned unexpected HTTP {status_code}.")


class AmbiguousCreateError(AzureSandboxError):
    """The create result is unknown; reconcile before issuing another create."""


class AmbiguousOperationError(AzureSandboxError):
    """The operation result is unknown; reconcile before issuing it again."""


class AzureSandboxCommandError(AzureSandboxError):
    def __init__(self, exit_code: int):
        self.exit_code = exit_code
        super().__init__(f"Sandbox command exited with code {exit_code}; inspect state before retrying.")


def _classify_create_error(response: requests.Response) -> str | None:
    if len(response.content) > 65536:
        return None
    try:
        result = response.json()
    except ValueError:
        return None
    if not isinstance(result, dict):
        return None
    error = result.get("error", result)
    if not isinstance(error, dict):
        return None
    items = [error]
    details = error.get("details")
    if isinstance(details, list):
        items.extend(item for item in details[:20] if isinstance(item, dict))
    text = " ".join(
        value for item in items for key in ("code", "message")
        if isinstance((value := item.get(key)), str)
    ).lower()
    if re.search(r"\bpreset\b", text):
        source = re.search(r"\b(?:source|sources|sourcesref|disk|image)\b", text)
        credential = re.search(r"\b(?:credential|credentials|connection|connections)\b", text)
        conflict = re.search(r"\b(?:cannot|conflict|conflicts|exclusive|prohibited)\b|not allowed|must not|not supported with", text)
        required = re.search(r"\b(?:required|requires|require|missing|must)\b|only be used", text)
        if source and conflict:
            return "preset_source_conflict"
        if source and required:
            return "preset_source_required"
        if credential and required:
            return "preset_credential_required"
        if re.search(r"\bunsupported\b|not supported|not available|unavailable", text):
            return "preset_unsupported"
        if re.search(r"\binvalid\b|not valid|unrecognized|unknown", text):
            return "preset_invalid"
        if required:
            return "preset_required"
    patterns = (
        ("quota", r"\b(?:quota|capacity|limit exceeded)\b"),
        ("credential", r"\b(?:credential|credentials)\b"),
        ("disk_image", r"\b(?:disk[\s_-]*image|image)\b"),
        ("resources", r"\b(?:cpu|memory)\b"),
        ("lifecycle", r"\b(?:suspend|lifecycle)\b"),
        ("preset", r"\bpreset\b"),
        ("labels", r"\blabels?\b"),
    )
    categories = [category for category, pattern in patterns if re.search(pattern, text)]
    return categories[0] if len(categories) == 1 else None


class AzureSandboxClient:
    def __init__(
        self,
        credential: Credential,
        *,
        region: str,
        subscription_id: str,
        resource_group: str,
        sandbox_group: str,
        api_version: str = API_VERSION,
        http: requests.Session | None = None,
        request_timeout: tuple[int, int] = (10, 60),
    ):
        if not re.fullmatch(r"[a-z0-9]+", region):
            raise ValueError("Invalid Azure region.")
        UUID(subscription_id)
        if api_version != API_VERSION:
            raise ValueError(f"Unsupported Azure Sandbox API version; only {API_VERSION} is supported.")
        self._segment(resource_group)
        self._segment(sandbox_group)
        self.credential = credential
        self.http = http or requests.Session()
        self.api_version = api_version
        self.request_timeout = request_timeout
        self.base_url = (
            f"https://management.{region}.azuredevcompute.io/subscriptions/{quote(subscription_id, safe='')}"
            f"/resourceGroups/{quote(resource_group, safe='')}"
            f"/sandboxGroups/{quote(sandbox_group, safe='')}/sandboxes"
        )

    @staticmethod
    def _segment(value: str) -> str:
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 255
            or value in (".", "..")
            or "/" in value
            or "\\" in value
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
        ):
            raise ValueError("Invalid Azure resource identifier.")
        return quote(value, safe="")

    def _sandbox_url(self, sandbox_id: str) -> str:
        return f"{self.base_url}/{self._segment(sandbox_id)}"

    def _request(
        self,
        method: str,
        url: str,
        *,
        payload: dict | None = None,
        ambiguous: str | None = None,
        allow_empty: bool = False,
        expected_status: int | None = None,
        collection: bool = False,
        diagnose_create_error: bool = False,
    ) -> dict:
        try:
            token = self.credential.get_token(DATA_PLANE_SCOPE).token
        except AzureError:
            raise AzureSandboxAuthenticationError("Azure service identity authentication failed.") from None
        try:
            response = self.http.request(
                method, url, params={"api-version": self.api_version},
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                json=payload, timeout=self.request_timeout, allow_redirects=False,
            )
        except requests.RequestException:
            if ambiguous == "create":
                raise AmbiguousCreateError("Create outcome is unknown; reconcile before retrying.") from None
            if ambiguous == "operation":
                raise AmbiguousOperationError("Operation outcome is unknown; reconcile before retrying.") from None
            raise AzureSandboxError("Azure Sandbox request failed.") from None
        status = response.status_code
        outcome_uncertain = (
            300 <= status < 400
            or status >= 500
            or status == 408
            or (expected_status is not None and 200 <= status < 300 and status != expected_status)
        )
        if outcome_uncertain:
            if ambiguous == "create":
                raise AmbiguousCreateError(f"Create outcome is unknown (HTTP {status}); reconcile before retrying.")
            if ambiguous == "operation":
                raise AmbiguousOperationError(f"Operation outcome is unknown (HTTP {status}); reconcile before retrying.")
        if status == 403:
            raise AzureSandboxAccessDenied("Azure Sandbox data-plane access was denied (HTTP 403).")
        if not 200 <= status < 300 or (expected_status is not None and status != expected_status):
            category = _classify_create_error(response) if diagnose_create_error and status == 400 else None
            raise AzureSandboxHttpError(status, category)
        if status == 204 and allow_empty:
            return {}
        try:
            result = response.json()
        except ValueError:
            if ambiguous == "create":
                raise AmbiguousCreateError("Create response was invalid; reconcile before retrying.") from None
            if ambiguous == "operation":
                raise AmbiguousOperationError("Operation response was invalid; reconcile before retrying.") from None
            raise AzureSandboxError("Azure Sandbox API returned invalid JSON.") from None
        if collection and isinstance(result, list):
            result = {"value": result}
        if not isinstance(result, dict):
            if ambiguous == "create":
                raise AmbiguousCreateError("Create response was invalid; reconcile before retrying.")
            if ambiguous == "operation":
                raise AmbiguousOperationError("Operation response was invalid; reconcile before retrying.")
            raise AzureSandboxError("Azure Sandbox API returned an invalid response.")
        if collection and not isinstance(result.get("value"), list):
            raise AzureSandboxError("Azure Sandbox API returned an invalid collection.")
        return result

    def check_read_access(self) -> None:
        self._request("GET", self.base_url, expected_status=200, collection=True)

    def get(self, sandbox_id: str) -> dict:
        return self._request("GET", self._sandbox_url(sandbox_id))

    def create_pat_credential(self, name: str, pat: str) -> None:
        if (
            not isinstance(pat, str) or not pat.startswith("github_pat_")
            or len(pat) <= len("github_pat_") or len(pat) > 4096 or any(c.isspace() for c in pat)
        ):
            raise ValueError("A GitHub fine-grained PAT is required.")
        url = f"{self.base_url.rsplit('/sandboxes', 1)[0]}/credentials/{self._segment(name)}"
        self._request(
            "PUT", url,
            payload={"provider": "GitHubCopilot", "source": {"kind": "Pat", "parameterValues": {"token": pat}}},
            ambiguous="operation", expected_status=200,
        )

    def get_credential_state(self, name: str) -> str:
        url = f"{self.base_url.rsplit('/sandboxes', 1)[0]}/credentials/{self._segment(name)}"
        result = self._request("GET", url, expected_status=200)
        state = result.get("state")
        if not isinstance(state, str) or not re.fullmatch(r"[A-Za-z]{1,40}", state):
            raise AzureSandboxError("Azure credential state is invalid.")
        return state

    def create(
        self,
        *,
        disk_name: str,
        labels: dict[str, str],
        disk_image_is_public: bool = True,
        cpu: str | None = None,
        memory: str | None = None,
        auto_suspend_seconds: int = 1800,
        credential_name: str | None = None,
        diagnose_error: bool = False,
    ) -> dict:
        if not disk_name or not labels or any(not isinstance(k, str) or not isinstance(v, str) for k, v in labels.items()):
            raise ValueError("Disk name and string labels are required.")
        if cpu is None and memory is None:
            cpu, memory = "1000m", "2048Mi"
        if (
            not isinstance(cpu, str) or not cpu.strip()
            or not isinstance(memory, str) or not memory.strip()
            or auto_suspend_seconds < 1
        ):
            raise ValueError("CPU and memory must be supplied together and auto-suspend must be positive.")
        payload = {
            "labels": labels,
            "lifecycle": {
                "autoSuspendPolicy": {"enabled": True, "interval": auto_suspend_seconds, "mode": "Memory"},
                "autoDeletePolicy": {"enabled": False},
            },
        }
        if credential_name is not None:
            self._segment(credential_name)
            payload["presetSandboxType"] = "GitHubCopilot"
            payload["credentialRefs"] = [credential_name]
        else:
            disk_image = (
                {"name": disk_name, "isPublic": True}
                if disk_image_is_public
                else {"id": disk_name, "isPublic": False}
            )
            payload.update({
                "sourcesRef": {"diskImage": disk_image},
                "resources": {"cpu": cpu, "memory": memory},
            })
        result = self._request(
            "POST", self.base_url, payload=payload, ambiguous="create", expected_status=201,
            diagnose_create_error=diagnose_error,
        )
        sandbox_id = result.get("id")
        if not isinstance(sandbox_id, str):
            raise AmbiguousCreateError("Create response has no valid ID; reconcile before retrying.")
        try:
            self._segment(sandbox_id)
        except ValueError as exc:
            raise AmbiguousCreateError("Create response has no valid ID; reconcile before retrying.") from exc
        return result

    def stop(self, sandbox_id: str) -> dict:
        return self._request(
            "POST", f"{self._sandbox_url(sandbox_id)}/stop", ambiguous="operation", expected_status=200
        )

    def resume(self, sandbox_id: str) -> dict:
        return self._request(
            "POST", f"{self._sandbox_url(sandbox_id)}/resume", ambiguous="operation", expected_status=200
        )

    def delete(self, sandbox_id: str) -> None:
        self._request(
            "DELETE", self._sandbox_url(sandbox_id),
            ambiguous="operation", allow_empty=True, expected_status=204,
        )

    def get_egress_decisions(self, sandbox_id: str) -> dict:
        return self._request("GET", f"{self._sandbox_url(sandbox_id)}/egressDecisions",
                             expected_status=200)

    def execute_command(
        self,
        sandbox_id: str,
        *,
        command: str,
        args: list[str],
        working_directory: str | None = None,
    ) -> dict:
        if (
            not isinstance(command, str)
            or not command
            or "\0" in command
            or not isinstance(args, list)
            or any(not isinstance(arg, str) or "\0" in arg for arg in args)
        ):
            raise ValueError("An executable and string arguments are required.")
        if working_directory is not None and (
            not isinstance(working_directory, str) or not working_directory or "\0" in working_directory
        ):
            raise ValueError("The working directory is invalid.")
        payload = {"command": shlex.join([command, *args])}
        if working_directory is not None:
            payload["workingDirectory"] = working_directory
        result = self._request(
            "POST",
            f"{self._sandbox_url(sandbox_id)}/executeShellCommand",
            payload=payload,
            ambiguous="operation",
            expected_status=200,
        )
        exit_code = result.get("exitCode")
        if type(exit_code) is not int or any(
            name in result and not isinstance(result[name], str) for name in ("stdout", "stderr")
        ):
            raise AmbiguousOperationError("Command response was invalid; inspect the sandbox before retrying.")
        if exit_code != 0:
            raise AzureSandboxCommandError(exit_code)
        return result


def create_client_from_env(*, request_timeout: tuple[int, int] | None = None) -> AzureSandboxClient:
    from azure.identity import ClientSecretCredential, ManagedIdentityCredential
    from .configuration import ConfigurationError, normalize_settings, validate_azure

    try:
        settings = normalize_settings(os.environ)
        validate_azure(settings, worker=False)
    except ConfigurationError as error:
        raise ValueError(str(error)) from None
    mode = settings["AZURE_AUTH_MODE"]
    credential_options = (
        {"connection_timeout": 5, "read_timeout": 10, "retry_total": 0}
        if request_timeout is not None else {}
    )
    if mode == "client_secret":
        required = ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET")
        missing = [key for key in required if not settings.get(key)]
        if missing:
            raise ValueError(f"Missing Azure service identity configuration: {', '.join(missing)}.")
        credential = ClientSecretCredential(
            tenant_id=settings["AZURE_TENANT_ID"],
            client_id=settings["AZURE_CLIENT_ID"],
            client_secret=settings["AZURE_CLIENT_SECRET"],
            **credential_options,
        )
    elif mode == "managed_identity":
        client_id = settings.get("AZURE_MANAGED_IDENTITY_CLIENT_ID") or None
        credential = ManagedIdentityCredential(client_id=client_id, **credential_options)
    else:
        raise ValueError("AZURE_AUTH_MODE must be client_secret or managed_identity.")
    return AzureSandboxClient(
        credential,
        region=settings["AZURE_REGION"],
        subscription_id=settings["AZURE_SUBSCRIPTION_ID"],
        resource_group=settings["AZURE_RESOURCE_GROUP"],
        sandbox_group=settings["AZURE_SANDBOX_GROUP"],
        api_version=settings["AZURE_SANDBOX_API_VERSION"],
        request_timeout=request_timeout if request_timeout is not None else (10, 60),
    )
