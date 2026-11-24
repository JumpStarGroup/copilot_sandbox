from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app import create_app
from backend.azure_sandboxes import AmbiguousOperationError
from backend.device_flow import DeviceFlowStatus
from backend.models import AuditEntry, Base, SandboxRequest, SandboxResource, User, utcnow
from backend.worker import SandboxWorker


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "a" * 40,
        "JWT_SECRET": "b" * 40,
        "DEVICE_CODE_KEY": Fernet.generate_key().decode("ascii"),
        "DATABASE_URL": f"sqlite:///{tmp_path / 'test.db'}",
        "GITHUB_CLIENT_ID": "client",
        "GITHUB_CLIENT_SECRET": "secret",
        "PUBLIC_BASE_URL": "http://localhost:8080",
        "COOKIE_SECURE": False,
        "ADMIN_GITHUB_LOGINS": "reviewer",
        "REQUIRE_MIGRATED_DB": False,
    })
    Base.metadata.create_all(app.extensions["db_engine"])
    yield app
    app.extensions["db_engine"].dispose()


@pytest.fixture
def client(app):
    return app.test_client()


class FakeResponse:
    def __init__(self, value):
        self.value = value

    def raise_for_status(self):
        pass

    def json(self):
        return self.value


def login(client, monkeypatch, login="owner", github_id=2):
    monkeypatch.setattr("backend.app.requests.post", lambda *a, **k: FakeResponse({"access_token": "private-token"}))
    monkeypatch.setattr("backend.app.requests.get", lambda *a, **k: FakeResponse({"id": github_id, "login": login}))
    redirect = client.get("/api/auth/github")
    state = parse_qs(urlparse(redirect.location).query)["state"][0]
    assert client.get("/api/auth/callback", query_string={"state": state, "code": "code"}).status_code == 302
    return client.get("/api/session").get_json()


def test_oauth_state_is_required_and_cannot_be_reused(client, monkeypatch):
    redirect = client.get("/api/auth/github")
    state = parse_qs(urlparse(redirect.location).query)["state"][0]
    assert client.get("/api/auth/callback?state=wrong&code=x").status_code == 400
    assert client.get("/api/auth/callback", query_string={"state": state, "code": "x"}).status_code == 400
    profile = login(client, monkeypatch)
    assert profile["login"] == "owner"
    assert profile["authorization_status"] == "not_implemented"
    assert not profile["copilot_authorized"]


def test_oauth_failure_diagnostics_do_not_log_query_secrets(client, caplog):
    response = client.get("/api/auth/callback", query_string={"state": "private-state", "code": "private-code"})
    assert response.status_code == 400
    assert "session_state_present=False" in caplog.text
    assert "private-state" not in caplog.text
    assert "private-code" not in caplog.text


@pytest.mark.parametrize(
    "origin",
    ["https://example.test?query=1", "https://example.test/#fragment", "https://name@example.test", "https://example.test:bad"],
)
def test_invalid_public_origin_is_rejected(tmp_path, origin):
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        create_app({
            "SECRET_KEY": "a" * 40,
            "JWT_SECRET": "b" * 40,
            "DATABASE_URL": f"sqlite:///{tmp_path / 'unused.db'}",
            "GITHUB_CLIENT_ID": "client",
            "GITHUB_CLIENT_SECRET": "secret",
            "PUBLIC_BASE_URL": origin,
        })


@pytest.mark.parametrize("origin", ["http://192.168.1.10:8080", "http://example.test:8080"])
def test_insecure_cookies_reject_non_loopback_origins(tmp_path, origin):
    with pytest.raises(RuntimeError, match="only for a localhost origin"):
        create_app({
            "SECRET_KEY": "a" * 40,
            "JWT_SECRET": "b" * 40,
            "DATABASE_URL": f"sqlite:///{tmp_path / 'unused.db'}",
            "GITHUB_CLIENT_ID": "client",
            "GITHUB_CLIENT_SECRET": "secret",
            "PUBLIC_BASE_URL": origin,
            "COOKIE_SECURE": False,
        })


def test_request_requires_csrf_but_not_prior_copilot_authorization(client, monkeypatch):
    me = login(client, monkeypatch)
    assert client.post("/api/requests", json={"purpose": "test"}).status_code == 403
    response = client.post("/api/requests", headers={"X-CSRF-Token": me["csrf"]}, json={"purpose": "test"})
    assert response.status_code == 201


def test_approval_only_request_does_not_create_cloud_operation(app, client, monkeypatch):
    app.config["APPROVAL_ONLY"] = True
    me = login(client, monkeypatch)
    assert me["approval_only"] is True
    response = client.post("/api/requests", json={"purpose": "test"}, headers={"X-CSRF-Token": me["csrf"]})
    assert response.status_code == 201
    suggestion_path = f"/api/v1/admin/requests/{response.json['id']}/environment-name-suggestion"
    assert client.get(suggestion_path).status_code == 403
    admin_me = login(client, monkeypatch, login="reviewer", github_id=100)
    assert client.get(suggestion_path).json["environment_name"] == "owner_SandBox_Env"
    result = client.post(
        f"/api/admin/requests/{response.json['id']}/decision",
        json={"decision": "approve", "environment_name": "Custom_SandBox_Env"},
        headers={"X-CSRF-Token": admin_me["csrf"]},
    )
    assert result.status_code == 200
    assert result.json["environment_name"] == "Custom_SandBox_Env"
    assert result.json["delivery_status"] == "awaiting_activation"
    with Session(app.extensions["db_engine"]) as db:
        resource = db.scalar(select(SandboxResource))
        assert resource.azure_sandbox_id is None
        assert resource.operation_type is None


def test_activation_is_unavailable_without_verified_azure_integration(app, monkeypatch):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner")
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id, owner_user_id=owner.id, environment_name="owner_SandBox_Env",
            provisioning_status="awaiting_activation", device_auth_status="not_started",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id
    client = app.test_client()
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{resource_id}/activation"
    assert client.post(path, json={"confirmed": True}).status_code == 403
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True})
    assert response.status_code == 503
    assert response.json["error"] == "activation_unavailable"
    assert response.headers["Cache-Control"] == "no-store"
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.azure_sandbox_id is None and resource.operation_type is None


@pytest.fixture
def pat_resource(app):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner")
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id, owner_user_id=owner.id, environment_name="owner_SandBox_Env",
            provisioning_status="awaiting_activation", device_auth_status="not_started",
        )
        db.add(resource)
        db.commit()
        return resource.id


def test_pat_activation_is_owner_only_csrf_protected_and_never_persisted(app, client, monkeypatch, pat_resource, caplog):
    app.config["PAT_ACTIVATION_AVAILABLE"] = True
    calls = []

    class Azure:
        def create_pat_credential(self, name, pat):
            calls.append((name, pat))

    app.extensions["pat_azure_client"] = Azure()
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{pat_resource}/activation"
    payload = {"confirmed": True, "pat": "github_pat_test_secret"}
    assert client.post(path, json=payload).status_code == 403
    assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True, "pat": "bad"}).status_code == 400
    assert calls == []
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json=payload)
    assert response.status_code == 202
    assert response.headers["Cache-Control"] == "no-store"
    assert len(calls) == 1 and calls[0][1] == payload["pat"]
    assert payload["pat"] not in response.get_data(as_text=True) + caplog.text
    assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json=payload).status_code == 409
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, pat_resource)
        assert resource.pat_credential_name == calls[0][0]
        assert resource.operation_stage == "pat_credential_check"
        assert payload["pat"] not in str({c.name: getattr(resource, c.name) for c in resource.__table__.columns})
        assert all(payload["pat"] not in str((entry.reason, entry.safe_metadata)) for entry in db.scalars(select(AuditEntry)))
    other = login(client, monkeypatch, login="other", github_id=3)
    assert client.post(path, headers={"X-CSRF-Token": other["csrf"]}, json=payload).status_code in (403, 404)
    assert len(calls) == 1


def test_pat_credential_uncertain_result_requires_reconciliation(app, client, monkeypatch, pat_resource):
    app.config["PAT_ACTIVATION_AVAILABLE"] = True

    class Azure:
        def create_pat_credential(self, _name, _pat):
            raise AmbiguousOperationError("outcome unknown")

    app.extensions["pat_azure_client"] = Azure()
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{pat_resource}/activation"
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True, "pat": "github_pat_test_secret"})
    assert response.status_code == 503 and response.json["error"] == "credential_outcome_unknown"
    status = client.get(path).json
    assert status["provisioning_status"] == "needs_reconciliation" and not status["can_activate"]
    assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True, "pat": "github_pat_test_secret"}).status_code == 409


def test_stale_pat_submission_is_not_automatically_retried(app, client, monkeypatch, pat_resource):
    app.config["PAT_ACTIVATION_AVAILABLE"] = True
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, pat_resource)
        resource.operation_stage = "pat_credential_in_flight"
        resource.device_auth_status = "pat_pending"
        resource.provisioning_status = "initializing"
        resource.updated_at = utcnow() - timedelta(minutes=11)
        db.commit()
    login(client, monkeypatch)
    status = client.get(f"/api/v1/resources/{pat_resource}/activation").json
    assert status["provisioning_status"] == "needs_reconciliation"
    assert status["last_error_code"] == "operation_outcome_unknown"


def test_pat_host_retry_reuses_existing_sandbox_without_resubmitting_pat(app, client, monkeypatch, pat_resource):
    app.config["PAT_ACTIVATION_AVAILABLE"] = True
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, pat_resource)
        resource.azure_sandbox_id = "sandbox-123"
        resource.pat_credential_name = "pat-one"
        resource.device_auth_status = "pat_ready"
        resource.lifecycle_status = "running"
        resource.provisioning_status = "failed"
        resource.failed_operation_type = "activate"
        db.commit()
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{pat_resource}/activation"
    assert client.get(path).json["pat_existing_sandbox"] is True
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True})
    assert response.status_code == 202
    assert response.json["operation_stage"] == "pat_host_start"


def test_pat_create_retry_reuses_ready_credential_without_submitting_pat(app, client, monkeypatch, pat_resource):
    app.config["PAT_ACTIVATION_AVAILABLE"] = True
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, pat_resource)
        resource.pat_credential_name = "pat-one"
        resource.device_auth_status = "pat_ready"
        resource.provisioning_status = "failed"
        resource.failed_operation_type = "activate"
        db.commit()
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{pat_resource}/activation"
    assert client.get(path).json["pat_credential_reusable"] is True
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True})
    assert response.status_code == 202
    assert response.json["operation_stage"] == "pat_credential_check"
    assert response.json["device_auth_status"] == "pat_ready"
    with Session(app.extensions["db_engine"]) as db:
        assert db.get(SandboxResource, pat_resource).pat_credential_name == "pat-one"


def test_pat_create_retry_cannot_bypass_reconciliation(app, client, monkeypatch, pat_resource):
    app.config["PAT_ACTIVATION_AVAILABLE"] = True
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, pat_resource)
        resource.pat_credential_name = "pat-one"
        resource.device_auth_status = "pat_ready"
        resource.provisioning_status = "needs_reconciliation"
        resource.failed_operation_type = "activate"
        db.commit()
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{pat_resource}/activation"
    assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True}).status_code == 409


def test_only_owner_can_start_and_read_unexpired_device_code(app, monkeypatch, caplog):
    app.config["ACTIVATION_AVAILABLE"] = True
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner")
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id, owner_user_id=owner.id, environment_name="owner_SandBox_Env",
            provisioning_status="awaiting_activation", device_auth_status="not_started",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id
    path = f"/api/v1/resources/{resource_id}/activation"
    owner_client, other_client, admin_client = (app.test_client() for _ in range(3))
    owner = login(owner_client, monkeypatch, "owner", 2)
    other = login(other_client, monkeypatch, "other", 3)
    admin = login(admin_client, monkeypatch, "reviewer", 4)
    assert owner_client.post(path, headers={"X-CSRF-Token": owner["csrf"]}, json={}).status_code == 400
    for client, me in ((other_client, other), (admin_client, admin)):
        assert client.get(path).status_code == 404
        assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True}).status_code == 404
    first = owner_client.post(path, headers={"X-CSRF-Token": owner["csrf"]}, json={"confirmed": True})
    second = owner_client.post(path, headers={"X-CSRF-Token": owner["csrf"]}, json={"confirmed": True})
    assert first.status_code == second.status_code == 202
    assert first.json["operation_id"] == second.json["operation_id"]
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.operation_id is not None
        resource.device_auth_status = "awaiting_user"
        resource.device_user_code_ciphertext = app.extensions["device_code_cipher"].encrypt(
            "TEST-1234", resource.id, resource.operation_id,
        )
        resource.device_code_expires_at = utcnow() + timedelta(minutes=5)
        db.commit()
    response = owner_client.get(path)
    assert response.json["user_code"] == "TEST-1234"
    assert response.json["verification_uri"] == "https://github.com/login/device"
    assert response.json["identity_status"] == "not_verified"
    assert response.headers["Cache-Control"] == "no-store"
    assert "TEST-1234" not in other_client.get(path).get_data(as_text=True)
    assert "TEST-1234" not in admin_client.get(path).get_data(as_text=True)
    assert "TEST-1234" not in owner_client.get("/api/v1/resources").get_data(as_text=True)
    assert "TEST-1234" not in admin_client.get("/api/v1/admin/resources").get_data(as_text=True)
    assert "TEST-1234" not in admin_client.get("/api/v1/admin/audit-events").get_data(as_text=True)
    assert "TEST-1234" not in caplog.text
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.operation_id is not None
        resource.device_user_code_ciphertext = app.extensions["device_code_cipher"].encrypt(
            "TEST-1234", "different-resource", resource.operation_id,
        )
        db.commit()
    assert owner_client.get(path).status_code == 503
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        resource.device_code_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    response = owner_client.get(path)
    assert response.json["device_auth_status"] == "expired"
    assert "user_code" not in response.json
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None and resource.device_user_code_ciphertext is None


def test_mocked_request_to_device_authorization_and_host_start(app, monkeypatch):
    app.config["ACTIVATION_AVAILABLE"] = True
    owner_client, admin_client = app.test_client(), app.test_client()
    owner = login(owner_client, monkeypatch, "owner", 2)
    created = owner_client.post(
        "/api/v1/requests", headers={"X-CSRF-Token": owner["csrf"]}, json={"purpose": "build"},
    ).json
    admin = login(admin_client, monkeypatch, "reviewer", 4)
    approved = admin_client.post(
        f"/api/v1/admin/requests/{created['id']}/decision",
        headers={"X-CSRF-Token": admin["csrf"]}, json={"decision": "approve"},
    ).json
    assert approved["delivery_status"] == "awaiting_activation"
    resource_id = approved["resource_id"]
    path = f"/api/v1/resources/{resource_id}/activation"
    assert owner_client.post(path, headers={"X-CSRF-Token": owner["csrf"]}, json={"confirmed": True}).status_code == 202

    class MockSandbox:
        def __init__(self):
            self.created = 0

        def create(self, **_kwargs):
            self.created += 1
            return {"id": "test-sandbox", "state": "Running"}

        def get(self, sandbox_id):
            return {"id": sandbox_id, "state": "Running"}

    class MockDevice:
        def __init__(self):
            self.statuses = iter([
                DeviceFlowStatus("awaiting_user", user_code="TEST-1234", expires_at=utcnow() + timedelta(minutes=5)),
                DeviceFlowStatus("authorized"),
            ])

        def start(self, _client, _sandbox_id, _operation_id):
            pass

        def status(self, _client, _sandbox_id, _operation_id):
            return next(self.statuses)

        def cancel(self, _client, _sandbox_id, _operation_id):
            pytest.fail("The simulated flow was not cancelled.")

    sandbox, initialized = MockSandbox(), []
    worker = SandboxWorker(
        app.extensions["db_engine"], sandbox, disk_name="test", worker_id="test",
        device_code_cipher=app.extensions["device_code_cipher"],
        device_flow=MockDevice(), initializer=lambda _client, resource, _owner: initialized.append(resource.id),
    )
    assert worker.run_once() and worker.run_once() and worker.run_once()
    status = owner_client.get(path).json
    assert status["user_code"] == "TEST-1234"
    assert status["identity_status"] == "not_verified"
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        resource.next_attempt_at = utcnow()
        db.commit()
    assert worker.run_once() and worker.run_once()
    status = owner_client.get(path).json
    details = owner_client.get(f"/api/v1/resources/{resource_id}").json
    assert "user_code" not in status
    assert details["provisioning_status"] == "completed"
    assert details["readiness_status"] == "manual_verification_required"
    assert details["identity_status"] == "not_verified"
    assert initialized == [resource_id] and sandbox.created == 1


def test_users_see_only_own_requests_and_cannot_review(app, monkeypatch):
    with Session(app.extensions["db_engine"]) as db:
        db.add_all([User(github_id=2, login="owner", copilot_authorized=True), User(github_id=3, login="other")])
        db.commit()
        owner = db.query(User).filter_by(login="owner").one()
        db.add(SandboxRequest(user_id=owner.id, purpose="private"))
        db.commit()
    client = app.test_client()
    me = login(client, monkeypatch, "other", 3)
    assert client.get("/api/requests").get_json() == []
    assert client.get("/api/admin/requests").status_code == 403
    assert client.post(
        "/api/admin/requests/1/decision",
        headers={"X-CSRF-Token": me["csrf"]},
        json={"decision": "approve"},
    ).status_code == 403


def test_admin_review_is_audited_and_provisioning_awaits_activation(app, monkeypatch):
    with Session(app.extensions["db_engine"]) as db:
        owner = User(github_id=2, login="Junqianz_Microsoft", copilot_authorized=True)
        db.add(owner)
        db.flush()
        db.add(SandboxRequest(user_id=owner.id, purpose="build"))
        db.commit()
    client = app.test_client()
    me = login(client, monkeypatch, "Reviewer", 4)
    response = client.post(
        "/api/admin/requests/1/decision",
        headers={"X-CSRF-Token": me["csrf"]},
        json={"decision": "approve"},
    )
    assert response.status_code == 200
    assert response.json["environment_name"] == "Junqianz_SandBox_Env"
    assert response.json["delivery_status"] == "awaiting_activation"
    assert client.get("/api/admin/audit").json[0]["actor"] == "Reviewer"


def test_logout_needs_csrf_and_clears_session(client, monkeypatch):
    me = login(client, monkeypatch)
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf"]}).status_code == 200
    assert client.get("/api/session").status_code == 401


def test_admin_binding_uses_stable_id_after_login_changes(app, monkeypatch):
    first_client = app.test_client()
    assert login(first_client, monkeypatch, "Reviewer", 4)["is_admin"]
    assert login(first_client, monkeypatch, "RenamedReviewer", 4)["is_admin"]

    second_client = app.test_client()
    assert not login(second_client, monkeypatch, "reviewer", 5)["is_admin"]
    assert second_client.get("/api/admin/requests").status_code == 403


def test_admin_logins_accept_chinese_comma(tmp_path, monkeypatch):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "a" * 40,
        "JWT_SECRET": "b" * 40,
        "DATABASE_URL": f"sqlite:///{tmp_path / 'admin.db'}",
        "GITHUB_CLIENT_ID": "client",
        "GITHUB_CLIENT_SECRET": "secret",
        "PUBLIC_BASE_URL": "http://localhost:8080",
        "COOKIE_SECURE": False,
        "ADMIN_GITHUB_LOGINS": "FirstAdmin， SecondAdmin",
        "REQUIRE_MIGRATED_DB": False,
    })
    Base.metadata.create_all(app.extensions["db_engine"])
    try:
        for index, name in enumerate(("firstadmin", "SECONDADMIN"), 1):
            client = app.test_client()
            assert login(client, monkeypatch, name, index)["is_admin"]
            assert client.get("/api/admin/requests").status_code == 200
    finally:
        app.extensions["db_engine"].dispose()


def test_logged_out_session_cookie_cannot_be_replayed(app, monkeypatch):
    first_client = app.test_client()
    me = login(first_client, monkeypatch)
    cookie = first_client.get_cookie("sandbox_session").value
    assert first_client.post("/api/auth/logout", headers={"X-CSRF-Token": me["csrf"]}).status_code == 200

    second_client = app.test_client()
    second_client.set_cookie("sandbox_session", cookie)
    assert second_client.get("/api/session").status_code == 401


def test_resource_access_and_manual_readiness_require_authorized_actor(app, monkeypatch):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner", copilot_authorized=True)
        other = User(github_id=3, login="other")
        db.add_all([owner, other])
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id,
            owner_user_id=owner.id,
            environment_name="owner-env-sandbox",
            azure_sandbox_id="test-sandbox",
            provisioning_status="completed",
            lifecycle_status="running",
            readiness_status="manual_verification_required",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    outsider = app.test_client()
    outsider_me = login(outsider, monkeypatch, "other", 3)
    assert outsider.get(f"/api/v1/resources/{resource_id}").status_code == 404
    assert outsider.post(
        f"/api/v1/resources/{resource_id}/stop", headers={"X-CSRF-Token": outsider_me["csrf"]}
    ).status_code == 404

    admin = app.test_client()
    admin_me = login(admin, monkeypatch, "reviewer", 4)
    assert admin.get(f"/api/v1/resources/{resource_id}").status_code == 200
    assert admin.post(
        f"/api/v1/resources/{resource_id}/stop", headers={"X-CSRF-Token": admin_me["csrf"]}
    ).status_code == 403

    owner_client = app.test_client()
    owner_me = login(owner_client, monkeypatch, "owner", 2)
    assert owner_client.post(
        f"/api/v1/resources/{resource_id}/readiness-confirmation",
        headers={"X-CSRF-Token": owner_me["csrf"]},
        json={"confirmed": True, "reason": "Connected from my Copilot client"},
    ).status_code == 200
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.readiness_status == "ready"
        assert db.query(AuditEntry).filter_by(action="manual_readiness_confirmed").count() == 1


def test_create_reconciliation_requires_admin_confirmation_and_preserves_original_operation(app, monkeypatch):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner")
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id,
            owner_user_id=owner.id,
            environment_name="owner-env-sandbox",
            provisioning_status="needs_reconciliation",
            operation_id="original-create",
            failed_operation_type="create",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    path = f"/api/v1/admin/resources/{resource_id}/reconcile-create"
    outsider = app.test_client()
    outsider_me = login(outsider, monkeypatch)
    assert outsider.post(path, headers={"X-CSRF-Token": outsider_me["csrf"]}, json={
        "confirmed": True, "azure_sandbox_id": "candidate",
    }).status_code == 403

    admin = app.test_client()
    admin_me = login(admin, monkeypatch, "reviewer", 4)
    headers = {"X-CSRF-Token": admin_me["csrf"]}
    assert admin.post(path, json={"confirmed": True, "azure_sandbox_id": "candidate"}).status_code == 403
    assert admin.post(path, headers=headers, json={"azure_sandbox_id": "candidate"}).status_code == 400
    assert admin.post(path, headers=headers, json={
        "confirmed": True, "azure_sandbox_id": "../other",
    }).status_code == 400
    response = admin.post(path, headers=headers, json={"confirmed": True, "azure_sandbox_id": "candidate"})
    assert response.status_code == 202
    assert response.json["operation_type"] == "reconcile_create"
    assert response.json["provisioning_status"] == "needs_reconciliation"
    assert admin.post(path, headers=headers, json={
        "confirmed": True, "azure_sandbox_id": "candidate",
    }).status_code == 409
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.reconciliation_source_operation_id == "original-create"
        assert resource.azure_sandbox_id is None
        assert db.query(AuditEntry).filter_by(action="create_reconciliation_requested").count() == 1


def test_status_refresh_requires_resource_access_and_csrf(app, monkeypatch):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner")
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id, owner_user_id=owner.id, environment_name="owner-env-sandbox",
            azure_sandbox_id="test-sandbox", provisioning_status="completed",
            lifecycle_status="running", readiness_status="ready",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    path = f"/api/v1/resources/{resource_id}/refresh"
    outsider = app.test_client()
    outsider_me = login(outsider, monkeypatch, "other", 3)
    assert outsider.post(path, headers={"X-CSRF-Token": outsider_me["csrf"]}).status_code == 404

    owner_client = app.test_client()
    owner_me = login(owner_client, monkeypatch)
    assert owner_client.get(f"/api/v1/resources/{resource_id}").json["can_refresh_status"]
    assert owner_client.post(path).status_code == 403
    response = owner_client.post(path, headers={"X-CSRF-Token": owner_me["csrf"]})
    assert response.status_code == 202
    assert response.json["operation_type"] == "refresh"
    assert not response.json["can_refresh_status"]


def test_expired_authorization_is_never_returned_as_ready(app, monkeypatch):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(
            github_id=2,
            login="owner",
            copilot_authorized=True,
            copilot_token_expires_at=utcnow() - timedelta(seconds=5),
        )
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id,
            owner_user_id=owner.id,
            environment_name="owner-env-sandbox",
            azure_sandbox_id="test-sandbox",
            provisioning_status="completed",
            lifecycle_status="running",
            readiness_status="ready",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    client = app.test_client()
    me = login(client, monkeypatch)
    assert not me["copilot_authorized"]
    response = client.get(f"/api/v1/resources/{resource_id}").get_json()
    assert response["readiness_status"] == "not_ready"
    assert response["provisioning_status"] == "awaiting_reauthorization"
    assert response["last_error_code"] == "copilot_authorization_required"
    assert client.get("/api/v1/resources").get_json()[0]["readiness_status"] == "not_ready"


def test_unverified_token_is_not_saved_or_reported_as_authorized(app, monkeypatch):
    client = app.test_client()
    me = login(client, monkeypatch)
    response = client.post(
        "/api/v1/me/copilot-authorization/token",
        headers={"X-CSRF-Token": me["csrf"]},
        json={"token": "github_pat_test_not_a_real_token"},
    )
    assert response.status_code == 503
    assert "github_pat_test_not_a_real_token" not in response.get_data(as_text=True)
    with Session(app.extensions["db_engine"]) as db:
        user = db.query(User).filter_by(github_id=2).one()
        assert not user.copilot_authorized
        assert user.copilot_token_ciphertext is None


@pytest.mark.parametrize("operation", ["create", "initialize"])
def test_revoking_during_in_flight_operation_preserves_reconciliation_id(app, monkeypatch, operation):
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=2, login="owner", copilot_authorized=True)
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id,
            owner_user_id=owner.id,
            environment_name="owner-env-sandbox",
            operation_type=operation,
            operation_stage=f"{operation}_in_flight",
            operation_id="operation-to-reconcile",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    client = app.test_client()
    me = login(client, monkeypatch)
    response = client.delete(
        "/api/v1/me/copilot-authorization",
        headers={"X-CSRF-Token": me["csrf"]},
    )
    assert response.status_code == 200
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.provisioning_status == "needs_reconciliation"
        assert resource.operation_id == "operation-to-reconcile"
        assert resource.failed_operation_type == operation
        assert resource.operation_type is None
