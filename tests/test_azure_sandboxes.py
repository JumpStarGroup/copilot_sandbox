import os
import shlex
import subprocess
import sys
from typing import NamedTuple

import pytest
import requests

from backend.azure_sandboxes import (
    AmbiguousCreateError,
    AmbiguousOperationError,
    AzureSandboxAccessDenied,
    AzureSandboxClient,
    AzureSandboxCommandError,
    AzureSandboxError,
    AzureSandboxHttpError,
)


class FakeToken(NamedTuple):
    token: str


class FakeCredential:
    def get_token(self, *scopes: str) -> FakeToken:
        assert scopes == ("https://dynamicsessions.io/.default",)
        return FakeToken(token="test-token")


class FakeHttp:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.error:
            raise self.error
        return self.response


class FakeResponse:
    def __init__(self, status, value):
        self.status_code = status
        self.value = value

    def json(self):
        return self.value


@pytest.fixture
def make_client():
    def factory(http):
        return AzureSandboxClient(
            FakeCredential(), region="southeastasia",
            subscription_id="00000000-0000-0000-0000-000000000001",
            resource_group="rg example", sandbox_group="group", http=http,
        )
    return factory


def test_rest_get_uses_data_plane_and_encodes_group(make_client):
    http = FakeHttp(FakeResponse(200, {"state": "Running"}))
    client = make_client(http)
    assert client.get("00000000-0000-0000-0000-000000000002")["state"] == "Running"
    method, url, kwargs = http.calls[0]
    assert method == "GET"
    assert url.startswith("https://management.southeastasia.azuredevcompute.io/")
    assert "/resourceGroups/rg%20example/sandboxGroups/group/sandboxes/" in url
    assert kwargs["params"] == {"api-version": "2026-09-01-preview"}
    assert kwargs["allow_redirects"] is False


def test_egress_decisions_read_is_scoped_to_one_sandbox_and_not_a_command(make_client):
    http = FakeHttp(FakeResponse(200, {"allowed": [], "denied": []}))
    client = make_client(http)
    assert client.get_egress_decisions("sandbox-123") == {"allowed": [], "denied": []}
    assert len(http.calls) == 1
    method, url, kwargs = http.calls[0]
    assert method == "GET"
    assert url.endswith("/sandboxes/sandbox-123/egressDecisions")
    assert kwargs["params"] == {"api-version": "2026-09-01-preview"}


@pytest.fixture
def correspondence_labels():
    return {
        "platform-resource": "resource-one",
        "platform-operation": "operation-one",
        "environment-name": "Example_SandBox_Env-2",
        "type": "copilot cli",
    }


@pytest.mark.parametrize("idle_seconds", [None, 900])
def test_pat_credential_and_sandbox_reference_are_sent_separately(make_client, correspondence_labels, idle_seconds):
    http = FakeHttp(FakeResponse(200, {"state": "Ready"}))
    client = make_client(http)
    client.create_pat_credential("pat-one", "github_pat_test_value")
    method, url, kwargs = http.calls[-1]
    assert method == "PUT" and url.endswith("/credentials/pat-one")
    assert kwargs["json"] == {
        "provider": "GitHubCopilot",
        "source": {"kind": "Pat", "parameterValues": {"token": "github_pat_test_value"}},
    }
    http.response = FakeResponse(201, {"id": "sandbox-one"})
    client.create(
        disk_name="custom-image", disk_image_is_public=False,
        labels=correspondence_labels.copy(), credential_name="pat-one",
        cpu="2", memory="4Gi",
        **({"auto_suspend_seconds": idle_seconds} if idle_seconds is not None else {}),
    )
    method, url, kwargs = http.calls[1]
    assert len(http.calls) == 2
    assert method == "POST" and url.endswith("/sandboxes")
    payload = kwargs["json"]
    assert payload == {
        "labels": correspondence_labels,
        "presetSandboxType": "GitHubCopilot",
        "credentialRefs": ["pat-one"],
        "lifecycle": {
            "autoSuspendPolicy": {
                "enabled": True, "interval": 1800 if idle_seconds is None else idle_seconds, "mode": "Memory",
            },
            "autoDeletePolicy": {"enabled": False},
        },
    }
    assert "github_pat_test_value" not in str(payload)


def test_pat_credential_timeout_is_ambiguous_without_revealing_token(make_client):
    http = FakeHttp(error=requests.Timeout("github_pat_test_value"))
    with pytest.raises(AmbiguousOperationError) as error:
        make_client(http).create_pat_credential("pat-one", "github_pat_test_value")
    assert "github_pat_test_value" not in str(error.value)
    assert error.value.__cause__ is None
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    ("value", "expected_category"),
    [
        ({"error": {"message": "Invalid disk image. PRIVATE-VALUE"}}, "disk_image"),
        ({"error": {"message": "CPU limit and image are invalid."}}, None),
        ({"error": {"message": "PRIVATE-VALUE"}}, None),
        ({"error": {"message": "Cannot specify a source with preset. PRIVATE-VALUE"}}, "preset_source_conflict"),
        ({"error": {"message": "A preset requires a connection. PRIVATE-VALUE"}}, "preset_credential_required"),
        ({"error": {"message": "The preset is not supported. PRIVATE-VALUE"}}, "preset_unsupported"),
    ],
)
def test_create_diagnostic_only_classifies_opted_in_error_without_exposing_body(make_client, value, expected_category):
    class ErrorResponse(FakeResponse):
        content = b"small-response"
        json_calls = 0

        def json(self):
            self.json_calls += 1
            return self.value

    response = ErrorResponse(400, value)
    client = make_client(FakeHttp(response))
    with pytest.raises(AzureSandboxHttpError) as error:
        client.create(disk_name="copilot", labels={"test": "yes"})
    assert response.json_calls == 0
    assert error.value.diagnostic_category is None
    with pytest.raises(AzureSandboxHttpError) as error:
        client.create(disk_name="copilot", labels={"test": "yes"}, diagnose_error=True)
    assert response.json_calls == 1
    assert error.value.diagnostic_category == expected_category
    assert "PRIVATE-VALUE" not in str(error.value)


def test_create_uses_post_and_does_not_retry_timeout(make_client, correspondence_labels):
    http = FakeHttp(error=requests.Timeout())
    with pytest.raises(AmbiguousCreateError):
        make_client(http).create(disk_name="copilot", labels=correspondence_labels.copy())
    assert len(http.calls) == 1
    method, _, kwargs = http.calls[0]
    assert method == "POST"
    assert kwargs["params"] == {"api-version": "2026-09-01-preview"}
    assert kwargs["json"] == {
        "sourcesRef": {"diskImage": {"name": "copilot", "isPublic": True}},
        "labels": correspondence_labels,
        "resources": {"cpu": "1000m", "memory": "2048Mi"},
        "lifecycle": {
            "autoSuspendPolicy": {"enabled": True, "interval": 1800, "mode": "Memory"},
            "autoDeletePolicy": {"enabled": False},
        },
    }


def test_unsupported_api_version_is_rejected_before_any_request():
    http = FakeHttp()
    with pytest.raises(ValueError, match="Unsupported Azure Sandbox API version"):
        AzureSandboxClient(
            FakeCredential(), region="southeastasia",
            subscription_id="00000000-0000-0000-0000-000000000001",
            resource_group="rg", sandbox_group="group",
            api_version="2026-02-01-preview", http=http,
        )
    assert not http.calls


@pytest.mark.parametrize(
    ("cpu", "memory"),
    [(None, "2Gi"), ("1", None), ("", ""), ("  ", "2Gi")],
)
def test_create_rejects_incomplete_or_blank_resources(make_client, cpu, memory):
    http = FakeHttp()
    with pytest.raises(ValueError, match="CPU and memory"):
        make_client(http).create(disk_name="copilot", labels={"request": "42"}, cpu=cpu, memory=memory)
    assert not http.calls


def test_create_invalid_response_is_ambiguous(make_client):
    http = FakeHttp(FakeResponse(201, {}))
    with pytest.raises(AmbiguousCreateError):
        make_client(http).create(disk_name="copilot", labels={"request": "42"})


def test_private_disk_and_resource_configuration_are_forwarded(make_client):
    http = FakeHttp(FakeResponse(201, {"id": "sandbox-123"}))
    make_client(http).create(
        disk_name="image-id", disk_image_is_public=False,
        labels={"request": "42"}, cpu="2", memory="4Gi", auto_suspend_seconds=900,
    )
    payload = http.calls[0][2]["json"]
    assert payload["sourcesRef"] == {"diskImage": {"id": "image-id", "isPublic": False}}
    assert payload["resources"] == {"cpu": "2", "memory": "4Gi"}
    assert payload["lifecycle"]["autoSuspendPolicy"]["interval"] == 900


def test_non_success_is_reported_without_response_or_token(make_client):
    http = FakeHttp(FakeResponse(403, {"message": "sensitive"}))
    with pytest.raises(AzureSandboxAccessDenied, match="HTTP 403") as exc:
        make_client(http).get("00000000-0000-0000-0000-000000000002")
    assert "sensitive" not in str(exc.value)
    assert "test-token" not in str(exc.value)


@pytest.mark.parametrize("response", [[], {"value": []}])
def test_read_access_probe_accepts_both_documented_collection_shapes(make_client, response):
    http = FakeHttp(FakeResponse(200, response))
    assert make_client(http).check_read_access() is None
    method, url, kwargs = http.calls[0]
    assert method == "GET"
    assert url.endswith("/sandboxGroups/group/sandboxes")
    assert kwargs["allow_redirects"] is False


def test_read_access_probe_rejects_an_invalid_success_response(make_client):
    http = FakeHttp(FakeResponse(200, {"unexpected": "value"}))
    with pytest.raises(AzureSandboxError, match="invalid collection"):
        make_client(http).check_read_access()


def test_sandbox_ids_are_not_assumed_to_be_uuids(make_client):
    http = FakeHttp(FakeResponse(200, {"state": "Running"}))
    assert make_client(http).get("sandbox-123")["state"] == "Running"
    assert http.calls[0][1].endswith("/sandboxes/sandbox-123")
    with pytest.raises(ValueError):
        make_client(http).get("../other")


def test_stop_resume_and_delete_use_documented_paths(make_client):
    http = FakeHttp(FakeResponse(200, {"id": "snapshot"}))
    client = make_client(http)
    assert client.stop("sandbox-123") == {"id": "snapshot"}
    assert http.calls[-1][1].endswith("/sandboxes/sandbox-123/stop")
    http.response = FakeResponse(200, {"id": "sandbox-123", "state": "Running"})
    assert client.resume("sandbox-123")["state"] == "Running"
    assert http.calls[-1][1].endswith("/sandboxes/sandbox-123/resume")
    http.response = FakeResponse(204, None)
    assert client.delete("sandbox-123") is None
    assert http.calls[-1][0] == "DELETE"


def test_lifecycle_timeout_is_not_reported_as_success_or_automatically_retried(make_client):
    http = FakeHttp(error=requests.Timeout())
    with pytest.raises(AmbiguousOperationError):
        make_client(http).stop("sandbox-123")
    assert len(http.calls) == 1


@pytest.mark.parametrize("operation", ["stop", "resume", "delete"])
def test_accepted_but_unconfirmed_lifecycle_operation_requires_reconciliation(make_client, operation):
    http = FakeHttp(FakeResponse(202, {"state": "InProgress"}))
    with pytest.raises(AmbiguousOperationError):
        getattr(make_client(http), operation)("sandbox-123")
    assert len(http.calls) == 1


def test_command_uses_documented_endpoint_and_quotes_arguments(make_client):
    http = FakeHttp(FakeResponse(200, {"exitCode": 0, "stdout": "ok", "stderr": ""}))
    args = ["space value", "$(touch /tmp/unwanted)", "single'quote", "", "line\nbreak"]
    result = make_client(http).execute_command(
        "sandbox-123", command="/usr/bin/example", args=args, working_directory="/work dir",
    )
    method, url, kwargs = http.calls[0]
    assert method == "POST"
    assert url.endswith("/sandboxes/sandbox-123/executeShellCommand")
    assert set(kwargs["json"]) == {"command", "workingDirectory"}
    assert shlex.split(kwargs["json"]["command"]) == ["/usr/bin/example", *args]
    assert kwargs["json"]["workingDirectory"] == "/work dir"
    assert result["stdout"] == "ok"


@pytest.mark.skipif(os.name != "posix", reason="The remote Sandbox uses a POSIX shell.")
def test_command_arguments_cannot_inject_shell_commands(make_client, tmp_path):
    marker = tmp_path / "injected"
    argument = f"safe; touch {shlex.quote(str(marker))}; #"
    http = FakeHttp(FakeResponse(200, {"exitCode": 0, "stdout": "", "stderr": ""}))
    make_client(http).execute_command(
        "sandbox-123", command=sys.executable,
        args=["-c", "import sys; print(sys.argv[1])", argument],
    )
    sent_command = http.calls[0][2]["json"]["command"]
    result = subprocess.run(
        ["/bin/sh", "-c", sent_command], check=True, capture_output=True, text=True,
    )
    assert result.stdout.strip() == argument
    assert not marker.exists()


@pytest.mark.parametrize(
    ("command", "args"),
    [("", []), ("example\0", []), ("example", ["bad\0arg"])],
)
def test_command_rejects_invalid_executable_and_arguments(make_client, command, args):
    http = FakeHttp()
    with pytest.raises(ValueError):
        make_client(http).execute_command("sandbox-123", command=command, args=args)
    assert not http.calls


@pytest.mark.parametrize("working_directory", ["", "/tmp/bad\0directory"])
def test_command_rejects_invalid_working_directory(make_client, working_directory):
    http = FakeHttp()
    with pytest.raises(ValueError):
        make_client(http).execute_command(
            "sandbox-123", command="true", args=[], working_directory=working_directory,
        )
    assert not http.calls


def test_command_timeout_is_ambiguous_and_never_automatically_retried(make_client):
    http = FakeHttp(error=requests.Timeout())
    with pytest.raises(AmbiguousOperationError):
        make_client(http).execute_command("sandbox-123", command="true", args=[])
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "response",
    [
        {"stdout": "", "stderr": ""},
        {"exitCode": True, "stdout": "", "stderr": ""},
        {"exitCode": 0, "stdout": ["not text"], "stderr": ""},
    ],
)
def test_invalid_command_response_is_ambiguous(make_client, response):
    http = FakeHttp(FakeResponse(200, response))
    with pytest.raises(AmbiguousOperationError):
        make_client(http).execute_command("sandbox-123", command="true", args=[])


def test_nonzero_command_exit_is_reported_without_exposing_output(make_client):
    http = FakeHttp(FakeResponse(200, {
        "exitCode": 7, "stdout": "private-output", "stderr": "private-error",
    }))
    with pytest.raises(AzureSandboxCommandError) as exc:
        make_client(http).execute_command("sandbox-123", command="false", args=[])
    assert exc.value.exit_code == 7
    assert "private" not in str(exc.value)


@pytest.mark.parametrize("status", [202, 303])
def test_unconfirmed_creation_is_not_safe_to_retry_without_reconciliation(make_client, status):
    http = FakeHttp(FakeResponse(status, {"id": "maybe-created"}))
    with pytest.raises(AmbiguousCreateError):
        make_client(http).create(disk_name="copilot", labels={"request": "42"})
    assert len(http.calls) == 1
