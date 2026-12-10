from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
import sys
from threading import Barrier

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.azure_sandboxes import (
    AmbiguousCreateError,
    AmbiguousOperationError,
    AzureSandboxAccessDenied,
    AzureSandboxAuthenticationError,
    AzureSandboxCommandError,
    AzureSandboxError,
    AzureSandboxHttpError,
)
from backend.device_flow import DeviceFlowStatus
from backend.device_codes import DeviceCodeCipher
from backend.models import AuditEntry, Base, SandboxConditionalKeepalive, SandboxRequest, SandboxResource, User, new_uuid, utcnow
from backend.service import (
    ConflictError,
    cancel_activation,
    decide_request,
    enqueue_activation,
    enqueue_resource_operation,
    reconcile_created_resource,
    refresh_resource_status,
    reserve_pat_update,
    finish_pat_update_submission,
    retry_resource,
    submit_request,
)
from backend.worker import HostInitializationError, SandboxWorker, claim_next, main


class FakeAzure:
    def __init__(self, create_error=None):
        self.calls = []
        self.create_error = create_error
        self.state = "Running"

    def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        if self.create_error:
            raise self.create_error
        return {"id": "sandbox-123", "state": "Running"}

    def get(self, sandbox_id):
        self.calls.append(("get", sandbox_id))
        return {"id": sandbox_id, "state": self.state}

    def stop(self, sandbox_id):
        self.calls.append(("stop", sandbox_id))
        self.state = "Stopped"
        return {"id": "snapshot-123"}

    def resume(self, sandbox_id):
        self.calls.append(("resume", sandbox_id))
        self.state = "Running"
        return {"id": sandbox_id, "state": "Running"}

    def delete(self, sandbox_id):
        self.calls.append(("delete", sandbox_id))


def resource_one(db: Session, resource_id: str) -> SandboxResource:
    resource = db.get(SandboxResource, resource_id)
    assert resource is not None
    return resource


def user_one(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    assert user is not None
    return user


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'worker.db'}", hide_parameters=True)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def queued_resource(engine):
    with Session(engine, expire_on_commit=False) as db:
        owner = User(
            github_id=1,
            login="owner",
            copilot_authorized=True,
            copilot_token_ciphertext="encrypted-placeholder",
        )
        admin = User(github_id=2, login="admin")
        db.add_all([owner, admin])
        db.commit()
        application = submit_request(db, owner, "build")
        decide_request(db, admin, application.id, "approve")
        resource = db.scalar(select(SandboxResource))
        assert resource is not None
        resource.device_auth_status = "legacy"
        resource.provisioning_status = "queued"
        resource.operation_type = "create"
        resource.operation_stage = "queued"
        resource.operation_id = new_uuid()
        resource.next_attempt_at = utcnow()
        db.commit()
        resource_id = resource.id
        return resource_id, owner.id


@pytest.fixture
def activation_resource(engine):
    with Session(engine, expire_on_commit=False) as db:
        owner = User(github_id=11, login="owner")
        admin = User(github_id=12, login="admin")
        db.add_all([owner, admin])
        db.commit()
        application = submit_request(db, owner, "device authorization")
        decide_request(db, admin, application.id, "approve")
        assert application.resource is not None
        resource_id = application.resource.id
        enqueue_activation(db, owner, resource_id)
        return resource_id, owner.id


class FakeDeviceFlow:
    def __init__(self, statuses):
        self.statuses = iter(statuses)
        self.calls = []

    def start(self, client, sandbox_id, operation_id):
        self.calls.append(("start", sandbox_id, operation_id))

    def status(self, client, sandbox_id, operation_id):
        self.calls.append(("status", sandbox_id, operation_id))
        return next(self.statuses)

    def cancel(self, client, sandbox_id, operation_id):
        self.calls.append(("cancel", sandbox_id, operation_id))


@pytest.fixture
def code_cipher():
    return DeviceCodeCipher(Fernet.generate_key().decode("ascii"))


def make_due(engine, resource_id):
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.next_attempt_at = utcnow()
        db.commit()


@pytest.fixture
def renewal_resource(engine, queued_resource):
    resource_id, owner_id = queued_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-original"
        resource.pat_credential_name = "credential-original"
        resource.pat_activated_at = utcnow()
        resource.device_auth_status = "pat_ready"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.operation_type = None
        db.commit()
        resource = reserve_pat_update(db, user_one(db, owner_id), resource_id)
        finish_pat_update_submission(db, resource_id, resource.operation_id, outcome="accepted")
    return resource_id


class RenewalWorkerAzure(FakeAzure):
    def __init__(self, *, state="Running", probe_error=None):
        super().__init__()
        self.state, self.probe_error = state, probe_error
        self.credential_state = "Ready"

    def get_credential_state(self, name):
        self.calls.append(("credential_get", name))
        return self.credential_state

    def execute_command(self, sandbox_id, **kwargs):
        self.calls.append(("execute", sandbox_id))
        assert kwargs["command"] == "python3"
        if self.probe_error:
            raise self.probe_error
        return {"exitCode": 0, "stdout": "copilot-model-list=passed\n"}


@pytest.mark.parametrize("state", ["Running", "Stopped"])
def test_pat_renewal_worker_preserves_original_and_checks_models(engine, renewal_resource, state):
    azure = RenewalWorkerAzure(state=state)
    worker = SandboxWorker(engine, azure, disk_name="unused", worker_id="renewal")
    for _ in range(6):
        make_due(engine, renewal_resource)
        if not worker.run_once():
            break
    with Session(engine) as db:
        resource = resource_one(db, renewal_resource)
        assert resource.pat_update_status == "applied" and resource.pat_updated_at is not None
        assert resource.pat_verification_status == "passed" and resource.pat_verified_at is not None
        assert resource.azure_sandbox_id == "sandbox-original" and resource.pat_credential_name == "credential-original"
        assert resource.lifecycle_status == "running" and resource.operation_type is None
        assert resource.readiness_status == "manual_verification_required"
    assert len([c for c in azure.calls if c[0] == "resume"]) == (1 if state == "Stopped" else 0)
    assert len([c for c in azure.calls if c[0] == "execute"]) == 1
    assert not any(c[0] in ("create", "delete", "stop") for c in azure.calls)


@pytest.mark.parametrize("error, verification", [
    (AzureSandboxCommandError(31), "failed"),
    (AzureSandboxCommandError(33), "failed"),
    (AmbiguousOperationError("private diagnostic"), "unknown"),
])
def test_pat_renewal_model_failure_never_erases_applied_credential(engine, renewal_resource, error, verification):
    azure = RenewalWorkerAzure(probe_error=error)
    worker = SandboxWorker(engine, azure, disk_name="unused", worker_id="renewal")
    for _ in range(3):
        assert worker.run_once()
    assert not worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, renewal_resource)
        assert resource.pat_update_status == "applied"
        assert resource.pat_verification_status == verification and resource.pat_verified_at is None
        assert resource.lifecycle_status == "running" and resource.provisioning_status == "completed"
        assert resource.readiness_status != "ready"
    assert not any(c[0] in ("resume", "create", "stop", "delete") for c in azure.calls)


def test_pat_renewal_creating_waits_and_interrupted_put_never_repeats(engine, renewal_resource):
    azure = RenewalWorkerAzure()
    azure.credential_state = "Creating"
    worker = SandboxWorker(engine, azure, disk_name="unused", worker_id="renewal")
    assert worker.run_once()
    assert not worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, renewal_resource)
        assert resource.pat_update_status == "submitting"
        resource.operation_stage = "pat_update_credential_in_flight"
        resource.next_attempt_at = utcnow()
        db.commit()
    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls == [("credential_get", "credential-original")]
    with Session(engine) as db:
        resource = resource_one(db, renewal_resource)
        assert resource.pat_update_status == "unknown"
        assert resource.provisioning_status == "needs_reconciliation" and resource.lifecycle_status == "running"


def test_activation_without_both_drivers_never_creates_cloud_resource(engine, activation_resource):
    resource_id, _ = activation_resource
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    assert azure.calls == []
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "failed"
        assert resource.last_error_code == "activation_unavailable"
        assert resource.azure_sandbox_id is None


def test_pat_activation_creates_referenced_sandbox_and_starts_host(engine, activation_resource):
    resource_id, _ = activation_resource
    environment_name = "Example_SandBox_Env-9"
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.environment_name = environment_name
        operation_id = resource.operation_id
        resource.device_auth_status = "pat_pending"
        resource.pat_credential_name = "pat-one"
        resource.operation_stage = "pat_credential_check"
        db.commit()

    class Azure(FakeAzure):
        def get_credential_state(self, name):
            self.calls.append(("credential", name))
            return "Ready"

    azure = Azure()
    hosts = []
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        pat_initializer=lambda _client, resource, _owner: hosts.append(
            (resource.azure_sandbox_id, resource.environment_name)
        ),
    )
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as db:
        assert resource_one(db, resource_id).pat_activated_at is None
    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls[0] == ("credential", "pat-one")
    assert azure.calls[1][0] == "create"
    assert azure.calls[1][1]["credential_name"] == "pat-one"
    assert azure.calls[1][1]["labels"] == {
        "platform-resource": resource_id,
        "platform-operation": operation_id,
        "environment-name": environment_name,
        "type": "copilot cli",
    }
    assert hosts == [("sandbox-123", environment_name)]
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "completed"
        assert resource.device_auth_status == "pat_ready"
        assert resource.readiness_status == "manual_verification_required"
        assert resource.pat_activated_at is not None


@pytest.mark.parametrize(
    ("exit_code", "expected_status", "expected_error"),
    [
        (17, "needs_reconciliation", "operation_outcome_unknown"),
        (15, "needs_reconciliation", "operation_outcome_unknown"),
        (20, "needs_reconciliation", "operation_outcome_unknown"),
        (18, "failed", "copilot_cli_version_unsupported"),
    ],
)
def test_pat_host_update_and_cleanup_failures_are_safe(
    engine, activation_resource, exit_code, expected_status, expected_error
):
    resource_id, _ = activation_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.lifecycle_status = "running"
        resource.device_auth_status = "pat_ready"
        resource.pat_credential_name = "pat-one"
        resource.operation_stage = "pat_host_start"
        db.commit()

    def failed(*_args):
        raise AzureSandboxCommandError(exit_code)

    worker = SandboxWorker(engine, FakeAzure(), disk_name="copilot", worker_id="worker-1", pat_initializer=failed)
    assert worker.run_once()
    assert not worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == expected_status
        assert resource.last_error_code == expected_error


def test_pat_activation_waits_until_credential_ready(engine, activation_resource):
    resource_id, _ = activation_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.device_auth_status = "pat_pending"
        resource.pat_credential_name = "pat-one"
        resource.operation_stage = "pat_credential_check"
        db.commit()

    class Azure(FakeAzure):
        def get_credential_state(self, name):
            self.calls.append(("credential", name))
            return "Pending"

    azure = Azure()
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1", pat_initializer=lambda *_: None,
    )
    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls == [("credential", "pat-one")]
    with Session(engine) as db:
        assert resource_one(db, resource_id).operation_stage == "pat_credential_check"


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (AzureSandboxHttpError(400), "azure_create_http_400"),
        (AzureSandboxAuthenticationError("sensitive-placeholder"), "azure_identity_failed"),
        (ValueError("sensitive-placeholder"), "azure_create_invalid_configuration"),
    ],
)
def test_pat_create_failure_reports_safe_diagnostics(engine, activation_resource, error, expected_code):
    resource_id, _ = activation_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.device_auth_status = "pat_ready"
        resource.pat_credential_name = "pat-one"
        db.commit()
    azure = FakeAzure(create_error=error)
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", pat_initializer=lambda *_: None)
    assert worker.run_once()
    assert not worker.run_once()
    assert [action for action, _ in azure.calls] == ["create"]
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.last_error_code == expected_code
        assert resource.device_auth_status == "pat_ready"
        assert "sensitive-placeholder" not in resource.diagnostic_details


def test_create_diagnostics_are_scoped_to_one_resource_and_attempt(engine, activation_resource):
    resource_id, _ = activation_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.device_auth_status = "pat_ready"
        resource.pat_credential_name = "pat-one"
        db.commit()
    azure = FakeAzure(create_error=AzureSandboxHttpError(400, "disk_image"))
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        pat_initializer=lambda *_: None, diagnostic_resource_id=resource_id,
    )
    assert worker.run_once()
    assert azure.calls[0][1]["diagnose_error"] is True
    assert worker.diagnostic_resource_id is None
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.last_error_code == "azure_create_http_400_disk_image"


def test_azure_access_denied_is_reported_without_an_automatic_retry(
    engine, activation_resource, code_cipher,
):
    resource_id, _ = activation_resource
    azure = FakeAzure(create_error=AzureSandboxAccessDenied("HTTP 403"))
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        device_flow=FakeDeviceFlow([]), device_code_cipher=code_cipher, initializer=lambda *_: None,
    )
    assert worker.run_once()
    assert not worker.run_once()
    assert len(azure.calls) == 1
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.last_error_code == "azure_access_denied"
        assert resource.azure_sandbox_id is None
        assert resource.device_auth_status == "failed"


def test_read_only_preflight_does_not_require_a_database_or_image(monkeypatch, capsys):
    calls = []

    class ReadOnlyClient:
        def check_read_access(self):
            calls.append("read")

    monkeypatch.setattr(sys, "argv", ["worker", "--check-azure"])
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("AZURE_SANDBOX_DISK_IMAGE", raising=False)
    monkeypatch.setattr("backend.worker.create_client_from_env", ReadOnlyClient)
    main()
    assert calls == ["read"]
    assert "read succeeded" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (AzureSandboxAccessDenied("private"), "HTTP 403"),
        (AzureSandboxAuthenticationError("private"), "authentication failed"),
        (AzureSandboxHttpError(404), "HTTP 404"),
        (AzureSandboxError("private"), "check failed"),
        (ValueError("private"), "invalid or incomplete"),
    ],
)
def test_preflight_reports_safe_errors(monkeypatch, error, message):
    def failed():
        raise error

    monkeypatch.setattr(sys, "argv", ["worker", "--check-azure"])
    monkeypatch.setattr("backend.worker.create_client_from_env", failed)
    with pytest.raises(SystemExit) as exc:
        main()
    assert message in str(exc.value)
    assert "private" not in str(exc.value)


def test_device_activation_starts_host_only_after_user_authorization(engine, activation_resource, code_cipher):
    resource_id, owner_id = activation_resource
    expires = utcnow() + timedelta(minutes=5)
    device = FakeDeviceFlow([
        DeviceFlowStatus("awaiting_user", user_code="TEST-1234", expires_at=expires),
        DeviceFlowStatus("authorized", observed_login="owner"),
    ])
    azure = FakeAzure()
    initialized = []
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1", device_flow=device,
        device_code_cipher=code_cipher,
        initializer=lambda _client, resource, owner: initialized.append((resource.id, owner.id)),
    )
    assert worker.run_once()
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.device_auth_status == "awaiting_user"
        assert resource.device_user_code_ciphertext is not None and resource.operation_id is not None
        assert "TEST-1234" not in resource.device_user_code_ciphertext
        assert code_cipher.decrypt(resource.device_user_code_ciphertext, resource.id, resource.operation_id) == "TEST-1234"
        assert resource.readiness_status != "ready"
        assert not initialized
    make_due(engine, resource_id)
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.device_auth_status == "authorized"
        assert resource.device_user_code_ciphertext is None
        assert resource.operation_stage == "host_start"
        assert not initialized
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "completed"
        assert resource.readiness_status == "manual_verification_required"
        assert initialized == [(resource_id, owner_id)]
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopped"
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "resume")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "running"
        assert resource.readiness_status == "manual_verification_required"
    assert [call[0] for call in azure.calls].count("create") == 1


@pytest.mark.parametrize(
    "bad_status",
    [
        DeviceFlowStatus("authorized"),
        DeviceFlowStatus("awaiting_user", user_code="TEST-1234<script>", expires_at=utcnow() + timedelta(minutes=5)),
    ],
)
def test_invalid_or_unannounced_device_results_never_start_host(engine, activation_resource, bad_status, code_cipher):
    resource_id, _ = activation_resource
    initialized = []
    worker = SandboxWorker(
        engine, FakeAzure(), disk_name="copilot", worker_id="worker-1",
        device_flow=FakeDeviceFlow([bad_status]), device_code_cipher=code_cipher,
        initializer=lambda *_: initialized.append(True),
    )
    assert worker.run_once()
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.device_user_code_ciphertext is None
        assert resource.readiness_status == "not_ready"
    assert not initialized


def test_discovered_account_mismatch_stops_before_host_start(engine, activation_resource, code_cipher):
    resource_id, _ = activation_resource
    device = FakeDeviceFlow([
        DeviceFlowStatus("awaiting_user", user_code="TEST-1234", expires_at=utcnow() + timedelta(minutes=5)),
        DeviceFlowStatus("authorized", observed_login="another-user"),
    ])
    initialized = []
    worker = SandboxWorker(
        engine, FakeAzure(), disk_name="copilot", worker_id="worker-1",
        device_flow=device, device_code_cipher=code_cipher, initializer=lambda *_: initialized.append(True),
    )
    assert worker.run_once() and worker.run_once() and worker.run_once()
    make_due(engine, resource_id)
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.last_error_code == "activation_identity_mismatch"
        assert resource.device_user_code_ciphertext is None
        assert resource.readiness_status == "not_ready"
    assert not initialized


def test_expired_device_flow_retries_without_creating_another_sandbox(engine, activation_resource, code_cipher):
    resource_id, owner_id = activation_resource
    device = FakeDeviceFlow([
        DeviceFlowStatus("awaiting_user", user_code="TEST-1234", expires_at=utcnow() + timedelta(minutes=5)),
        DeviceFlowStatus("expired"),
    ])
    azure = FakeAzure()
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        device_flow=device, device_code_cipher=code_cipher, initializer=lambda *_: None,
    )
    assert worker.run_once() and worker.run_once() and worker.run_once()
    make_due(engine, resource_id)
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.device_auth_status == "expired"
        assert resource.device_user_code_ciphertext is None
        assert resource.last_error_code == "device_authorization_expired"
        enqueue_activation(db, user_one(db, owner_id), resource_id)
        assert resource.operation_stage == "device_start"
    assert worker.run_once()
    assert [call[0] for call in azure.calls].count("create") == 1


def test_cancelled_device_flow_clears_code_and_retains_sandbox(engine, activation_resource, code_cipher):
    resource_id, owner_id = activation_resource
    device = FakeDeviceFlow([
        DeviceFlowStatus("awaiting_user", user_code="TEST-1234", expires_at=utcnow() + timedelta(minutes=5)),
    ])
    azure = FakeAzure()
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        device_flow=device, device_code_cipher=code_cipher, initializer=lambda *_: None,
    )
    assert worker.run_once() and worker.run_once() and worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        cancel_activation(db, user_one(db, owner_id), resource_id)
        resource = resource_one(db, resource_id)
        assert resource.operation_stage == "cancel_device"
        assert resource.device_user_code_ciphertext is None
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.device_auth_status == "cancelled"
        assert resource.lifecycle_status == "running"
        assert resource.operation_type is None
    assert any(call[0] == "cancel" for call in device.calls)


def test_stalled_device_flow_is_cancelled_at_platform_deadline(engine, activation_resource, code_cipher):
    resource_id, _ = activation_resource
    device = FakeDeviceFlow([])
    worker = SandboxWorker(
        engine, FakeAzure(), disk_name="copilot", worker_id="worker-1",
        device_flow=device, device_code_cipher=code_cipher, initializer=lambda *_: None,
    )
    assert worker.run_once() and worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.device_code_expires_at = utcnow() - timedelta(seconds=1)
        resource.next_attempt_at = utcnow()
        db.commit()
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.device_auth_status == "expired"
        assert resource.operation_type is None
        assert resource.lifecycle_status == "running"
    assert any(call[0] == "cancel" for call in device.calls)


def test_unavailable_initializer_blocks_before_creating_a_billable_resource(engine, queued_resource):
    resource_id, _ = queued_resource
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")

    assert worker.run_once()
    assert azure.calls == []
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "failed"
        assert resource.last_error_code == "host_initializer_unavailable"
        assert resource.readiness_status != "ready"


def test_creation_waits_for_running_before_initializing(engine, queued_resource):
    resource_id, _ = queued_resource

    class CreatingAzure(FakeAzure):
        def create(self, **kwargs):
            self.calls.append(("create", kwargs))
            return {"id": "sandbox-123", "state": "Creating"}

    azure = CreatingAzure()
    initializations = []
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        initializer=lambda *_: initializations.append("initialized"),
    )
    assert worker.run_once()
    with Session(engine) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.lifecycle_status == "starting"
        assert resource.operation_stage == "awaiting_running"
        resource.next_attempt_at = utcnow()
        db.commit()
    assert worker.run_once()
    assert initializations == []
    assert worker.run_once()
    assert initializations == ["initialized"]


def test_worker_forwards_configured_image_and_resources(engine, queued_resource):
    resource_id, _ = queued_resource
    environment_name = f"{'A' * 85}_SandBox_Env-17"
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.environment_name = environment_name
        operation_id = resource.operation_id
        db.commit()
    azure = FakeAzure()
    worker = SandboxWorker(
        engine, azure, disk_name="image-id", worker_id="worker-1",
        initializer=lambda *_: None, disk_image_is_public=False,
        cpu="2", memory="4Gi", auto_suspend_seconds=900,
    )
    assert worker.run_once()
    arguments = azure.calls[0][1]
    assert arguments["disk_name"] == "image-id"
    assert arguments["disk_image_is_public"] is False
    assert (arguments["cpu"], arguments["memory"], arguments["auto_suspend_seconds"]) == ("2", "4Gi", 900)
    assert "credential_name" not in arguments
    assert arguments["labels"] == {
        "platform-resource": resource_id,
        "platform-operation": operation_id,
        "environment-name": environment_name,
        "type": "copilot cli",
    }


@pytest.mark.parametrize(
    ("environment_name", "sandbox_type"),
    [("Example__Env", "copilot"), ("A" * 101, "copilot"), ("Example_Env", "vscode")],
)
def test_invalid_correspondence_metadata_fails_before_creation(engine, queued_resource, environment_name, sandbox_type):
    resource_id, _ = queued_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.environment_name = environment_name
        resource.application.sandbox_type = sandbox_type
        db.commit()
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)

    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls == []
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "failed"
        assert resource.last_error_code == "azure_create_invalid_configuration"
        assert resource.azure_sandbox_id is None
        assert db.scalar(select(AuditEntry.id).where(
            AuditEntry.target_id == resource_id, AuditEntry.action == "operation_failed",
        )) is not None


def test_create_timeout_never_causes_an_automatic_second_create(engine, queued_resource):
    resource_id, _ = queued_resource
    azure = FakeAzure(create_error=AmbiguousCreateError("unknown"))
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)

    assert worker.run_once()
    assert not worker.run_once()
    assert len(azure.calls) == 1
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.azure_sandbox_id is None


def test_reconciliation_attaches_only_a_matching_existing_sandbox(engine, queued_resource):
    resource_id, _ = queued_resource
    failing = FakeAzure(create_error=AmbiguousCreateError("unknown"))
    worker = SandboxWorker(engine, failing, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        original_operation_id = resource.operation_id
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        reconcile_created_resource(db, admin, resource_id, "existing-sandbox")
        assert resource.operation_id != original_operation_id
        assert resource.reconciliation_source_operation_id == original_operation_id

    class MatchingAzure(FakeAzure):
        def get(self, sandbox_id):
            self.calls.append(("get", sandbox_id))
            return {
                "id": sandbox_id,
                "state": "Running",
                "labels": {
                    "platform-resource": resource_id,
                    "platform-operation": original_operation_id,
                },
            }

    azure = MatchingAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-2")
    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls == [("get", "existing-sandbox")]
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.azure_sandbox_id == "existing-sandbox"
        assert resource.operation_id == original_operation_id
        assert resource.reconciliation_candidate_id is None
        assert resource.provisioning_status == "failed"
        assert resource.lifecycle_status == "running"
        assert resource.readiness_status == "not_ready"
        assert resource.failed_operation_type == "initialize"
        actions = set(db.scalars(select(AuditEntry.action)).all())
        assert {"create_reconciliation_requested", "create_reconciliation_matched"} <= actions


@pytest.mark.parametrize("mismatch", ["id", "resource", "operation", "state", "unavailable"])
def test_unverified_reconciliation_never_retries_creation(engine, queued_resource, mismatch):
    resource_id, _ = queued_resource
    failing = FakeAzure(create_error=AmbiguousCreateError("unknown"))
    worker = SandboxWorker(engine, failing, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        original_operation_id = resource.operation_id
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        reconcile_created_resource(db, admin, resource_id, "candidate-sandbox")

    class MismatchingAzure(FakeAzure):
        def get(self, sandbox_id):
            self.calls.append(("get", sandbox_id))
            if mismatch == "unavailable":
                raise AzureSandboxError("Azure unavailable")
            return {
                "id": "different" if mismatch == "id" else sandbox_id,
                "state": "Creating" if mismatch == "state" else "Running",
                "labels": {
                    "platform-resource": "different" if mismatch == "resource" else resource_id,
                    "platform-operation": "different" if mismatch == "operation" else original_operation_id,
                },
            }

    azure = MismatchingAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-2")
    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls == [("get", "candidate-sandbox")]
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.azure_sandbox_id is None
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.operation_id == original_operation_id
        assert resource.operation_type is None
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        with pytest.raises(ConflictError):
            retry_resource(db, admin, resource_id)
        reconcile_created_resource(db, admin, resource_id, "another-candidate")
        assert resource.reconciliation_source_operation_id == original_operation_id


def test_reconciliation_does_not_attach_an_id_already_used_by_another_resource(engine, queued_resource):
    resource_id, owner_id = queued_resource
    failing = FakeAzure(create_error=AmbiguousCreateError("unknown"))
    worker = SandboxWorker(engine, failing, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        original_operation_id = resource.operation_id
        application = SandboxRequest(user_id=owner_id, purpose="other", status="approved")
        db.add(application)
        db.flush()
        db.add(SandboxResource(
            request_id=application.id, owner_user_id=owner_id, environment_name="other-env-sandbox",
            azure_sandbox_id="already-associated",
        ))
        db.commit()
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        reconcile_created_resource(db, admin, resource_id, "already-associated")

    class DuplicateAzure(FakeAzure):
        def get(self, sandbox_id):
            return {
                "id": sandbox_id, "state": "Running",
                "labels": {"platform-resource": resource_id, "platform-operation": original_operation_id},
            }

    worker = SandboxWorker(engine, DuplicateAzure(), disk_name="copilot", worker_id="worker-2")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.azure_sandbox_id is None
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.operation_type is None
        assert resource.operation_id == original_operation_id


def test_expired_create_lease_is_reconciled_without_repeating_create(engine, queued_resource):
    resource_id, _ = queued_resource
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.operation_stage = "create_in_flight"
        resource.lease_owner = "crashed-worker"
        resource.lease_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="replacement", initializer=lambda *_: None)

    assert worker.run_once()
    assert azure.calls == []
    with Session(engine) as db:
        assert resource_one(db, resource_id).provisioning_status == "needs_reconciliation"


def test_creation_and_initialization_remain_manually_unverified(engine, queued_resource):
    resource_id, owner_id = queued_resource
    azure = FakeAzure()
    initializations = []
    worker = SandboxWorker(
        engine, azure, disk_name="copilot", worker_id="worker-1",
        initializer=lambda client, resource, owner: initializations.append((resource.id, owner.github_id)),
    )

    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.azure_sandbox_id == "sandbox-123"
        assert resource.provisioning_status == "initializing"
        assert resource.readiness_status != "ready"
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        owner = user_one(db, owner_id)
        assert resource.provisioning_status == "completed"
        assert resource.readiness_status == "manual_verification_required"
        assert initializations == [(resource_id, owner.github_id)]
        enqueue_resource_operation(db, owner, resource_id, "stop")
    assert worker.run_once()
    assert worker.run_once()
    assert [call[0] for call in azure.calls] == ["create", "get", "stop", "get"]
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopped"
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "resume")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "running"
        assert resource.readiness_status == "manual_verification_required"


def test_new_initialized_plan_is_atomic_and_stop_resume_delete_invalidate_it(engine, queued_resource):
    resource_id, owner_id = queued_resource
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-keepalive",
                           initializer=lambda *_: None, keepalive_enabled=True)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as session:
        plan = session.get(SandboxConditionalKeepalive, resource_id)
        assert plan is not None
        assert plan.interval_seconds == 180
        assert plan.next_check_at > plan.enabled_at
        owner = user_one(session, owner_id)
        enqueue_resource_operation(session, owner, resource_id, "stop")
        session.refresh(plan)
        assert plan.generation == 1
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as session:
        enqueue_resource_operation(session, user_one(session, owner_id), resource_id, "resume")
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as session:
        plan = session.get(SandboxConditionalKeepalive, resource_id)
        assert plan.generation == 2
        assert plan.next_check_at.replace(tzinfo=timezone.utc) > utcnow()
        from backend.service import delete_resource
        delete_resource(session, user_one(session, owner_id), resource_id)
        session.refresh(plan)
        assert plan.status == "disabled"
        assert plan.generation == 3


def test_disabled_keepalive_does_not_register_new_plan(engine, queued_resource):
    resource_id, _ = queued_resource
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-ordinary",
                           initializer=lambda *_: None)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as session:
        assert session.get(SandboxConditionalKeepalive, resource_id) is None


def test_workers_cannot_claim_the_same_operation(engine, queued_resource):
    barrier = Barrier(2)

    def claim(worker_id):
        with Session(engine) as db:
            barrier.wait(timeout=10)
            return claim_next(db, worker_id=worker_id, lease_seconds=120)

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(claim, ("worker-1", "worker-2")))
    assert sum(value is not None for value in claims) == 1


def test_authorization_expiring_before_worker_claim_prevents_creation(engine, queued_resource):
    resource_id, owner_id = queued_resource
    with Session(engine) as db:
        user_one(db, owner_id).copilot_auth_status = "expired"
        db.commit()
    azure = FakeAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)

    assert worker.run_once()
    assert azure.calls == []
    with Session(engine) as db:
        assert resource_one(db, resource_id).provisioning_status == "awaiting_reauthorization"


def test_failed_stop_can_be_retried_without_recreating_sandbox(engine, queued_resource):
    resource_id, owner_id = queued_resource

    class StopFailure(FakeAzure):
        def stop(self, sandbox_id):
            self.calls.append(("stop", sandbox_id))
            raise AzureSandboxError("HTTP 403")

    azure = StopFailure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "completed"
        assert resource.failed_operation_type == "stop"
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        retry_resource(db, admin, resource_id)
        assert resource.operation_type == "stop"
        assert resource.lifecycle_status == "stopping"


def test_unconfirmed_stop_is_not_reported_as_stopped(engine, queued_resource):
    resource_id, owner_id = queued_resource

    class AcceptedStop(FakeAzure):
        def stop(self, sandbox_id):
            self.calls.append(("stop", sandbox_id))
            raise AmbiguousOperationError("HTTP 202")

    azure = AcceptedStop()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.lifecycle_status == "unknown"
        assert resource.failed_operation_type == "stop"
        assert resource.operation_type is None


def test_stop_waits_for_confirmed_stopped_state(engine, queued_resource):
    resource_id, owner_id = queued_resource

    class DelayedStop(FakeAzure):
        def __init__(self):
            super().__init__()
            self.states = iter(("Running", "Stopped"))

        def get(self, sandbox_id):
            self.calls.append(("get", sandbox_id))
            return {"id": sandbox_id, "state": next(self.states)}

    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.operation_type = None
        db.commit()
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")

    azure = DelayedStop()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopping"
        assert resource.operation_stage == "awaiting_stopped"
        resource.next_attempt_at = utcnow() - timedelta(seconds=2)
        db.commit()

    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopping"
        assert resource.operation_type == "stop"
        resource.next_attempt_at = utcnow() - timedelta(seconds=2)
        db.commit()

    assert worker.run_once()
    assert not worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopped"
        assert resource.operation_type is None
    assert [call[0] for call in azure.calls] == ["stop", "get", "get"]


def test_stop_state_read_failure_requires_reconciliation(engine, queued_resource, monkeypatch):
    resource_id, owner_id = queued_resource
    monkeypatch.setattr("backend.worker.MAX_STATE_POLLS", 1)

    class FailedStateRead(FakeAzure):
        def get(self, sandbox_id):
            raise AzureSandboxError("Azure state unavailable")

    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.operation_type = None
        db.commit()
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")

    azure = FailedStateRead()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        resource.next_attempt_at = utcnow() - timedelta(seconds=2)
        db.commit()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.lifecycle_status == "unknown"
        assert resource.failed_operation_type == "stop"
        assert resource.operation_type is None


def test_refresh_observes_auto_suspend_without_resuming_sandbox(engine, queued_resource):
    resource_id, owner_id = queued_resource
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.readiness_status = "ready"
        resource.manual_readiness_by = owner_id
        resource.manual_readiness_at = utcnow()
        resource.operation_type = None
        db.commit()
        refresh_resource_status(db, user_one(db, owner_id), resource_id)
        assert resource.readiness_status == "not_checked"
        assert resource.manual_readiness_at is None

    azure = FakeAzure()
    azure.state = "Stopped"
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    assert not worker.run_once()
    assert azure.calls == [("get", "sandbox-123")]
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopped"
        assert resource.readiness_status == "not_checked"
        assert resource.operation_type is None
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "resume")


def test_refresh_running_requires_new_connection_confirmation(engine, queued_resource):
    resource_id, owner_id = queued_resource
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.readiness_status = "ready"
        resource.operation_type = None
        db.commit()
        refresh_resource_status(db, user_one(db, owner_id), resource_id)

    worker = SandboxWorker(engine, FakeAzure(), disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "running"
        assert resource.readiness_status == "manual_verification_required"


@pytest.mark.parametrize("failure", ["error", "wrong_id", "unknown_state"])
def test_refresh_failure_preserves_existing_delivery_error(engine, queued_resource, failure):
    resource_id, owner_id = queued_resource

    class FailedRefresh(FakeAzure):
        def get(self, sandbox_id):
            if failure == "error":
                raise AzureSandboxError("Azure unavailable")
            return {
                "id": "different" if failure == "wrong_id" else sandbox_id,
                "state": "Unknown" if failure == "unknown_state" else "Running",
            }

    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "failed"
        resource.lifecycle_status = "running"
        resource.failed_operation_type = "initialize"
        resource.last_error_code = "host_initialization_failed"
        resource.user_error_message = "Host initialization failed."
        resource.operation_type = None
        db.commit()
        refresh_resource_status(db, user_one(db, owner_id), resource_id)

    worker = SandboxWorker(engine, FailedRefresh(), disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "unknown"
        assert resource.operation_stage == "refresh_failed"
        assert resource.failed_operation_type == "initialize"
        assert resource.last_error_code == "host_initialization_failed"
        assert resource.user_error_message == "Host initialization failed."


def test_refresh_surfaces_disabled_azure_sandbox(engine, queued_resource):
    resource_id, owner_id = queued_resource
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.operation_type = None
        db.commit()
        refresh_resource_status(db, user_one(db, owner_id), resource_id)

    azure = FakeAzure()
    azure.state = "Disabled"
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "disabled"
        assert resource.readiness_status == "not_ready"


def test_stop_retries_state_reads_without_repeating_stop(engine, queued_resource):
    resource_id, owner_id = queued_resource

    class TemporarilyUnavailable(FakeAzure):
        def get(self, sandbox_id):
            self.calls.append(("get", sandbox_id))
            if sum(call[0] == "get" for call in self.calls) == 1:
                raise AzureSandboxError("Azure state unavailable")
            return {"id": sandbox_id, "state": "Stopped"}

    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "running"
        resource.operation_type = None
        db.commit()
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")

    azure = TemporarilyUnavailable()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "stopping"
        resource.next_attempt_at = utcnow() - timedelta(seconds=2)
        db.commit()
    assert worker.run_once()
    with Session(engine) as db:
        assert resource_one(db, resource_id).lifecycle_status == "stopped"
    assert [call[0] for call in azure.calls] == ["stop", "get", "get"]


def test_resume_state_read_failure_requires_reconciliation(engine, queued_resource, monkeypatch):
    resource_id, owner_id = queued_resource
    monkeypatch.setattr("backend.worker.MAX_STATE_POLLS", 1)

    class UnconfirmedResume(FakeAzure):
        def resume(self, sandbox_id):
            self.calls.append(("resume", sandbox_id))
            return {"id": sandbox_id, "state": "Starting"}

        def get(self, sandbox_id):
            raise AzureSandboxError("Azure state unavailable")

    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        resource.azure_sandbox_id = "sandbox-123"
        resource.provisioning_status = "completed"
        resource.lifecycle_status = "stopped"
        resource.operation_type = None
        db.commit()
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "resume")

    azure = UnconfirmedResume()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1")
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.lifecycle_status == "resuming"
        resource.next_attempt_at = utcnow() - timedelta(seconds=2)
        db.commit()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.lifecycle_status == "unknown"
        assert resource.failed_operation_type == "resume"


def test_failed_initialization_can_be_stopped_resumed_and_retried(engine, queued_resource):
    resource_id, owner_id = queued_resource
    azure = FakeAzure()

    def initialize(*_):
        raise HostInitializationError("startup failed")

    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=initialize)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "failed"
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "stop")
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        assert resource.lifecycle_status == "stopped"
        assert resource.failed_operation_type == "initialize"
        assert resource.last_error_code == "host_initialization_failed"
        with pytest.raises(ConflictError):
            retry_resource(db, admin, resource_id)
        enqueue_resource_operation(db, user_one(db, owner_id), resource_id, "resume")
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        resource = resource_one(db, resource_id)
        admin = db.scalar(select(User).where(User.login == "admin"))
        assert admin is not None
        assert resource.lifecycle_status == "running"
        assert resource.provisioning_status == "failed"
        assert resource.readiness_status == "not_ready"
        assert resource.failed_operation_type == "initialize"
        assert resource.last_error_code == "host_initialization_failed"
        retry_resource(db, admin, resource_id)
        assert resource.operation_type == "initialize"


def test_authorization_expiring_during_resume_cannot_become_ready(engine, queued_resource):
    resource_id, owner_id = queued_resource

    class ExpiringAzure(FakeAzure):
        def resume(self, sandbox_id):
            with Session(engine) as db:
                owner = db.get(User, owner_id)
                assert owner is not None
                owner.copilot_auth_status = "expired"
                db.commit()
            return super().resume(sandbox_id)

    azure = ExpiringAzure()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        owner = db.get(User, owner_id)
        assert owner is not None
        enqueue_resource_operation(db, owner, resource_id, "stop")
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine, expire_on_commit=False) as db:
        owner = db.get(User, owner_id)
        assert owner is not None
        enqueue_resource_operation(db, owner, resource_id, "resume")
    assert worker.run_once()
    with Session(engine) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.lifecycle_status == "running"
        assert resource.provisioning_status == "awaiting_reauthorization"
        assert resource.readiness_status == "not_ready"
        assert resource.last_error_code == "copilot_authorization_required"


def test_authorization_expiring_during_initialization_requires_reauthorization(engine, queued_resource):
    resource_id, owner_id = queued_resource
    azure = FakeAzure()

    def initialize(*_):
        with Session(engine) as db:
            user_one(db, owner_id).copilot_auth_status = "expired"
            db.commit()

    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=initialize)
    assert worker.run_once()
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.provisioning_status == "awaiting_reauthorization"
        assert resource.readiness_status == "not_ready"
        assert resource.last_error_code == "copilot_authorization_required"


def test_result_from_worker_that_lost_lease_is_not_applied(engine, queued_resource):
    resource_id, _ = queued_resource

    class LeaseStolen(FakeAzure):
        def create(self, **kwargs):
            self.calls.append(("create", kwargs))
            with Session(engine) as db:
                resource = resource_one(db, resource_id)
                resource.lease_owner = "replacement"
                resource.lease_expires_at = utcnow() - timedelta(seconds=1)
                db.commit()
            return {"id": "sandbox-created", "state": "Running"}

    azure = LeaseStolen()
    worker = SandboxWorker(engine, azure, disk_name="copilot", worker_id="worker-1", initializer=lambda *_: None)
    assert worker.run_once()
    with Session(engine) as db:
        resource = resource_one(db, resource_id)
        assert resource.azure_sandbox_id is None
        assert resource.operation_stage == "create_in_flight"

    replacement = SandboxWorker(engine, azure, disk_name="copilot", worker_id="replacement", initializer=lambda *_: None)
    assert replacement.run_once()
    assert len(azure.calls) == 1
    with Session(engine) as db:
        assert resource_one(db, resource_id).provisioning_status == "needs_reconciliation"
