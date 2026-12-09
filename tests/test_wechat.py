import json
import base64
import importlib.util
import os
import runpy
import shutil
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
from threading import Barrier
from types import SimpleNamespace

import jwt
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import event, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app import create_app
from backend.azure_sandboxes import AmbiguousOperationError, AzureSandboxAuthenticationError, AzureSandboxHttpError
from backend.models import (
    Base, SandboxRequest, SandboxResource, User, WechatBinding, WechatInstance, WechatLoginAttempt, utcnow,
)
from backend.wechat_codes import WechatCodeError, WechatQrCipher, valid_qr
from backend.wechat_runtime import ASSETS, ASSET_NAMES, WechatRuntime, WechatRuntimeError, parse_response, runtime_assets
from backend.wechat_worker import WechatWorker
from backend.worker import claim_next

QR = "https://work.weixin.qq.com/qr/synthetic-test-only"
LITE_QR = "https://liteapp.weixin.qq.com/qr?code=synthetic-test-only"
CREATE = {"instance_name": "Owner_Env", "risk_acknowledged": True, "risk_notice_version": "wechat-v1"}
REMOVE = {"confirm_record_only": True, "risk_notice_version": "wechat-remove-v1"}
HEADERS = {"X-CSRF-Token": "synthetic-csrf"}


@pytest.fixture
def portal(tmp_path):
    app = create_app({
        "TESTING": True, "SECRET_KEY": "a" * 40, "JWT_SECRET": "b" * 40,
        "DEVICE_CODE_KEY": None, "WECHAT_QR_KEY": Fernet.generate_key().decode(),
        "WECHAT_BINDING_AVAILABLE": True, "APPROVAL_ONLY": False,
        "DATABASE_URL": f"sqlite:///{tmp_path / 'wechat.db'}",
        "GITHUB_CLIENT_ID": "client", "GITHUB_CLIENT_SECRET": "synthetic-secret",
        "PUBLIC_BASE_URL": "http://localhost:8080", "COOKIE_SECURE": False,
        "ADMIN_GITHUB_LOGINS": "reviewer", "REQUIRE_MIGRATED_DB": False,
    })
    engine = app.extensions["db_engine"]
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        users = [User(id=i, github_id=i, login=f"owner{i}", admin_binding_login="reviewer" if i == 3 else None)
                 for i in range(1, 4)]
        session.add_all(users)
        session.flush()
        rids = []
        for i in range(1, 4):
            application = SandboxRequest(user_id=i, environment_name=f"Env_{i}", status="approved", purpose="synthetic")
            session.add(application)
            session.flush()
            resource = SandboxResource(
                request_id=application.id, owner_user_id=i, environment_name=f"Env_{i}",
                azure_sandbox_id=f"azure-{i}", provisioning_status="completed", lifecycle_status="running",
                device_auth_status="pat_ready", copilot_initialized_at=utcnow(),
            )
            session.add(resource)
            session.flush()
            rids.append(resource.id)
        session.commit()
    yield app, engine, rids
    engine.dispose()


def client_for(app, user_id=1):
    client = app.test_client()
    token = jwt.encode({"sub": str(user_id), "exp": utcnow() + timedelta(hours=1),
                        "csrf": HEADERS["X-CSRF-Token"], "version": 0}, app.config["JWT_SECRET"], algorithm="HS256")
    client.set_cookie("sandbox_session", token)
    return client


def create(client, rid, *, key=None, name="Owner_Env"):
    return client.post(f"/api/v1/resources/{rid}/wechat-bindings", json={**CREATE, "instance_name": name},
                       headers={**HEADERS, "Idempotency-Key": key or str(uuid4())})


def path(rid, bid=None):
    return f"/api/v1/resources/{rid}/wechat-bindings" + (f"/{bid}" if bid else "")


def retry(client, rid, bid, attempt, *, key=None, csrf=True):
    return client.post(path(rid, bid) + "/login-retries", json={"expected_attempt_id": attempt},
                       headers={**(HEADERS if csrf else {}), "Idempotency-Key": key or str(uuid4())})


@pytest.mark.parametrize("name", ["A", "1", "JunQianz_SandBox_Env", "DevOps-zhuang_SandBox_Env-2", "A" * 100])
def test_env_names_accepted_without_current_authorization(portal, name):
    app, engine, rids = portal
    with Session(engine) as session:
        resource = session.get(SandboxResource, rids[0])
        resource.device_auth_status = "expired"
        resource.provisioning_status = "awaiting_reauthorization"
        session.commit()
    client = client_for(app)
    response = create(client, rids[0], name=name)
    assert response.status_code == 202
    listing = client.get(path(rids[0])).json
    assert listing["items"][0]["instance_name"] == name
    assert listing["items"][0]["login_status"] == "not_started"
    assert listing["can_add"] is False


@pytest.mark.parametrize("name", ["", "A" * 101, "中文", "a b", " a", "_a", "a-", "a__b", "a-_b", "a\n", None, 3])
def test_invalid_names_rejected_without_reservation(portal, name):
    app, engine, rids = portal
    response = create(client_for(app), rids[0], name=name)
    assert (response.status_code, response.json["error"]) == (400, "invalid_instance_name")
    with Session(engine) as session:
        assert session.scalar(select(WechatInstance)) is None


@pytest.mark.parametrize("changes,expected", [
    ({"copilot_initialized_at": None}, "activation_required"),
    ({"provisioning_status": "initializing"}, "activation_required"),
    ({"provisioning_status": "failed"}, "activation_required"),
    ({"azure_sandbox_id": None}, "activation_required"),
    ({"lifecycle_status": "stopped"}, "sandbox_resume_required"),
    ({"lifecycle_status": "deleted"}, "sandbox_state_unknown"),
    ({"lifecycle_status": "unknown"}, "sandbox_state_unknown"),
    ({"operation_type": "stop"}, "resource_busy"),
])
def test_add_eligibility(portal, changes, expected):
    app, engine, rids = portal
    with Session(engine) as session:
        session.execute(update(SandboxResource).where(SandboxResource.id == rids[0]).values(**changes))
        session.commit()
    response = create(client_for(app), rids[0])
    assert (response.status_code, response.json["error"]) == (409, expected)


def test_initialization_capability_is_not_pat_eligibility(portal):
    app, engine, rids = portal
    with Session(engine) as session:
        resource = session.get(SandboxResource, rids[0])
        resource.device_auth_status = "legacy"
        resource.pat_activated_at = None
        session.commit()
    rows = client_for(app).get("/api/v1/resources").json
    assert rows[0]["activation_completed"] is True
    assert rows[0]["can_manage_wechat"] is True
    assert rows[0]["pat_update_eligible"] is False


def test_idempotency_single_slot_permanent_names_and_record_only_remove(portal):
    app, engine, rids = portal
    client = client_for(app)
    key = str(uuid4())
    first = create(client, rids[0], key=key)
    assert first.status_code == 202
    bid = first.json["binding_id"]
    assert create(client, rids[0], key=key).json == first.json
    assert create(client, rids[0], key=key, name="Different").json["error"] == "idempotency_conflict"
    assert create(client, rids[0], name="Different").json["error"] == "binding_limit_reached"
    assert client.delete(path(rids[0], bid), json={}, headers=HEADERS).status_code == 400
    with Session(engine) as session:
        session.get(SandboxResource, rids[0]).lifecycle_status = "stopped"
        session.commit()
    response = client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS)
    assert response.json == {"outcome": "record_removed", "bridge_revoked": False, "name_reusable": False}
    assert client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS).json == response.json
    assert client.get(path(rids[0])).json["items"] == []
    assert client.get(path(rids[0], bid) + "/login").status_code == 404
    assert client.get(f"/api/v1/resources/{rids[0]}/wechat-binding-requests/{key}").json["outcome"] == "removed"
    assert create(client, rids[0], key=key).json["outcome"] == "removed"
    with Session(engine) as session:
        session.get(SandboxResource, rids[0]).lifecycle_status = "running"
        session.commit()
    assert create(client, rids[0], name="owner_env").json["error"] == "instance_name_reserved"
    second = create(client, rids[0], name="Another")
    assert second.status_code == 202
    with Session(engine) as session:
        old = session.get(WechatInstance, bid)
        new = session.get(WechatInstance, second.json["binding_id"])
        assert old.runtime_instance != new.runtime_instance
        assert old.detached_at and old.stage == "abandoned"
        assert session.get(SandboxResource, rids[0]).operation_type is None


def test_owner_only_including_admin_and_csrf(portal):
    app, engine, rids = portal
    owner = client_for(app)
    key = str(uuid4())
    bid = create(owner, rids[0], key=key).json["binding_id"]
    attempt_id = owner.get(path(rids[0], bid)).json["attempt_id"]
    for user in (2, 3):
        other = client_for(app, user)
        for suffix in ("", f"/{bid}", f"/{bid}/login"):
            assert other.get(path(rids[0]) + suffix).status_code == 404
        assert other.get(f"/api/v1/resources/{rids[0]}/wechat-binding-requests/{key}").status_code == 404
        assert create(other, rids[0]).status_code == 404
        assert other.delete(path(rids[0], bid), headers=HEADERS, json=REMOVE).status_code == 404
        assert other.post(path(rids[0], bid) + "/reconcile", headers=HEADERS).status_code == 404
        assert retry(other, rids[0], bid, attempt_id).status_code == 404
    assert retry(owner, rids[0], bid, attempt_id, csrf=False).status_code == 403
    assert owner.delete(path(rids[0], bid), json=REMOVE).status_code == 403
    assert owner.post(path(rids[0], bid) + "/reconcile").status_code == 403
    assert app.test_client().get(path(rids[0])).status_code == 401
    response = owner.get(path(rids[0], bid) + "/login")
    assert response.headers["Cache-Control"] == "no-store, private"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "Cookie" in response.headers["Vary"]


def test_cipher_context_ttl_and_secret_projection(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    cipher = app.extensions["wechat_qr_cipher"]
    until = utcnow() + timedelta(seconds=40)
    with Session(engine) as session:
        item = session.get(WechatInstance, bid)
        item.login_status = "waiting"
        item.qr_generation = 1
        item.qr_valid_until = until
        item.qr_ciphertext = cipher.encrypt(QR, item.resource_id, bid, item.remote_operation_id, 1, until)
        ciphertext = item.qr_ciphertext
        operation = item.remote_operation_id
        session.commit()
    assert client.get(path(rids[0], bid) + "/login").json["qr_payload"] == QR
    assert "qr_payload" not in client.get(path(rids[0], bid)).json
    assert QR not in client.get(path(rids[0])).text
    with pytest.raises(WechatCodeError):
        cipher.decrypt(ciphertext, rids[1], bid, operation, 1, until, utcnow())
    with pytest.raises(WechatCodeError):
        cipher.decrypt(ciphertext, rids[0], bid, operation, 2, until, utcnow())
    with pytest.raises(WechatCodeError):
        cipher.decrypt(ciphertext, rids[0], bid, operation, 1, until, until)
    app.extensions["wechat_qr_cipher"] = WechatQrCipher(Fernet.generate_key().decode())
    assert client.get(path(rids[0], bid) + "/login").json["error"] == "qr_unavailable"
    with Session(engine) as session:
        session.get(WechatInstance, bid).qr_valid_until = utcnow() - timedelta(seconds=1)
        session.commit()
    assert "qr_payload" not in client.get(path(rids[0], bid) + "/login").json
    with Session(engine) as session:
        assert session.get(WechatInstance, bid).qr_ciphertext is None


class FakeCloud:
    def __init__(self):
        self.state = "Running"
        self.calls = []

    def get(self, sandbox_id):
        self.calls.append(("get", sandbox_id))
        return {"id": sandbox_id, "state": self.state}

    def execute_command(self, *args, **kwargs):
        pytest.fail("The test runtime should control execution.")


class FakeRuntime:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.calls = []
        self.attempts = []

    def execute(self, client, resource, instance, action, *, attempt):
        self.calls.append((action, instance.id))
        self.attempts.append((attempt.id, attempt.previous_attempt_id))
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        if callable(outcome):
            return outcome(resource, instance)
        return outcome


def worker(portal, runtime, *, available=True):
    app, engine, _ = portal
    cloud = FakeCloud()
    return WechatWorker(engine, cloud, worker_id="synthetic-worker", cipher=app.extensions["wechat_qr_cipher"],
                        available=available, runtime=runtime), cloud


def due(engine, bid):
    with Session(engine) as session:
        session.get(WechatInstance, bid).next_attempt_at = utcnow() - timedelta(seconds=1)
        session.commit()


VERIFIED_TIMEOUT = {
    "outcome": "expired", "login_status": "expired", "process_status": "exited",
    "error_code": "login_timeout", "retryable_timeout": True,
}


@pytest.mark.parametrize("qr_payload", [QR, LITE_QR])
def test_qr_rotation_timeout_and_retry_keep_binding_and_fence_old_attempt(portal, qr_payload):
    app, engine, rids = portal
    rid = rids[0]
    client = client_for(app)
    initial = create(client, rid).json
    bid, old_attempt = initial["binding_id"], initial["attempt_id"]
    detail = path(rid, bid)
    original = client.get(detail).json
    now = utcnow().timestamp()
    deadline = now + 299.75
    waiting = {
        "outcome": "awaiting_scan", "login_status": "waiting", "process_status": "running",
        "login_deadline": deadline,
    }
    runtime = FakeRuntime([
        {"outcome": "setup_ready"}, {"outcome": "starting"},
        {**waiting, "qr_generation": 1, "qr_payload": qr_payload, "valid_until": now + 60},
        {**waiting, "qr_generation": 2},
        {**waiting, "qr_generation": 3, "qr_payload": qr_payload + "-new", "valid_until": now + 60},
        {**VERIFIED_TIMEOUT, "qr_generation": 4},
        {"outcome": "setup_ready"},
    ])
    job, _ = worker(portal, runtime)
    for expected_code, generation in ((None, 0), (None, 0), (qr_payload, 1), (None, 2), (qr_payload + "-new", 3)):
        due(engine, bid)
        assert job.run_once()
        login = client.get(detail + "/login").json
        assert (login.get("qr_payload"), login["qr_generation"]) == (expected_code, generation)
    due(engine, bid)
    old_claim = job.claim()
    assert job.write(old_claim, job.observation(
        SimpleNamespace(qr_generation=3, stage="awaiting_scan"), next(runtime.outcomes)))
    assert client.get(detail + "/login").json["can_retry_login"] is True
    key = str(uuid4())
    accepted = retry(client, rid, bid, old_attempt, key=key)
    assert accepted.status_code == 202 and accepted.headers["Cache-Control"] == "no-store, private"
    new_attempt = accepted.json["attempt_id"]
    assert new_attempt != old_attempt
    assert retry(client, rid, bid, old_attempt, key=key).json == accepted.json
    assert retry(client, rid, bid, new_attempt, key=key).json["error"] == "idempotency_conflict"
    assert retry(client, rid, bid, old_attempt).json["error"] == "wechat_attempt_changed"
    assert not job.write(old_claim, {"stage": "login_confirmed"})
    latest = client.get(detail).json
    assert (latest["instance_name"], latest["runtime_instance"]) == (original["instance_name"], original["runtime_instance"])
    assert latest["attempt_id"] == new_attempt and latest["qr_generation"] == 0
    assert "qr_payload" not in client.get(detail + "/login").json
    assert job.run_once()
    assert runtime.attempts[-1] == (new_attempt, old_attempt)
    with Session(engine) as session:
        assert session.get(WechatInstance, bid).remote_operation_id == old_attempt
        assert session.get(WechatLoginAttempt, old_attempt).retryable_timeout is True
        assert session.get(WechatLoginAttempt, new_attempt).stage == "preflight"


def test_qr_longer_than_the_one_minute_display_window_is_not_published(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    now = utcnow().timestamp()
    job, _ = worker(portal, FakeRuntime([{
        "outcome": "awaiting_scan", "login_status": "waiting", "process_status": "running",
        "qr_payload": QR, "qr_generation": 1, "valid_until": now + 65, "login_deadline": now + 290,
    }]))
    due(engine, bid)
    assert job.run_once()
    item = client.get(path(rids[0], bid)).json
    assert item["stage"] == "outcome_unknown"
    login = client.get(path(rids[0], bid) + "/login").json
    assert "qr_payload" not in login and login["can_retry_login"] is False


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_timeout_retries_have_only_one_successor(portal, same_key):
    app, engine, rids = portal
    rid = rids[0]
    initial = create(client_for(app), rid).json
    bid, old_attempt = initial["binding_id"], initial["attempt_id"]
    job, _ = worker(portal, FakeRuntime([VERIFIED_TIMEOUT]))
    assert job.run_once()
    barrier = Barrier(2)
    key = str(uuid4())

    def submit(_):
        client = client_for(app)
        barrier.wait(timeout=10)
        response = retry(client, rid, bid, old_attempt, key=key if same_key else str(uuid4()))
        return response.status_code, response.json.get("attempt_id")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(submit, range(2)))
    assert [status for status, _ in results] == ([202, 202] if same_key else [202, 409])
    with Session(engine) as session:
        successors = session.scalars(select(WechatLoginAttempt).filter_by(previous_attempt_id=old_attempt)).all()
        assert len(successors) == 1 and results[0][1] == successors[0].id
        if same_key:
            assert results[1][1] == successors[0].id
    assert client_for(app).delete(path(rid, bid), json=REMOVE, headers=HEADERS).status_code == 200
    assert job.run_once() is False


@pytest.mark.parametrize("outcome", [
    {"outcome": "failed", "error_code": "npm_registry_failed"},
    {"outcome": "not_found", "error_code": "prior_attempt_unverified"},
    {"outcome": "expired", "error_code": "login_timeout", "process_status": "exited"},
])
def test_observation_without_proof_cannot_enable_retry(portal, outcome):
    app, _, rids = portal
    client = client_for(app)
    initial = create(client, rids[0]).json
    job, _ = worker(portal, FakeRuntime([outcome]))
    assert job.run_once()
    bid, attempt_id = initial["binding_id"], initial["attempt_id"]
    assert client.get(path(rids[0], bid)).json["can_retry_login"] is False
    assert retry(client, rids[0], bid, attempt_id).json["error"] == "wechat_retry_unavailable"


def test_worker_background_sequence_qr_then_real_confirmation(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    now = utcnow().timestamp()
    runtime = FakeRuntime([
        {"outcome": "setup_started"}, {"outcome": "setup_ready"}, {"outcome": "starting"},
        {"outcome": "awaiting_scan", "login_status": "waiting", "process_status": "running",
         "qr_payload": QR, "qr_generation": 1, "valid_until": now + 50, "login_deadline": now + 290},
        {"outcome": "login_confirmed", "login_status": "confirmed", "process_status": "running",
         "login_confirmed_at": now + 0.1, "qr_generation": 1},
    ])
    job, cloud = worker(portal, runtime)
    for _ in range(4):
        due(engine, bid)
        assert job.run_once()
        with Session(engine) as session:
            assert session.get(SandboxResource, rids[0]).operation_type is None
    assert client.get(path(rids[0], bid) + "/login").json["qr_payload"] == QR
    assert client.get(path(rids[0], bid)).json["login_status"] == "waiting"
    due(engine, bid)
    assert job.run_once()
    assert client.get(path(rids[0], bid)).json["login_status"] == "confirmed"
    assert "qr_payload" not in client.get(path(rids[0], bid) + "/login").json
    assert [action for action, _ in runtime.calls] == ["setup", "inspect", "start", "inspect", "inspect"]
    assert job.run_once() is False
    before = len(cloud.calls)
    # Reads and record removal do not contact Azure and do not stop the runtime.
    client.get(path(rids[0]))
    client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS)
    assert len(cloud.calls) == before


def test_unknown_start_is_inspected_never_replayed_after_worker_restart(portal):
    app, engine, rids = portal
    bid = create(client_for(app), rids[0]).json["binding_id"]
    runtime = FakeRuntime([{"outcome": "setup_ready"}])
    job, cloud = worker(portal, runtime)
    with Session(engine) as session:
        item = session.get(WechatInstance, bid)
        resource = session.get(SandboxResource, rids[0])
        item.stage = "start_dispatched"
        item.resource_step_operation_id = str(uuid4())
        item.lease_owner = "dead-worker"
        item.lease_expires_at = utcnow() - timedelta(seconds=1)
        resource.operation_type = "wechat_start"
        resource.operation_id = item.resource_step_operation_id
        resource.lease_owner = "dead-worker"
        resource.lease_expires_at = item.lease_expires_at
        session.commit()
        assert claim_next(session, worker_id="legacy-worker", lease_seconds=120) is None
    assert job.run_once()
    assert runtime.calls == [("inspect", bid)]
    with Session(engine) as session:
        assert session.get(WechatInstance, bid).stage == "outcome_unknown"
        assert session.get(SandboxResource, rids[0]).provisioning_status == "completed"
    assert job.run_once() is False


@pytest.mark.parametrize("error", [
    AzureSandboxAuthenticationError("private authentication detail"),
    AzureSandboxHttpError(503),
])
def test_azure_read_failure_does_not_dispatch_and_logs_only_safe_details(portal, monkeypatch, caplog, error):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    runtime = FakeRuntime([])
    job, cloud = worker(portal, runtime)

    def failed_get(sandbox_id):
        raise error

    monkeypatch.setattr(cloud, "get", failed_get)
    assert job.run_once()
    assert runtime.calls == []
    detail = client.get(path(rids[0], bid)).json
    assert detail["last_error_code"] == "azure_read_failed"
    assert detail["stage"] == "outcome_unknown"
    assert "private authentication detail" not in caplog.text
    assert type(error).__name__ in caplog.text
    if isinstance(error, AzureSandboxHttpError):
        assert "http_status=503" in caplog.text
    assert job.run_once() is False
    with Session(engine) as session:
        assert session.get(SandboxResource, rids[0]).operation_type is None


def test_stop_before_dispatch_and_record_removal_prevent_cloud_execution(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    runtime = FakeRuntime([])
    job, cloud = worker(portal, runtime)
    cloud.state = "Stopped"
    assert job.run_once()
    assert runtime.calls == []
    assert client.get(path(rids[0], bid)).json["stage"] == "outcome_unknown"
    assert client.post(path(rids[0], bid) + "/reconcile", headers=HEADERS).status_code == 202
    client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS)
    before = len(cloud.calls)
    assert job.run_once()
    assert len(cloud.calls) == before


def test_detach_in_flight_cannot_resurrect_binding_or_qr(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]

    def detached(resource, instance):
        assert client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS).status_code == 200
        now = utcnow().timestamp()
        return {"outcome": "awaiting_scan", "login_status": "waiting", "process_status": "running",
                "qr_payload": QR, "qr_generation": 1, "valid_until": now + 40, "login_deadline": now + 290}

    job, _ = worker(portal, FakeRuntime([detached]))
    assert job.run_once()
    with Session(engine) as session:
        assert session.get(WechatBinding, bid) is None
        item = session.get(WechatInstance, bid)
        assert item.qr_ciphertext is None and item.stage == "abandoned"
        assert session.get(SandboxResource, rids[0]).operation_type is None


def test_lost_lease_cannot_apply_result(portal):
    app, engine, rids = portal
    bid = create(client_for(app), rids[0]).json["binding_id"]
    job, _ = worker(portal, FakeRuntime([]))
    claim = job.claim()
    with Session(engine) as session:
        session.get(WechatInstance, bid).task_generation += 1
        session.commit()
    assert job.write(claim, {"stage": "login_confirmed"}) is False
    with Session(engine) as session:
        assert session.get(WechatInstance, bid).stage != "login_confirmed"


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_requests_cannot_allocate_a_second_slot(portal, same_key):
    app, engine, rids = portal
    barrier = Barrier(2)
    key = str(uuid4())

    def submit(_):
        client = client_for(app)
        barrier.wait(timeout=10)
        return create(client, rids[0], key=key if same_key else str(uuid4())).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(submit, range(2)))
    assert statuses == ([202, 202] if same_key else [202, 409])
    with Session(engine) as session:
        assert len(session.scalars(select(WechatBinding)).all()) == 1
        assert len(session.scalars(select(WechatInstance)).all()) == 1


def test_two_resources_use_different_runtime_identities_and_qr_contexts(portal):
    app, engine, rids = portal
    first_client, second_client = client_for(app, 1), client_for(app, 2)
    bid1 = create(first_client, rids[0]).json["binding_id"]
    bid2 = create(second_client, rids[1]).json["binding_id"]
    cipher = app.extensions["wechat_qr_cipher"]
    until = utcnow() + timedelta(seconds=40)
    with Session(engine) as session:
        first, second = session.get(WechatInstance, bid1), session.get(WechatInstance, bid2)
        assert first.runtime_instance != second.runtime_instance
        assert first.instance_name == second.instance_name
        ciphertext = cipher.encrypt(QR, first.resource_id, bid1, first.remote_operation_id, 1, until)
        second.qr_ciphertext, second.qr_valid_until = ciphertext, until
        second.qr_generation, second.login_status = 1, "waiting"
        session.commit()
    assert second_client.get(path(rids[1], bid2) + "/login").json["error"] == "qr_unavailable"
    assert first_client.get(path(rids[1], bid2) + "/login").status_code == 404


def test_removed_inflight_job_is_reclaimed_only_to_release_its_slot(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    job, cloud = worker(portal, FakeRuntime([]))
    claim = job.claim()
    assert claim
    client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS)
    with Session(engine) as session:
        for item in (session.get(WechatInstance, bid), session.get(SandboxResource, rids[0])):
            item.lease_expires_at = utcnow() - timedelta(seconds=1)
        session.commit()
    assert job.run_once()
    assert cloud.calls == []
    with Session(engine) as session:
        assert session.get(SandboxResource, rids[0]).operation_type is None
        assert session.get(WechatInstance, bid).stage == "abandoned"
        assert session.get(WechatBinding, bid) is None


def test_database_read_failure_is_not_an_empty_list_and_does_not_log_private_error(portal, caplog):
    app, engine, rids = portal

    def fail(_conn, _cursor, statement, _parameters, _context, _many):
        if "wechat_instances" in statement:
            raise OperationalError("private-query", {"secret": "private-value"}, Exception("private-diagnostic"))

    event.listen(engine, "before_cursor_execute", fail)
    try:
        response = client_for(app).get(path(rids[0]))
        assert (response.status_code, response.json) == (503, {"error": "status_unavailable"})
        assert "private-" not in caplog.text
        assert "database operation failed" in caplog.text
    finally:
        event.remove(engine, "before_cursor_execute", fail)


@pytest.mark.parametrize("outcome,expected", [
    (AmbiguousOperationError("unknown"), "outcome_unknown"),
    ({"outcome": "failed", "error_code": "auth_profile_incompatible"}, "failed"),
])
def test_remote_failures_are_not_success(portal, outcome, expected):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    job, _ = worker(portal, FakeRuntime([outcome]))
    assert job.run_once()
    item = client.get(path(rids[0], bid)).json
    assert item["stage"] == expected
    assert item["login_status"] != "confirmed"


def test_feature_gate_blocks_new_dispatch_but_not_existing_records(portal):
    app, engine, rids = portal
    client = client_for(app)
    bid = create(client, rids[0]).json["binding_id"]
    app.config["WECHAT_BINDING_AVAILABLE"] = False
    job, cloud = worker(portal, FakeRuntime([]), available=False)
    assert job.run_once()
    assert cloud.calls == []
    assert client.get(path(rids[0], bid)).json["stage"] == "abandoned"
    assert client.delete(path(rids[0], bid), json=REMOVE, headers=HEADERS).status_code == 200
    assert create(client, rids[0], name="New").status_code == 503


def test_runtime_response_rejects_identity_secrets_bad_qr_and_fake_confirmation():
    expected = {"resource_id": "r", "instance_id": "i", "remote_operation_id": "o", "runtime_instance": "wc"}
    good = {"protocol": 1, **expected, "outcome": "starting"}
    assert parse_response(json.dumps(good), expected) == good
    verified = {**good, **VERIFIED_TIMEOUT}
    assert parse_response(json.dumps(verified), expected) == verified
    bad = [
        {**good, "resource_id": "someone-else"}, {**good, "token": "private"},
        {**good, "outcome": "login_confirmed"}, {**good, "protocol": True},
        {**good, "error_code": "raw private log"}, {**good, "observed_at": float("nan")},
        {**good, "qr_payload": "https://example.com/private"},
        {**good, "outcome": []}, {**good, "error_code": {}}, {**good, "qr_generation": 2**32},
        {**verified, "process_status": "running"}, {**verified, "retryable_timeout": 1},
        {**verified, "login_confirmed_at": utcnow().timestamp()},
    ]
    for value in bad:
        with pytest.raises(WechatRuntimeError):
            parse_response(json.dumps(value), expected)


def test_wechat_liteapp_qr_only_accepts_exact_https_host():
    assert valid_qr(LITE_QR)
    for value in (
        "http://liteapp.weixin.qq.com/qr",
        "https://liteapp.weixin.qq.com.evil.test/qr",
        "https://user@liteapp.weixin.qq.com/qr",
        "https://liteapp.weixin.qq.com:8443/qr",
    ):
        assert not valid_qr(value)
    expected = {"resource_id": "r", "instance_id": "i", "remote_operation_id": "o", "runtime_instance": "wc"}
    response = {
        "protocol": 1, **expected, "outcome": "awaiting_scan", "login_status": "waiting",
        "process_status": "running", "qr_generation": 1, "qr_payload": LITE_QR,
        "valid_until": 100.0, "login_deadline": 150.0,
    }
    assert parse_response(json.dumps(response), expected)["qr_payload"] == LITE_QR


def test_adapter_contract_with_node():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required for Sandbox adapter contract tests.")
    result = subprocess.run([node, "--test", str(Path(__file__).with_name("wechat_adapter.test.mjs"))],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_packaged_runtime_command_size_and_public_payload(portal):
    app, engine, rids = portal
    bid = create(client_for(app), rids[0]).json["binding_id"]

    class CaptureCloud:
        def execute_command(self, sandbox_id, *, command, args, working_directory):
            assert sandbox_id == "azure-1" and command == "python3" and working_directory == "/tmp"
            assert len(args[1].encode()) + len(args[3]) <= 120000
            payload = json.loads(base64.b64decode(args[3]))
            assert set(payload["assets"]) == set(ASSET_NAMES)
            assert payload["instance_name"] == "Owner_Env" and payload["previous_attempt_id"] is None
            assert "WECHAT_QR_KEY" not in json.dumps(payload)
            assert app.config["WECHAT_QR_KEY"] not in json.dumps(payload)
            return {"exitCode": 0, "stderr": "", "stdout": json.dumps({
                "protocol": 1, **{key: payload[key] for key in
                    ("resource_id", "instance_id", "remote_operation_id", "runtime_instance")},
                "outcome": "setup_started",
            })}

    with Session(engine) as session:
        item = session.get(WechatInstance, bid)
        result = WechatRuntime().execute(CaptureCloud(), session.get(SandboxResource, rids[0]),
                                         item, "setup", attempt=session.get(WechatLoginAttempt, item.current_attempt_id))
        assert result["outcome"] == "setup_started"


@pytest.fixture
def bootstrap():
    spec = importlib.util.spec_from_file_location("wechat_bootstrap_test", ASSETS / "bootstrap.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("node_script", [False, True])
@pytest.mark.parametrize("matching_host", [False, True])
def test_auth_profile_uses_existing_cli_without_version_pin(
    bootstrap, monkeypatch, tmp_path, node_script, matching_host,
):
    cli = tmp_path / "copilot"
    home = tmp_path / "home"
    home.mkdir()
    tail = ["--no-auto-update", "--host-environment", "Owner_Env" if matching_host else "Other_Env"]
    argv = (["/usr/bin/node", str(cli)] if node_script else [str(cli)]) + tail
    files = {
        "cmdline": b"\0".join(part.encode() for part in argv) + b"\0",
        "environ": b"HOME=/host-home\0PATH=/host-bin\0",
    }

    class Process:
        def joinpath(self, name):
            return SimpleNamespace(read_bytes=lambda: files[name])

        def stat(self):
            return SimpleNamespace(st_uid=0)

    class ProcRoot:
        def __truediv__(self, pid):
            assert pid == "123"
            return Process()

    def path(value):
        if value == "/proc":
            return ProcRoot()
        return home if value == "/host-home" else Path(value)

    def command(args, **kwargs):
        assert args[0] == "systemctl", "Authentication must not impose a CLI version probe"
        return "123"

    monkeypatch.setattr(bootstrap, "Path", path)
    monkeypatch.setattr(bootstrap, "command", command)
    monkeypatch.setattr(bootstrap.shutil, "which", lambda *args, **kwargs: str(cli))
    payload = {"resource_id": str(uuid4()), "auth_type": "pat_ready", "environment_name": "Owner_Env"}
    if matching_host:
        assert bootstrap.auth_profile(payload) == {"home": "/host-home", "cli": str(cli), "path": "/host-bin"}
    else:
        with pytest.raises(bootstrap.RuntimeFailure, match="auth_profile_incompatible"):
            bootstrap.auth_profile(payload)


@pytest.mark.parametrize("returncode,stdout,expected", [
    (0, b"loaded\n", "loaded"), (0, b"not-found\n", "not-found"), (1, b"not-found\n", "not-found"),
    (1, b"", None), (1, b"loaded\n", None), (0, b"unexpected\n", None),
])
def test_systemd_not_found_is_explicit_not_a_failed_first_install(bootstrap, monkeypatch, returncode, stdout, expected):
    monkeypatch.setattr(bootstrap.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=returncode, stdout=stdout))
    if expected is None:
        with pytest.raises(bootstrap.RuntimeFailure, match="runtime_command_failed"):
            bootstrap.load_state("synthetic.service")
    else:
        assert bootstrap.load_state("synthetic.service") == expected


@pytest.mark.parametrize("field,value", [
    ("resolved", "https://registry.npmjs.org.evil.test/package.tgz"),
    ("resolved", "file:../../outside.tgz"), ("integrity", "sha512-ZmFrZQ=="), ("link", True),
])
def test_npm_assets_validate_origin_integrity_and_links(bootstrap, field, value):
    assets, hashes, release = runtime_assets()
    files = bootstrap.decode_assets({"assets": assets, "hashes": hashes, "release_id": release})
    bootstrap.check_package_lock(files)
    lock = json.loads(files["package-lock.json"])
    lock["packages"]["node_modules/wechat-acp"][field] = value
    files["package-lock.json"] = json.dumps(lock).encode()
    with pytest.raises(bootstrap.RuntimeFailure, match="npm_integrity_failed"):
        bootstrap.check_package_lock(files)


@pytest.mark.parametrize("error_code", [
    b"UNABLE_TO_GET_ISSUER_CERT_LOCALLY",
    b"UNABLE_TO_VERIFY_LEAF_SIGNATURE",
    b"SELF_SIGNED_CERT_IN_CHAIN",
])
def test_npm_certificate_chain_errors_are_classified_as_registry_failures(bootstrap, error_code):
    output = b"npm error code " + error_code + b"\nnpm error request failed"
    assert bootstrap.npm_failure(output) == "npm_registry_failed"


@pytest.mark.parametrize("file_mode,dir_mode,owner,valid", [
    (stat.S_IFREG | 0o644, stat.S_IFDIR | 0o755, 0, True),
    (stat.S_IFREG | 0o666, stat.S_IFDIR | 0o755, 0, False),
    (stat.S_IFREG | 0o600, stat.S_IFDIR | 0o755, 0, True),
    (stat.S_IFLNK | 0o777, stat.S_IFDIR | 0o755, 0, False),
    (stat.S_IFREG | 0o644, stat.S_IFDIR | 0o777, 0, False),
    (stat.S_IFREG | 0o644, stat.S_IFDIR | 0o755, 123, False),
])
def test_extra_ca_requires_root_owned_nonwritable_path(
    bootstrap, monkeypatch, file_mode, dir_mode, owner, valid,
):
    class FakePath:
        def __init__(self, value):
            self.value = value
            self.parents = [SimpleNamespace(lstat=lambda: SimpleNamespace(st_uid=0, st_mode=dir_mode))]

        def is_absolute(self):
            return self.value.startswith("/")

        def lstat(self):
            return SimpleNamespace(st_uid=owner, st_mode=file_mode)

    monkeypatch.setattr(bootstrap, "Path", FakePath)
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "/etc/test-ca.pem")
    if valid:
        assert bootstrap.node_ca_environment() == ["NODE_EXTRA_CA_CERTS=/etc/test-ca.pem"]
    else:
        with pytest.raises(bootstrap.RuntimeFailure, match="npm_registry_failed"):
            bootstrap.node_ca_environment()
    monkeypatch.delenv("NODE_EXTRA_CA_CERTS")
    assert bootstrap.node_ca_environment() == []


@pytest.mark.parametrize("with_ca", [False, True])
def test_launcher_preserves_trusted_node_ca_for_copilot(monkeypatch, tmp_path, with_ca):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"auth_profile": {"home": "/root", "path": "/usr/bin", "cli": "/usr/bin/copilot"}}))
    monkeypatch.setattr(sys, "argv", ["launcher.py", str(manifest)])
    if with_ca:
        monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "/etc/test-ca.pem")
    else:
        monkeypatch.delenv("NODE_EXTRA_CA_CERTS", raising=False)
    calls = []
    monkeypatch.setattr(os, "execve", lambda *args: calls.append(args))
    runpy.run_path(str(ASSETS / "launcher.py"))
    assert len(calls) == 1
    assert calls[0][2].get("NODE_EXTRA_CA_CERTS") == ("/etc/test-ca.pem" if with_ca else None)


def test_locked_release_passes_bridge_probe_without_restart_recovery(bootstrap):
    release = os.environ.get("WECHAT_TEST_RELEASE_DIR")
    if not release:
        pytest.skip("Requires the isolated npm release from the pinned lock.")
    result = subprocess.run([shutil.which("node") or "node", "--input-type=module", "-e", bootstrap.PACKAGE_PROBE],
                            cwd=release, capture_output=True, text=True, timeout=15,
                            env={**os.environ, "WECHAT_ACP_TELEMETRY": "0"})
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("with_ca", [False, True])
def test_installer_environment_loads_with_real_npm(bootstrap, monkeypatch, tmp_path, with_ca):
    node = shutil.which("node")
    npm = shutil.which("npm")
    if not node or not npm:
        pytest.skip("Node and npm are required for the installer environment regression.")
    npm_cli = Path(npm).resolve().parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if not npm_cli.is_file():
        npm_cli = Path(npm).resolve()
    monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(LOCK_EX=2, flock=lambda *args: None))
    monkeypatch.setattr(bootstrap.os, "O_NOFOLLOW", getattr(os, "O_NOFOLLOW", 0), raising=False)
    monkeypatch.setattr(bootstrap.os, "chown", lambda *args, **kwargs: None, raising=False)
    monkeypatch.setattr(bootstrap, "RELEASES", tmp_path / "releases")
    monkeypatch.setattr(bootstrap, "directory", lambda path: path.mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(bootstrap, "TOOL_PATH", str(Path(node).parent) + os.pathsep + os.defpath)
    monkeypatch.setattr(bootstrap, "tool_path", lambda name: node if name == "node" else str(npm_cli))
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("")
    monkeypatch.setattr(bootstrap, "trusted_node_extra_ca", lambda: str(ca_file) if with_ca else None)
    platform_env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
    command = bootstrap.command
    monkeypatch.setattr(bootstrap, "command", lambda args, *, env: command(args, env={**platform_env, **env}))
    if os.name == "nt":
        rmtree = shutil.rmtree

        def remove_staging(path):
            for file in path.rglob("*"):
                if file.is_file():
                    file.chmod(0o600)
            rmtree(path)

        monkeypatch.setattr(bootstrap.shutil, "rmtree", remove_staging)
    calls = []

    def install_command(args, cwd, env, uid, gid, **kwargs):
        assert uid == 0 and gid == 0
        assert env["HOME"] == "/root"
        assert "npm_config_userconfig" not in env and "npm_config_globalconfig" not in env
        env = {**platform_env, **env}
        assert env.get("NODE_EXTRA_CA_CERTS") == (str(ca_file) if with_ca else None)
        result = subprocess.run(
            args[:2] + ["config", "get", "userconfig", "globalconfig"],
            cwd=cwd, env=env, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        config = dict(line.split("=", 1) for line in result.stdout.splitlines())
        assert config["userconfig"] != config["globalconfig"]
        project = tmp_path / "empty-project"
        project.mkdir()
        (project / "package.json").write_text('{"name":"installer-regression","version":"1.0.0"}')
        (project / "package-lock.json").write_text(json.dumps({
            "name": "installer-regression", "version": "1.0.0", "lockfileVersion": 3,
            "packages": {"": {"name": "installer-regression", "version": "1.0.0"}},
        }))
        result = subprocess.run(args + ["--offline"], cwd=project, env=env,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        calls.append(args)
        raise bootstrap.RuntimeFailure("synthetic_stop_after_npm")

    monkeypatch.setattr(bootstrap, "install_command", install_command)
    assets, hashes, release = runtime_assets()
    payload = {"assets": assets, "hashes": hashes, "release_id": release}
    with pytest.raises(bootstrap.RuntimeFailure, match="synthetic_stop_after_npm"):
        bootstrap.install(payload, bootstrap.RELEASES / release, bootstrap.decode_assets(payload))
    assert len(calls) == 1
    assert not list(bootstrap.RELEASES.glob(".npm-*"))


@pytest.mark.parametrize("result,has_token,expected", [
    ("exit-code", False, True), ("success", False, False), ("signal", False, False), ("exit-code", True, False),
])
def test_timeout_requires_proven_exit_and_no_token(bootstrap, tmp_path, monkeypatch, result, has_token, expected):
    storage = tmp_path / "storage"
    storage.mkdir(mode=0o700)
    if has_token:
        (storage / "token.json").write_text("{", encoding="utf-8")
    original_lstat = Path.lstat

    def filesystem(path):
        info = original_lstat(path)
        if path == storage:
            return SimpleNamespace(st_mode=0o40700, st_uid=0)
        return info

    monkeypatch.setattr(Path, "lstat", filesystem)
    monkeypatch.setattr(bootstrap, "command", lambda args:
                        f"ActiveState=failed\nResult={result}\nExecMainCode=1\nExecMainStatus=1\nMainPID=0")
    assert bootstrap.timeout_proven(tmp_path, "synthetic.service", VERIFIED_TIMEOUT) is expected


def test_workspace_requires_same_registered_directory_and_owner(bootstrap, tmp_path, monkeypatch):
    root = tmp_path / "sandbox"
    state = tmp_path / "state"
    root.mkdir()
    monkeypatch.setattr(bootstrap, "ROOT", state)
    monkeypatch.setattr(bootstrap, "SANDBOX_ROOT", root)
    monkeypatch.setattr(bootstrap, "directory", lambda path: path.mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(bootstrap, "read_json", lambda path: json.loads(path.read_bytes()))
    monkeypatch.setattr(bootstrap.os, "O_NOFOLLOW", getattr(bootstrap.os, "O_NOFOLLOW", 0), raising=False)
    monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(flock=lambda *_: None, LOCK_EX=1))
    original_lstat = Path.lstat

    def filesystem(path):
        info = original_lstat(path)
        if path.parent == root and path.is_dir():
            return SimpleNamespace(st_mode=0o40700, st_uid=0, st_dev=info.st_dev, st_ino=info.st_ino)
        return info

    # Use a real filesystem for inode and directory collision checks, with synthetic POSIX modes.
    monkeypatch.setattr(Path, "lstat", filesystem)
    payload = {"resource_id": "resource", "runtime_instance": "runtime", "instance_name": "Example"}
    (root / "example").mkdir()
    with pytest.raises(bootstrap.RuntimeFailure, match="work_directory_conflict"):
        bootstrap.work_directory(payload, create=True)
    (root / "example").rmdir()
    work = bootstrap.work_directory(payload, create=True)
    assert work == root / "Example" and bootstrap.work_directory(payload) == work
    with pytest.raises(bootstrap.RuntimeFailure, match="work_directory_conflict"):
        bootstrap.work_directory({**payload, "runtime_instance": "another"}, create=True)
    work.rename(root / "original")
    work.mkdir()
    with pytest.raises(bootstrap.RuntimeFailure, match="work_directory_unknown"):
        bootstrap.work_directory(payload, create=True)
