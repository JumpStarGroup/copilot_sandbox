import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app import create_app
from backend.azure_sandboxes import AmbiguousOperationError, AzureSandboxHttpError
from backend.device_flow import DeviceFlowStatus
from backend.models import (
    AuditEntry, Base, SandboxConditionalKeepalive, SandboxKeepaliveAttempt, SandboxKeepaliveRules,
    SandboxRequest, SandboxResource, User, utcnow,
)
from backend.worker import SandboxWorker


# Independent expected business order for complete, cross-page result comparisons.
QUERY_ORDERS = {
    "status": ["pending", "approved", "rejected", "withdrawn"],
    "sandbox_type": ["copilot", "vscode"],
    "provisioning_status": ["awaiting_activation", "awaiting_delivery", "queued", "creating", "initializing",
                            "awaiting_reauthorization", "needs_reconciliation", "failed", "completed"],
    "lifecycle_status": ["starting", "running", "stopping", "stopped", "resuming", "disabled", "deleting", "deleted"],
    "readiness_status": ["not_checked", "not_ready", "manual_verification_required", "ready"],
}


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


def test_aca_gate_rejects_new_api_work_without_releasing_an_unadmitted_request(app, monkeypatch):
    from backend import aca_release_gate

    events = []
    monkeypatch.setenv("ACA_RELEASE_GATE_REQUIRED", "true")
    monkeypatch.setattr(aca_release_gate, "verify_gate", lambda _: None)
    monkeypatch.setattr(aca_release_gate, "admit", lambda engine, component: events.append(component))
    monkeypatch.setattr(aca_release_gate, "finish", lambda *_: pytest.fail("No activity was admitted"))
    gated = create_app(dict(app.config))
    try:
        response = gated.test_client().get("/api/auth/callback?code=not-used")
        assert response.status_code == 503
        assert response.json == {"error": "maintenance_in_progress"}
        assert events == ["api"]
    finally:
        gated.extensions["db_engine"].dispose()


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


def test_admin_can_save_ordered_domain_rules_with_version_and_atomic_audit(app, client, monkeypatch):
    path = "/api/v1/admin/keepalive/rules"
    engine = app.extensions["db_engine"]
    initial = [{"host": "api.enterprise.githubcopilot.com", "enabled": True}]
    with Session(engine) as session, session.begin():
        session.add(SandboxKeepaliveRules(id=1, version=1, rules=initial, updated_at=utcnow()))
    enabled = [{"host": " Custom.Example ", "enabled": True},
               {"host": "telemetry.enterprise.githubcopilot.com", "enabled": True}, initial[0]]
    body = {"expected_version": 1, "rules": enabled}
    assert client.get(path).status_code == 401
    assert client.put(path, json=body).status_code == 401
    owner = login(client, monkeypatch)
    assert client.get(path).status_code == 403
    assert client.put(path, json=body, headers={"X-CSRF-Token": owner["csrf"]}).status_code == 403
    admin = login(client, monkeypatch, login="reviewer", github_id=100)
    headers = {"X-CSRF-Token": admin["csrf"]}
    assert client.put(path, json=body).status_code == 403
    for invalid in (
        [{"host": bad, "enabled": True}] for bad in
        ("https://example.com", "example.com/a", "*.example.com", "example.com:443",
         "example.com.", "127.0.0.1", "\u212a.example", "a" * 64 + ".example")
    ):
        assert client.put(path, json={**body, "rules": invalid}, headers=headers).status_code == 400
    assert client.put(path, json={**body, "rules": [
        initial[0], {"host": "API.ENTERPRISE.GITHUBCOPILOT.COM ", "enabled": False},
    ]}, headers=headers).status_code == 400
    assert client.put(path, json={**body, "rules": [
        {"host": f"host{n}.example", "enabled": True} for n in range(51)
    ]}, headers=headers).status_code == 400
    assert client.get(path).json["rules"] == initial

    def fail_audit(_conn, _cursor, statement, parameters, _context, _executemany):
        if statement.startswith("INSERT INTO audit_events"):
            raise OperationalError(statement, parameters, RuntimeError("synthetic unavailable"), hide_parameters=True)

    event.listen(engine, "before_cursor_execute", fail_audit)
    try:
        assert client.put(path, json=body, headers=headers).status_code == 503
    finally:
        event.remove(engine, "before_cursor_execute", fail_audit)
    assert client.get(path).json["version"] == 1
    saved = client.put(path, json=body, headers=headers)
    assert saved.status_code == 200 and saved.json["version"] == 2
    canonical = [{"host": "custom.example", "enabled": True}, *enabled[1:]]
    assert saved.json["rules"] == canonical
    assert saved.headers["Cache-Control"] == "no-store"
    assert "Cookie" in saved.headers["Vary"]
    assert client.put(path, json={**body, "rules": []}, headers=headers).status_code == 409
    assert client.get(path).json == saved.json
    with Session(engine) as session:
        entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "keepalive_rules_updated")).one()
        assert entry.actor.login == "reviewer"
        assert json.loads(entry.reason) == {
            "old_version": 1, "new_version": 2, "old_rules": initial, "new_rules": canonical,
        }


def test_admin_keepalive_config_and_history_are_private_and_isolated(app, client, monkeypatch):
    with Session(app.extensions["db_engine"]) as session:
        owner = User(github_id=2222, login="ordinary")
        session.add(owner)
        session.flush()
        resources = []
        now = utcnow()
        for suffix in ("one", "two"):
            req = SandboxRequest(user_id=owner.id, status="approved", purpose="build",
                                 environment_name=f"env-{suffix}")
            session.add(req)
            session.flush()
            resource = SandboxResource(request_id=req.id, owner_user_id=owner.id,
                                       environment_name=f"env-{suffix}", azure_sandbox_id=f"azure-{suffix}",
                                       provisioning_status="completed")
            session.add(resource)
            session.flush()
            resources.append(resource.id)
            session.add(SandboxConditionalKeepalive(
                resource_id=resource.id, status="active", interval_seconds=180,
                enabled_at=now, configured_at=now, next_check_at=now + timedelta(seconds=180),
            ))
        for n, (resource, age, status) in enumerate((
            (resources[0], timedelta(days=90), "succeeded"),
            (resources[0], timedelta(hours=1), "unknown"),
            (resources[0], timedelta(days=90, seconds=2), "failed"),
            (resources[1], timedelta(hours=1), "failed"),
        )):
            moment = now - age
            session.add(SandboxKeepaliveAttempt(
                id=f"test-attempt-{n}", cycle_id=f"test-cycle-{n}", resource_id=resource,
                sandbox_id_snapshot="azure-one" if resource == resources[0] else "azure-two",
                created_at=moment, recorded_at=moment, window_start_at=moment,
                window_end_at=moment, interval_seconds=180, status=status,
                matched_host="telemetry.enterprise.githubcopilot.com" if n == 0 else "custom.example",
                decision_type="denied" if n == 0 else "allowed", rule_version=None if n == 0 else 2,
            ))
        session.commit()
    plans_url = "/api/v1/admin/keepalive/sandboxes"
    history_url = "/api/v1/admin/keepalive/attempts"
    patch_url = f"{plans_url}/{resources[0]}"
    assert client.get(plans_url).status_code == 401
    assert client.get(history_url).status_code == 401
    login(client, monkeypatch, login="ordinary", github_id=2222)
    assert client.get(plans_url).status_code == 403
    assert client.get(history_url).status_code == 403
    assert client.patch(patch_url, json={"interval_seconds": 150, "expected_generation": 0}).status_code == 403
    admin = login(client, monkeypatch, login="reviewer", github_id=100)
    monkeypatch.setattr("backend.app.utcnow", lambda: now)
    assert client.get(plans_url).headers["X-Total-Count"] == "2"
    assert client.get(history_url, query_string={"resource_id": resources[0],
                                                   "from": (now - timedelta(days=89)).isoformat()}).json[0]["status"] == "unknown"
    for bad in (149, 601, 150.1, True, "150"):
        result = client.patch(patch_url, json={"interval_seconds": bad, "expected_generation": 0},
                              headers={"X-CSRF-Token": admin["csrf"]})
        assert result.status_code == 400
    assert client.patch(patch_url, json={"interval_seconds": 150, "expected_generation": 0}).status_code == 403
    updated = client.patch(patch_url, json={"interval_seconds": 150, "expected_generation": 0},
                           headers={"X-CSRF-Token": admin["csrf"]})
    assert updated.status_code == 200 and updated.json["generation"] == 1
    assert client.patch(patch_url, json={"interval_seconds": 600, "expected_generation": 0},
                        headers={"X-CSRF-Token": admin["csrf"]}).status_code == 409
    result = client.get(plans_url)
    assert {row["id"]: row["interval_seconds"] for row in result.json} == {
        resources[0]: 150, resources[1]: 180,
    }
    assert result.headers["Cache-Control"] == "no-store"
    assert "Cookie" in result.headers["Vary"]
    history = client.get(history_url, query_string={"resource_id": resources[0]})
    assert all(row["resource_id"] == resources[0] for row in history.json)
    assert all(row["id"] != "test-attempt-2" for row in history.json)
    assert {row["id"] for row in history.json} == {"test-attempt-0", "test-attempt-1"}
    assert {row["id"]: (row["matched_host"], row["decision_type"], row["rule_version"]) for row in history.json} == {
        "test-attempt-0": ("telemetry.enterprise.githubcopilot.com", "denied", None),
        "test-attempt-1": ("custom.example", "allowed", 2),
    }
    assert history.headers["X-Total-Count"] == str(len(history.json))
    for query in ({"from": "yesterday"}, {"to": "2026-01-01"}, {"limit": "-1"}):
        assert client.get(history_url, query_string=query).status_code == 400
    with Session(app.extensions["db_engine"]) as session:
        original = session.get(SandboxResource, resources[0])
        session.get(SandboxConditionalKeepalive, original.id).last_outcome = "identity_unverified"
        request = SandboxRequest(user_id=original.owner_user_id, status="approved", purpose="build",
                                 environment_name="env-awaiting")
        session.add(request)
        session.flush()
        pending = SandboxResource(request_id=request.id, owner_user_id=original.owner_user_id,
                                  environment_name="env-awaiting", azure_sandbox_id="azure-awaiting",
                                  provisioning_status="completed")
        session.add(pending)
        session.flush()
        pending_id = pending.id
        session.commit()
    rows = {row["id"]: row for row in client.get(plans_url).json}
    assert rows[pending_id]["status"] == "pending_enrollment"
    assert rows[pending_id]["interval_seconds"] is None
    assert rows[resources[0]]["status"] == "identity_unverified"
    assert client.patch(patch_url, json={"interval_seconds": 600, "expected_generation": 1},
                        headers={"X-CSRF-Token": admin["csrf"]}).status_code == 409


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


@pytest.fixture
def renewable_pat_resource(app, pat_resource):
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, pat_resource)
        resource.azure_sandbox_id = "sandbox-original"
        resource.pat_credential_name = "credential-original"
        resource.pat_activated_at = utcnow() - timedelta(days=30)
        resource.device_auth_status = "pat_ready"
        resource.lifecycle_status = "running"
        resource.provisioning_status = "completed"
        resource.readiness_status = "ready"
        db.commit()
    app.config.update(PAT_ACTIVATION_AVAILABLE=True, PAT_RENEWAL_AVAILABLE=True)
    return pat_resource


class RenewalAzure:
    def __init__(self, resource_id, *, error=None):
        self.resource_id = resource_id
        self.error = error
        self.calls = []
        self.refs = ["credential-original"]

    def get(self, sandbox_id):
        self.calls.append(("get", sandbox_id))
        return {"id": sandbox_id, "credentialRefs": self.refs, "labels": {"platform-resource": self.resource_id}}

    def get_credential_state(self, name):
        self.calls.append(("credential_get", name))
        return "Ready"

    def create_pat_credential(self, name, pat):
        self.calls.append(("credential_put", name))
        assert pat == "github_pat_new_private_value"
        if self.error:
            raise self.error


@pytest.mark.parametrize(("lifecycle", "auth"), [("running", "pat_ready"), ("stopped", "expired")])
def test_pat_update_replaces_only_original_credential_and_never_persists_secret(
    app, client, monkeypatch, renewable_pat_resource, caplog, lifecycle, auth,
):
    resource_id = renewable_pat_resource
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        resource.lifecycle_status, resource.device_auth_status = lifecycle, auth
        db.commit()
    azure = RenewalAzure(resource_id)
    app.extensions["pat_azure_client"] = azure
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{resource_id}/pat"
    payload = {"confirmed": True, "pat": "github_pat_new_private_value"}
    assert client.post(path, json=payload).status_code == 403
    assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json={"confirmed": True, "pat": "ghp_bad"}).status_code == 400
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json=payload)
    assert response.status_code == 202
    assert response.json["operation_type"] == "update_pat"
    assert response.json["pat_verification_status"] == "not_run"
    assert azure.calls == [
        ("get", "sandbox-original"), ("credential_get", "credential-original"),
        ("credential_put", "credential-original"),
    ]
    assert client.post(path, headers={"X-CSRF-Token": me["csrf"]}, json=payload).status_code == 409
    assert client.post(f"/api/v1/resources/{resource_id}/stop", headers={"X-CSRF-Token": me["csrf"]}).status_code == 409
    status = client.get(path)
    assert status.headers["Cache-Control"] == "no-store"
    assert status.json["azure_sandbox_id"] == "sandbox-original"
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource.pat_credential_name == "credential-original" and resource.lifecycle_status == lifecycle
        stored = str({c.name: getattr(resource, c.name) for c in resource.__table__.columns})
        stored += str([(e.reason, e.safe_metadata) for e in db.scalars(select(AuditEntry))])
    assert payload["pat"] not in stored + response.get_data(as_text=True) + status.get_data(as_text=True) + caplog.text
    assert len(azure.calls) == 3  # Status reads and conflicting operations never call Azure.
    for login_name, github_id in (("other", 3), ("reviewer", 4)):
        other = login(client, monkeypatch, login=login_name, github_id=github_id)
        assert client.get(path).status_code == 404
        assert client.post(path, headers={"X-CSRF-Token": other["csrf"]}, json=payload).status_code == 404
    assert len(azure.calls) == 3


@pytest.mark.parametrize("reason", ["disabled", "uninitialized", "deleted", "shared", "binding", "missing"])
def test_pat_update_rejects_unsafe_targets_before_writing(
    app, client, monkeypatch, renewable_pat_resource, reason,
):
    resource_id = renewable_pat_resource
    azure = RenewalAzure(resource_id)
    app.extensions["pat_azure_client"] = azure
    if reason == "disabled":
        app.config["PAT_RENEWAL_AVAILABLE"] = False
    elif reason == "binding":
        azure.refs = ["someone-elses-credential"]
    elif reason == "missing":
        def missing(_name):
            raise AzureSandboxHttpError(404)
        azure.get_credential_state = missing
    else:
        with Session(app.extensions["db_engine"]) as db:
            resource = db.get(SandboxResource, resource_id)
            if reason == "uninitialized":
                resource.pat_activated_at = None
            elif reason == "deleted":
                resource.lifecycle_status = "deleted"
            else:
                application = SandboxRequest(user_id=resource.owner_user_id, purpose="other", status="approved")
                db.add(application)
                db.flush()
                db.add(SandboxResource(
                    request_id=application.id, owner_user_id=resource.owner_user_id, environment_name="other",
                    pat_credential_name="credential-original",
                ))
            db.commit()
    me = login(client, monkeypatch)
    response = client.post(f"/api/v1/resources/{resource_id}/pat", headers={"X-CSRF-Token": me["csrf"]},
                           json={"confirmed": True, "pat": "github_pat_new_private_value"})
    assert response.status_code == (503 if reason == "disabled" else 502 if reason == "missing" else 409)
    assert not any(call[0] == "credential_put" for call in azure.calls)


@pytest.mark.parametrize("error, expected, state", [
    (AmbiguousOperationError("private-response"), 503, "unknown"),
    (AzureSandboxHttpError(403), 502, "failed"),
])
def test_pat_update_retains_known_and_uncertain_outcomes(
    app, client, monkeypatch, renewable_pat_resource, error, expected, state,
):
    resource_id = renewable_pat_resource
    azure = RenewalAzure(resource_id, error=error)
    app.extensions["pat_azure_client"] = azure
    me = login(client, monkeypatch)
    path = f"/api/v1/resources/{resource_id}/pat"
    response = client.post(path, headers={"X-CSRF-Token": me["csrf"]},
                           json={"confirmed": True, "pat": "github_pat_new_private_value"})
    assert response.status_code == expected
    status = client.get(path).json
    assert status["pat_update_status"] == state and status["pat_verification_status"] == "not_run"
    assert status["lifecycle_status"] == "running"
    assert status["can_update_pat"] is (state == "failed")
    assert "private-response" not in str(status) + response.get_data(as_text=True)
    assert len([c for c in azure.calls if c[0] == "credential_put"]) == 1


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
            azure_sandbox_id="Azure-Sandbox-Example-2",
            provisioning_status="completed",
            lifecycle_status="running",
            readiness_status="manual_verification_required",
            diagnostic_details="administrator-only diagnostic",
            pat_credential_name="private-credential-reference",
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    detail_path = f"/api/v1/resources/{resource_id}"
    list_path = "/api/v1/resources"

    def assert_private_response(response, status):
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "no-store"
        assert "Cookie" in response.vary
        return response.json

    anonymous = app.test_client()
    assert_private_response(anonymous.get(detail_path), 401)
    outsider = app.test_client()
    outsider_me = login(outsider, monkeypatch, "other", 3)
    assert assert_private_response(outsider.get(list_path), 200) == []
    assert assert_private_response(outsider.get(detail_path), 404) == {"error": "not_found"}
    assert assert_private_response(outsider.post(
        f"{detail_path}/stop", headers={"X-CSRF-Token": outsider_me["csrf"]}
    ), 404) == {"error": "not_found"}

    admin = app.test_client()
    admin_me = login(admin, monkeypatch, "reviewer", 4)
    admin_detail = assert_private_response(admin.get(detail_path), 200)
    assert assert_private_response(admin.get(list_path), 200) == []
    admin_list = admin.get("/api/v1/admin/resources?created_only=true")
    admin_item, = assert_private_response(admin_list, 200)
    assert admin_list.headers["X-Total-Count"] == "1"
    assert_private_response(admin.post(
        f"{detail_path}/stop", headers={"X-CSRF-Token": admin_me["csrf"]}
    ), 403)

    owner_client = app.test_client()
    owner_me = login(owner_client, monkeypatch, "owner", 2)
    owner_item, = assert_private_response(owner_client.get(list_path), 200)
    owner_detail = assert_private_response(owner_client.get(detail_path), 200)
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource.operation_type is None
        assert resource.readiness_status == "manual_verification_required"
        assert db.query(AuditEntry).filter_by(target_id=resource_id).count() == 0

    confirmed = assert_private_response(owner_client.post(
        f"{detail_path}/readiness-confirmation",
        headers={"X-CSRF-Token": owner_me["csrf"]},
        json={"confirmed": True, "reason": "Connected from my Copilot client"},
    ), 200)
    for data in (admin_detail, admin_item, owner_item, owner_detail, confirmed):
        assert data["id"] == resource_id
        assert data["azure_sandbox_id"] == "Azure-Sandbox-Example-2"
        assert data["sandbox_creation_status"] == "created"
        assert "pat_credential_name" not in data
    for data in (admin_detail, admin_item):
        assert data["diagnostic_details"] == "administrator-only diagnostic"
    for data in (owner_item, owner_detail, confirmed):
        assert not {"owner_user_id", "diagnostic_details", "failed_operation_type", "raw_lifecycle_status"} & data.keys()
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert resource is not None
        assert resource.readiness_status == "ready"
        assert db.query(AuditEntry).filter_by(action="manual_readiness_confirmed").count() == 1


@pytest.mark.parametrize(
    ("saved_id", "changes", "expected_id", "expected_status"),
    [
        (None, {}, None, "not_created"),
        (None, {"operation_type": "activate", "operation_stage": "create_in_flight"}, None, "creating"),
        (None, {"provisioning_status": "needs_reconciliation", "failed_operation_type": "create"}, None, "unknown"),
        ("  \t", {}, None, "not_created"),
        (" Azure-Sandbox-History-2 ", {"lifecycle_status": "deleted"}, " Azure-Sandbox-History-2 ", "deleted"),
    ],
)
def test_resource_serializes_saved_association_without_rewriting_history(
    app, client, monkeypatch, caplog, saved_id, changes, expected_id, expected_status,
):
    login(client, monkeypatch)
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = db.scalar(select(User).where(User.github_id == 2))
        application = SandboxRequest(user_id=owner.id, purpose="build", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(
            request_id=application.id, owner_user_id=owner.id, environment_name="Owner_SandBox_Env-2",
            azure_sandbox_id=saved_id, **changes,
        )
        db.add(resource)
        db.commit()
        resource_id = resource.id

    reply = client.get(f"/api/v1/resources/{resource_id}")
    assert reply.status_code == 200
    assert reply.json["environment_name"] == "Owner_SandBox_Env-2"
    assert reply.json["azure_sandbox_id"] == expected_id
    assert reply.json["sandbox_creation_status"] == expected_status
    warnings = [record.getMessage() for record in caplog.records if "blank_azure_sandbox_id" in record.getMessage()]
    assert warnings == ([f"resource={resource_id} reason=blank_azure_sandbox_id"] if saved_id == "  \t" else [])
    with Session(app.extensions["db_engine"]) as db:
        assert db.get(SandboxResource, resource_id).azure_sandbox_id == saved_id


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
    assert response.headers["Cache-Control"] == "no-store"
    assert "Cookie" in response.vary
    assert response.json["operation_type"] == "reconcile_create"
    assert response.json["provisioning_status"] == "needs_reconciliation"
    assert response.json["azure_sandbox_id"] is None
    assert response.json["sandbox_creation_status"] == "unknown"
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


@pytest.fixture
def admin_query_data(app, client, monkeypatch):
    login(client, monkeypatch, login="reviewer", github_id=100)
    requests_expected, resources_expected = [], []
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owners = [User(github_id=500 + index, login=name) for index, name in enumerate(
            ["Middle", "target", "TARGET", "aaa-extreme", "zzz-extreme", "name_%", "nameXQ"]
        )]
        db.add_all(owners)
        db.flush()
        # 45 verified created resources, in 45 real approved applications, across three pages.
        # Oldest extreme / target records deliberately live on default pages 2 and 3.
        for index in range(45):
            owner = owners[1 if index in (1, 24) else 3 if index == 0 else 4 if index == 2 else 2 if index == 3 else 0]
            created = datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(minutes=index // 2)
            kind = "unrecognized" if index in (4, 25) else "copilot"
            application = SandboxRequest(user_id=owner.id, purpose=f"query-{index}", status="approved",
                                         sandbox_type=kind, created_at=created)
            db.add(application)
            db.flush()
            delivery = "failed" if index in (1, 24) else QUERY_ORDERS["provisioning_status"][index % 9]
            lifecycle = QUERY_ORDERS["lifecycle_status"][index % 8]
            readiness = QUERY_ORDERS["readiness_status"][index % 4]
            if index == 4:
                delivery, lifecycle, readiness = "FAILED", "", "future_connection"
            if index == 25:
                lifecycle = "unknown"
            resource = SandboxResource(
                request_id=application.id, owner_user_id=owner.id, environment_name=f"query_env_{index}",
                azure_sandbox_id=f"azure-query-{index}", device_auth_status="pat_ready",
                provisioning_status=delivery, lifecycle_status=lifecycle, readiness_status=readiness,
                failed_operation_type="initialize" if delivery == "failed" else None, created_at=created,
            )
            db.add(resource)
            db.flush()
            common = {"owner": owner.login, "owner_user_id": owner.id, "created_at": created.isoformat(),
                      "sandbox_type": "unknown" if kind == "unrecognized" else kind}
            requests_expected.append({"id": application.id, "status": "approved", **common})
            resources_expected.append({
                "id": resource.id, "request_id": application.id, **common,
                "provisioning_status": delivery if delivery in QUERY_ORDERS["provisioning_status"] else "unknown",
                "lifecycle_status": lifecycle if lifecycle in QUERY_ORDERS["lifecycle_status"] else "unknown",
                "readiness_status": readiness if readiness in QUERY_ORDERS["readiness_status"] else "unknown",
            })
        extras = {}
        for index, (name, status, resource_values) in enumerate([
            ("pending", "pending", None), ("rejected", "rejected", None), ("withdrawn", "withdrawn", None),
            ("unknown", "unexpected", None),
            ("not_created", "approved", {}),
            ("candidate", "approved", {"azure_sandbox_id": " \t\n\u3000", "reconciliation_candidate_id": "unverified"}),
            ("unknown_create", "approved", {"provisioning_status": "needs_reconciliation", "failed_operation_type": "create",
                                            "operation_id": "old-create-operation"}),
            ("pat_unknown", "approved", {"provisioning_status": "needs_reconciliation", "failed_operation_type": "activate",
                                        "operation_stage": "pat_credential_in_flight"}),
            ("creating", "approved", {"operation_type": "activate", "operation_stage": "queued"}),
        ]):
            owner = owners[5 if index % 2 == 0 else 6]
            created = datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(minutes=45 + index)
            application = SandboxRequest(user_id=owner.id, purpose=name, status=status, created_at=created)
            db.add(application)
            db.flush()
            if resource_values is not None:
                db.add(SandboxResource(request_id=application.id, owner_user_id=owner.id,
                                       environment_name=f"extra_env_{index}", device_auth_status="not_started",
                                       **resource_values))
            extras[name] = application.id
            requests_expected.append({"id": application.id, "owner": owner.login, "owner_user_id": owner.id,
                                      "status": status if status in QUERY_ORDERS["status"] else "unknown",
                                      "sandbox_type": "copilot", "created_at": created.isoformat()})
        db.commit()
    return {"requests": requests_expected, "resources": resources_expected, "extras": extras,
            "owners": {owner.login: owner.id for owner in owners}}


def query_pages(client, path, parameters=()):
    collected = []
    offset = 0
    total = None
    while True:
        response = client.get(path, query_string=[*parameters, ("limit", 20), ("offset", offset)])
        assert response.status_code == 200, response.json
        assert isinstance(response.json, list)
        assert response.headers["Cache-Control"] == "no-store"
        count = int(response.headers["X-Total-Count"])
        assert total is None or total == count
        total = count
        assert len(response.json) == min(20, max(total - offset, 0))
        collected.extend(response.json)
        if offset + 20 >= total:
            break
        offset += 20
    assert len({row["id"] for row in collected}) == total
    return collected


def expected_query_order(rows, field, direction):
    def key(row):
        if field == "owner":
            return (row["owner"].lower(), row["owner_user_id"])
        if field == "created_at":
            return datetime.fromisoformat(row["created_at"]).timestamp()
        values = QUERY_ORDERS[field]
        return values.index(row[field]) if row[field] in values else len(values)
    ordered = sorted(rows, key=lambda row: row["id"], reverse=True)
    ordered.sort(key=lambda row: row["created_at"], reverse=True)
    known = [row for row in ordered if field not in QUERY_ORDERS or row[field] != "unknown"]
    unknown = [row for row in ordered if field in QUERY_ORDERS and row[field] == "unknown"]
    if field == "owner":
        # User-ID tie-break is always ascending, including descending login order.
        known.sort(key=lambda row: row["owner_user_id"])
        known.sort(key=lambda row: row["owner"].lower(), reverse=direction == "desc")
    else:
        known.sort(key=key, reverse=direction == "desc")
    return known + unknown


@pytest.mark.parametrize("kind,field", [
    ("requests", "owner"), ("requests", "status"), ("requests", "sandbox_type"), ("requests", "created_at"),
    ("resources", "owner"), ("resources", "sandbox_type"), ("resources", "provisioning_status"),
    ("resources", "lifecycle_status"), ("resources", "readiness_status"), ("resources", "created_at"),
])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_admin_query_global_sort_three_pages(client, admin_query_data, kind, field, direction):
    parameters = [("sort_by", field), ("sort_order", direction)]
    if kind == "resources":
        parameters.append(("created_only", "true"))
    actual = query_pages(client, f"/api/v1/admin/{kind}", parameters)
    expected = admin_query_data[kind]
    assert len(actual) == (54 if kind == "requests" else 45)
    wanted = expected_query_order(expected, field, direction)
    assert {row["id"] for row in actual} == {row["id"] for row in wanted}
    assert [row["id"] for row in actual] == [row["id"] for row in wanted]
    for row, expected_row in zip(actual, wanted):
        for name in QUERY_ORDERS:
            if name in expected_row:
                assert row[name] == expected_row[name]


def test_admin_query_filters_history_and_created_boundary(client, admin_query_data):
    data = admin_query_data
    all_requests = query_pages(client, "/api/v1/admin/requests")
    assert len(all_requests) == 54
    assert [row["id"] for row in all_requests] == sorted((row["id"] for row in all_requests), reverse=True)
    by_purpose = {row["purpose"]: row for row in all_requests}
    for name in ("rejected", "withdrawn", "pending", "unknown"):
        assert by_purpose[name]["resource_id"] is None
        assert by_purpose[name]["delivery_status"] is None
        assert by_purpose[name]["sandbox_creation_status"] == "not_applicable"
    for name, creation in [("not_created", "not_created"), ("candidate", "not_created"),
                           ("unknown_create", "unknown"), ("pat_unknown", "not_created"), ("creating", "creating")]:
        row = by_purpose[name]
        assert row["sandbox_creation_status"] == creation
        detail = client.get(f"/api/v1/resources/{row['resource_id']}")
        assert detail.status_code == 200
        assert detail.json["id"] == row["resource_id"]
    created = query_pages(client, "/api/v1/admin/resources", [("created_only", "true")])
    assert len(created) == 45
    assert {row["id"] for row in created} == {row["id"] for row in data["resources"]}
    assert any(row["lifecycle_status"] == "deleted" for row in created)
    assert any(row["provisioning_status"] == "failed" and row["failed_operation_type"] == "initialize" for row in created)
    assert len(query_pages(client, "/api/v1/admin/resources")) == 50  # old platform-resource default
    assert len(query_pages(client, "/api/v1/admin/resources", [("created_only", "false")])) == 50
    assert len(query_pages(client, "/api/admin/requests")) == 54
    for path in ("/api/v1/admin/requests", "/api/v1/admin/resources"):
        assert query_pages(client, path, [("sandbox_type", "vscode")]) == []
        assert query_pages(client, path, [("owner_user_id", "999999")]) == []
    exact = query_pages(client, "/api/v1/admin/resources", [("created_only", "true"), ("owner_user_id", data["owners"]["target"]),
                        ("provisioning_status", "failed"), ("provisioning_status", "completed"),
                        ("provisioning_status", "failed"), ("sandbox_type", "copilot")])
    wanted = [row for row in data["resources"] if row["owner_user_id"] == data["owners"]["target"]]
    assert {row["id"] for row in exact} == {row["id"] for row in wanted}
    assert len(exact) == 2  # on default pages 2 and 3; not the similarly named TARGET owner
    pending = query_pages(client, "/api/v1/admin/requests", [("status", "pending")])
    assert [row["id"] for row in pending] == [data["extras"]["pending"]]
    history = query_pages(client, "/api/v1/admin/requests", [("status", "rejected"), ("status", "withdrawn")])
    assert {row["id"] for row in history} == {data["extras"]["rejected"], data["extras"]["withdrawn"]}
    for field in ("provisioning_status", "lifecycle_status", "readiness_status", "sandbox_type"):
        for value in [*QUERY_ORDERS[field], "unknown"]:
            actual = query_pages(client, "/api/v1/admin/resources", [("created_only", "true"), (field, value)])
            assert {row["id"] for row in actual} == {row["id"] for row in data["resources"] if row[field] == value}
    for field in ("status", "sandbox_type"):
        for value in [*QUERY_ORDERS[field], "unknown"]:
            actual = query_pages(client, "/api/v1/admin/requests", [(field, value)])
            assert {row["id"] for row in actual} == {row["id"] for row in all_requests if row[field] == value}


def test_admin_applicants_independent_paged_literal_and_stable_id(app, client, admin_query_data):
    candidates = query_pages(client, "/api/v1/admin/applicants", [("q", " tArGeT ")])
    assert {row["id"] for row in candidates} == {admin_query_data["owners"]["target"], admin_query_data["owners"]["TARGET"]}
    assert [row["id"] for row in candidates] == sorted(row["id"] for row in candidates)
    literal = query_pages(client, "/api/v1/admin/applicants", [("q", "_%")])
    assert [row["login"] for row in literal] == ["name_%"]
    target_id = admin_query_data["owners"]["target"]
    with Session(app.extensions["db_engine"]) as db:
        db.get(User, target_id).login = "renamed"
        # More than one candidate page, each with genuine application records.
        for index in range(45):
            owner = User(github_id=1000 + index, login=f"candidate-{index:02}")
            db.add(owner)
            db.flush()
            db.add(SandboxRequest(user_id=owner.id, purpose="candidate history"))
        db.add(User(github_id=2000, login="candidate-no-record"))
        db.commit()
    candidates = query_pages(client, "/api/v1/admin/applicants", [("q", "candidate-")])
    assert [row["login"] for row in candidates] == [f"candidate-{index:02}" for index in range(45)]
    exact = query_pages(client, "/api/v1/admin/requests", [("owner_user_id", target_id)])
    assert len(exact) == 2
    assert all(row["owner"] == "renamed" and row["owner_user_id"] == target_id for row in exact)
    resource = admin_query_data["resources"][0]
    located = query_pages(client, "/api/v1/admin/resources", [("created_only", "true"), ("resource_id", resource["id"])])
    assert [row["id"] for row in located] == [resource["id"]]
    request_rows = query_pages(client, "/api/v1/admin/requests", [("request_id", resource["request_id"])])
    assert [row["id"] for row in request_rows] == [resource["request_id"]]
    assert query_pages(client, "/api/v1/admin/resources", [("resource_id", "00000000-0000-0000-0000-000000000001")]) == []


@pytest.mark.parametrize("path,query", [
    ("requests", "q=owner"), ("requests", "status="), ("requests", "status=not-real"),
    ("requests", "status=pending&status=no"), ("requests", "owner_user_id=0"), ("requests", "request_id=-1"),
    ("requests", "owner_user_id=1&owner_user_id=2"), ("requests", "limit=1&limit=2"),
    ("requests", "limit=101"), ("requests", "limit=0"), ("requests", "offset=-1"), ("requests", "offset=1.1"),
    ("requests", "sort_by=status"), ("requests", "sort_order=asc"), ("requests", "sort_by=status&sort_order=up"),
    ("requests", "sort_by=delivery_status&sort_order=asc"), ("requests", "sandbox_type=other"),
    ("resources", "created_only=1"), ("resources", "created_only=true&created_only=false"),
    ("resources", "resource_id=bad"), ("resources", "lifecycle_status=not-real"),
    ("resources", "readiness_status="), ("resources", "sort_by=status&sort_order=asc"),
    ("resources", "sort_by=created_at&sort_order=asc&sort_order=desc"),
    ("applicants", "q="), ("applicants", "q=a&q=b"), ("applicants", "q=" + "a" * 256),
    ("applicants", "owner_user_id=1"), ("applicants", "sort_by=owner&sort_order=asc"),
])
def test_admin_query_rejects_invalid_parameters(client, monkeypatch, path, query):
    login(client, monkeypatch, login="reviewer", github_id=100)
    response = client.get(f"/api/v1/admin/{path}?{query}")
    assert response.status_code == 400
    assert response.json["error"] == "invalid_request"


@pytest.mark.parametrize("path", ["requests", "resources", "applicants"])
def test_admin_query_auth_precedes_parameter_validation(client, monkeypatch, path):
    url = f"/api/v1/admin/{path}?unexpected=bad"
    assert client.get(url).status_code == 401
    login(client, monkeypatch)
    assert client.get(url).status_code == 403


def test_admin_query_reads_are_bounded_and_have_no_write_side_effects(app, client, admin_query_data):
    statements = []
    engine = app.extensions["db_engine"]
    def capture(_connection, _cursor, statement, _parameters, _context, _many):
        statements.append(statement)
    event.listen(engine, "before_cursor_execute", capture)
    try:
        for path in ("requests", "resources", "applicants"):
            statements.clear()
            response = client.get(f"/api/v1/admin/{path}?limit=20")
            assert response.status_code == 200
            assert len(response.json) > 0
            # The fixture's Session may already hold the authenticated user in its identity map.
            # Always exactly one full COUNT and one eager-loaded page, at most one auth read.
            reads = [statement for statement in statements if statement.lstrip().upper() != "BEGIN"]
            assert 2 <= len(reads) <= 3
            assert sum("count(*)" in statement for statement in statements) == 1
            assert sum("LIMIT" in statement for statement in statements) == 1
            assert all(statement.lstrip().upper().startswith("SELECT") for statement in reads)
            assert sum(statement.lstrip().upper() == "BEGIN" for statement in statements) <= 1
    finally:
        event.remove(engine, "before_cursor_execute", capture)


def test_admin_query_legacy_effective_display_and_no_internal_ids_for_applicant(app, client, monkeypatch):
    login(client, monkeypatch)
    frozen = datetime(2026, 11, 26, 4, 0, tzinfo=timezone.utc)
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = db.scalar(select(User).where(User.login == "owner"))
        owner.copilot_authorized = True
        owner.copilot_token_expires_at = frozen
        application = SandboxRequest(user_id=owner.id, purpose="legacy", status="approved")
        db.add(application)
        db.flush()
        resource = SandboxResource(request_id=application.id, owner_user_id=owner.id, environment_name="legacy_env",
                                   azure_sandbox_id="legacy-azure", provisioning_status="completed", lifecycle_status="running",
                                   readiness_status="ready", device_auth_status="legacy")
        db.add(resource)
        db.commit()
        resource_id, request_id = resource.id, application.id
    assert "owner_user_id" not in client.get("/api/v1/requests").json[0]
    assert "owner_user_id" not in client.get("/api/v1/resources").json[0]
    login(client, monkeypatch, login="reviewer", github_id=100)
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen
    monkeypatch.setattr("backend.app.datetime", FrozenDatetime)
    monkeypatch.setattr("backend.service.utcnow", lambda: pytest.fail("Administrator read must capture time once"))
    expired = query_pages(client, "/api/v1/admin/resources", [("created_only", "true"),
                          ("provisioning_status", "awaiting_reauthorization"), ("readiness_status", "not_ready"),
                          ("lifecycle_status", "running")])
    assert [row["id"] for row in expired] == [resource_id]
    assert expired[0]["raw_provisioning_status"] == "completed"
    assert expired[0]["raw_readiness_status"] == "ready"
    application = query_pages(client, "/api/v1/admin/requests", [("request_id", request_id)])[0]
    assert application["delivery_status"] == expired[0]["provisioning_status"]
    assert application["delivery_message"] == expired[0]["user_error_message"] == "Copilot reauthorization is required."
    assert query_pages(client, "/api/v1/admin/resources", [("provisioning_status", "completed")]) == []
    with Session(app.extensions["db_engine"]) as db:
        resource = db.get(SandboxResource, resource_id)
        assert (resource.provisioning_status, resource.readiness_status) == ("completed", "ready")


def test_admin_pending_decision_last_page_and_history_retained(app, client, monkeypatch):
    me = login(client, monkeypatch, login="reviewer", github_id=100)
    with Session(app.extensions["db_engine"], expire_on_commit=False) as db:
        owner = User(github_id=300, login="queue-owner")
        db.add(owner)
        db.flush()
        applications = [SandboxRequest(user_id=owner.id, purpose=f"pending-{index}") for index in range(21)]
        db.add_all(applications)
        db.commit()
        oldest_id = applications[0].id
    last = client.get("/api/v1/admin/requests?status=pending&limit=20&offset=20")
    assert int(last.headers["X-Total-Count"]) == 21
    assert [row["id"] for row in last.json] == [oldest_id]
    decision_path = f"/api/v1/admin/requests/{oldest_id}/decision"
    response = client.post(decision_path, headers={"X-CSRF-Token": me["csrf"]}, json={"decision": "approve"})
    assert response.status_code == 200
    overflow = client.get("/api/v1/admin/requests?status=pending&limit=20&offset=20")
    assert overflow.json == []
    assert int(overflow.headers["X-Total-Count"]) == 20
    queue = query_pages(client, "/api/v1/admin/requests", [("status", "pending")])
    assert oldest_id not in {row["id"] for row in queue}
    assert client.post(decision_path, headers={"X-CSRF-Token": me["csrf"]},
                       json={"decision": "reject", "reason": "late"}).status_code == 409
    history = query_pages(client, "/api/v1/admin/requests", [("request_id", oldest_id)])
    assert history[0]["status"] == "approved"
    assert history[0]["sandbox_creation_status"] == "not_created"
    assert query_pages(client, "/api/v1/admin/resources", [("created_only", "true")]) == []


def test_admin_count_and_page_share_read_snapshot_during_concurrent_change(app, client, monkeypatch):
    engine = app.extensions["db_engine"]
    # This fixture owns only its tmp_path SQLite file; WAL permits a concurrent writer.
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    login(client, monkeypatch, login="reviewer", github_id=100)
    with Session(engine, expire_on_commit=False) as db:
        owner = User(github_id=300, login="snapshot-owner")
        db.add(owner)
        db.flush()
        application = SandboxRequest(user_id=owner.id, purpose="snapshot")
        db.add(application)
        db.commit()
        application_id = application.id
    changed = False
    def change_after_count(_connection, _cursor, statement, _parameters, _context, _many):
        nonlocal changed
        if "count(*)" in statement and not changed:
            changed = True
            with Session(engine) as writer:
                writer.get(SandboxRequest, application_id).status = "withdrawn"
                writer.commit()
    event.listen(engine, "after_cursor_execute", change_after_count)
    try:
        response = client.get("/api/v1/admin/requests?status=pending")
        assert changed
        assert response.status_code == 200
        assert int(response.headers["X-Total-Count"]) == 1
        assert [row["id"] for row in response.json] == [application_id]
        assert response.json[0]["status"] == "pending"
    finally:
        event.remove(engine, "after_cursor_execute", change_after_count)
    with Session(engine) as db:
        assert db.get(SandboxRequest, application_id).status == "withdrawn"
