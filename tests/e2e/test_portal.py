import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from mock_query import resource, select

import pytest

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

BASE_URL = os.environ.get("PORTAL_E2E_URL")
pytestmark = pytest.mark.skipif(not BASE_URL, reason="Set PORTAL_E2E_URL to run browser tests.")


@pytest.fixture
def portal(page):
    state = {
        "user": {
            "login": "tester", "github_user_id": 1, "is_admin": True,
            "copilot_authorized": False, "activation_available": False, "csrf": "test-csrf",
        },
        "requests": [
            {"id": 1, "owner": "tester", "owner_user_id": 1, "sandbox_type": "copilot", "purpose": "Test", "status": "pending", "environment_name": None},
            {"id": 2, "owner": "other", "owner_user_id": 2, "sandbox_type": "copilot", "purpose": "Review", "status": "pending", "environment_name": None},
            {"id": 3, "owner": "tester", "owner_user_id": 1, "sandbox_type": "copilot", "purpose": "Delivered", "status": "approved",
             "resource_id": "resource-1", "sandbox_creation_status": "created", "delivery_status": "completed"},
        ],
        "resources": [resource(3, **{
            "id": "resource-1", "request_id": 3, "owner": "tester",
            "environment_name": "tester-env-sandbox", "provisioning_status": "completed",
            "lifecycle_status": "running", "readiness_status": "manual_verification_required",
            "operation_type": None, "failed_operation_type": None, "can_refresh_status": True,
        })],
        "calls": [],
        "reads": [],
        "unknown": [],
        "activation": {
            "device_auth_status": "not_started", "identity_status": "not_verified",
            "provisioning_status": "awaiting_activation", "operation_type": None,
            "operation_stage": None, "can_activate": True, "can_cancel": False,
        },
    }

    def handle(route):
        request = route.request
        path = urlsplit(request.url).path
        method = request.method
        query = parse_qs(urlsplit(request.url).query)
        if method == "GET":
            state["reads"].append((path, query))
        if method != "GET":
            assert request.headers.get("x-csrf-token") == "test-csrf"
            state["calls"].append((method, path, request.post_data_json))
        if path == "/api/v1/me":
            route.fulfill(json=state["user"])
        elif path == "/api/v1/requests":
            if method == "POST":
                route.fulfill(status=201, json={"id": 3, "status": "pending"})
            else:
                route.fulfill(json=[row for row in state["requests"] if row["owner"] == "tester"],
                              content_type="application/json")
        elif path == "/api/v1/admin/requests":
            for row in state["requests"]:
                related = next((r for r in state["resources"] if r["request_id"] == row["id"]), None)
                if related:
                    row.update(resource_id=related["id"], delivery_status=related["provisioning_status"],
                               sandbox_creation_status="created" if (related.get("azure_sandbox_id") or "").strip() else "unknown")
            rows, total = select(state["requests"], query, "requests")
            route.fulfill(json=rows, content_type="application/json",
                          headers={"X-Total-Count": str(total), "Cache-Control": "no-store"})
        elif path in ("/api/v1/resources", "/api/v1/admin/resources"):
            if "/admin/" in path:
                rows, total = select(state["resources"], query, "resources")
                route.fulfill(json=rows, content_type="application/json",
                              headers={"X-Total-Count": str(total), "Cache-Control": "no-store"})
            else:
                route.fulfill(json=state["resources"])
        elif path == "/api/v1/admin/applicants":
            route.fulfill(json=[{"id": 1, "login": "tester", "github_user_id": 1},
                                {"id": 2, "login": "other", "github_user_id": 2}],
                          headers={"X-Total-Count": "2", "Cache-Control": "no-store"})
        elif method == "GET" and path.startswith("/api/v1/resources/") and not path.endswith("/activation"):
            item = next((r for r in state["resources"] if path.endswith("/" + r["id"])), None)
            assert item is not None, path
            route.fulfill(json=item)
        elif path == "/api/v1/admin/audit-events":
            route.fulfill(json=[{
                "id": 1, "actor": "tester", "action": "approve", "target_type": "request",
                "target_id": "2", "reason": "", "created_at": "2026-01-01T00:00:00Z",
            }])
        elif path.endswith("/activation/cancel"):
            state["activation"].update(
                device_auth_status="cancelled", provisioning_status="failed",
                operation_type=None, operation_stage="failed", can_activate=True, can_cancel=False,
                last_error_code="device_authorization_cancelled",
            )
            state["activation"].pop("user_code", None)
            route.fulfill(json=state["activation"], status=202)
        elif path.endswith("/activation"):
            if method == "POST":
                if state["user"].get("pat_activation_available"):
                    state["activation"].update(
                        device_auth_status="pat_pending", provisioning_status="initializing",
                        operation_type="activate", operation_stage="pat_credential_check", can_cancel=False,
                    )
                else:
                    state["activation"].update(
                        device_auth_status="awaiting_user", provisioning_status="initializing",
                        operation_type="activate", operation_stage="device_poll", can_cancel=True,
                        user_code="TEST-1234", verification_uri="https://github.com/login/device",
                        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
                    )
                state["resources"][0].update(provisioning_status="initializing", operation_type="activate")
                state["resources"][0].update(operation_stage=state["activation"]["operation_stage"],
                                             operation_id="activation-operation",
                                             device_auth_status=state["activation"]["device_auth_status"])
                route.fulfill(json=state["resources"][0], status=202)
            else:
                if state["activation"]["provisioning_status"] == "completed":
                    state["resources"][0].update(
                        provisioning_status="completed", device_auth_status=state["activation"]["device_auth_status"],
                        operation_type=None, operation_stage=None, lifecycle_status="running",
                        readiness_status="manual_verification_required")
                route.fulfill(json=state["activation"])
        elif path.endswith("/withdraw"):
            state["requests"][0]["status"] = "withdrawn"
            route.fulfill(json=state["requests"][0])
        elif path.endswith("/environment-name-suggestion"):
            route.fulfill(json={"environment_name": "other_SandBox_Env"})
        elif path.endswith("/decision"):
            state["requests"][1].update(status="approved", delivery_status="awaiting_activation",
                                        resource_id="resource-2", sandbox_creation_status="not_created")
            state["resources"].append(resource(2, id="resource-2", owner="other", owner_user_id=2,
                                               azure_sandbox_id=None, provisioning_status="awaiting_activation"))
            route.fulfill(json=state["requests"][1])
        elif path.endswith("/readiness-confirmation"):
            state["resources"][0]["readiness_status"] = "ready"
            route.fulfill(json=state["resources"][0])
        elif path.endswith("/stop"):
            state["resources"][0].update(lifecycle_status="stopped", readiness_status="not_checked")
            route.fulfill(json=state["resources"][0], status=202)
        elif path.endswith("/resume"):
            state["resources"][0].update(lifecycle_status="running", readiness_status="manual_verification_required")
            route.fulfill(json=state["resources"][0], status=202)
        elif path.endswith("/refresh"):
            state["resources"][0].update(lifecycle_status="stopped", readiness_status="not_checked",
                                         operation_id="refresh-operation", operation_type=None, operation_stage=None)
            route.fulfill(json=state["resources"][0], status=202)
        elif path.endswith("/reconcile-create"):
            state["resources"][0]["operation_type"] = "reconcile_create"
            route.fulfill(json=state["resources"][0], status=202)
        elif path == "/api/v1/admin/resources/resource-1" and method == "DELETE":
            state["resources"][0].update(lifecycle_status="deleted", readiness_status="not_ready")
            route.fulfill(json=state["resources"][0], status=202)
        else:
            state["unknown"].append((method, path))
            route.fulfill(status=404, json={"error": "not_found"})

    page.route("**/api/**", handle)
    page.goto(BASE_URL)
    page.wait_for_load_state("networkidle")
    yield state
    assert not state["unknown"], state["unknown"]


def test_request_without_prior_authorization_withdrawal_and_admin_review(page, portal):
    expect(page.get_by_text("批准不会创建 Sandbox", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="提交申请")).to_be_enabled()
    page.get_by_role("button", name=re.compile(r"^撤\s*回$")).click()
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
    expect(page.get_by_text("已撤回", exact=True)).to_be_visible()
    page.get_by_role("button", name="审批队列").click()
    page.get_by_role("button", name=re.compile(r"^审\s*批$")).click()
    expect(page.get_by_label("环境名称")).to_have_value("other_SandBox_Env")
    page.get_by_label("环境名称").fill("Edited_SandBox_Env")
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
    expect(page.locator("tr[data-row-key='2']")).to_have_count(0)
    page.locator(".sidebar").get_by_role("button", name="全部申请").click()
    expect(page.locator("tr[data-row-key='2']").get_by_text("已批准", exact=True)).to_be_visible()
    assert any(path.endswith("/withdraw") for _, path, _ in portal["calls"])
    assert any(path.endswith("/decision") and body["decision"] == "approve" and
               body["environment_name"] == "Edited_SandBox_Env" for _, path, body in portal["calls"])
    page.get_by_role("button", name="审计记录").click()
    expect(page.get_by_text("approve", exact=True)).to_be_visible()


def test_approval_only_allows_request_without_copilot_authorization(page, portal):
    portal["user"]["approval_only"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    expect(page.get_by_text("批准不会创建 Sandbox", exact=False)).to_be_visible()
    page.get_by_label("申请用途").fill("Test approval only")
    page.get_by_role("button", name="提交申请").click()
    assert any(path == "/api/v1/requests" and body["purpose"] == "Test approval only"
               for _, path, body in portal["calls"])


def prepare_activation(portal):
    portal["resources"][0].update(
        provisioning_status="awaiting_activation", lifecycle_status="unknown", readiness_status="not_ready",
        operation_type=None, device_auth_status="not_started", can_activate=True, can_refresh_status=False,
    )


def test_activation_explains_why_azure_is_unavailable(page, portal):
    prepare_activation(portal)
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    expect(page.get_by_text("请全程使用同一个 GitHub 账号")).to_be_visible()
    expect(page.get_by_text("网站申请账号为 tester", exact=False)).to_be_visible()
    expect(page.get_by_text("平台暂不自动验证", exact=False)).to_be_visible()
    expect(page.get_by_text("目前不会创建 Sandbox", exact=False)).to_be_visible()
    page.get_by_role("checkbox").check()
    expect(page.get_by_role("button", name="开始激活")).to_be_disabled()
    assert not any(path.endswith("/activation") for _, path, _ in portal["calls"])


def test_simulated_device_activation_displays_only_trusted_one_time_code(page, portal):
    prepare_activation(portal)
    portal["user"]["activation_available"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    expect(page.get_by_role("button", name="开始激活")).to_be_disabled()
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="开始激活").click()
    expect(page.get_by_text("TEST-1234", exact=True)).to_be_visible()
    link = page.get_by_role("link", name="打开 GitHub 设备授权页面")
    expect(link).to_have_attribute("href", "https://github.com/login/device")
    assert any(path.endswith("/activation") and body == {"confirmed": True} for _, path, body in portal["calls"])
    assert "TEST-1234" not in page.url
    assert page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)").find("TEST-1234") == -1

    portal["activation"].update(
        device_auth_status="authorized", provisioning_status="completed",
        operation_type=None, operation_stage=None, can_activate=False, can_cancel=False,
    )
    portal["activation"].pop("user_code", None)
    completion = page.locator(".activation-panel > .ant-alert")
    expect(completion.get_by_text("host 已初始化", exact=False)).to_be_visible(timeout=5000)
    expect(page.get_by_text("已授权；身份未验证")).to_be_visible()
    expect(page.get_by_text("TEST-1234", exact=True)).to_have_count(0)


def test_pat_activation_requires_confirmation_and_does_not_store_token_in_browser(page, portal):
    prepare_activation(portal)
    portal["user"]["pat_activation_available"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    expect(page.get_by_text("PAT 激活已开放测试", exact=False)).to_be_visible()
    expect(page.get_by_text("真实 Copilot 授权和 host 初始化尚不可用", exact=False)).to_have_count(0)
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    pat_input = page.get_by_label("具有 Copilot 权限的细粒度 GitHub PAT")
    pat_input.fill("github_pat_test_secret")
    expect(page.get_by_role("button", name="开始激活")).to_be_disabled()
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="开始激活").click()
    expect(page.get_by_text("正在配置 PAT 凭据")).to_be_visible()
    assert any(path.endswith("/activation") and body == {
        "confirmed": True, "pat": "github_pat_test_secret",
    } for _, path, body in portal["calls"])
    assert "github_pat_test_secret" not in page.url
    assert "github_pat_test_secret" not in page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
    expect(page.get_by_text("TEST-1234", exact=True)).to_have_count(0)


def test_pat_retry_reuses_credential_and_displays_safe_http_status(page, portal):
    prepare_activation(portal)
    portal["user"]["pat_activation_available"] = True
    portal["activation"].update(
        device_auth_status="pat_ready", provisioning_status="failed",
        pat_credential_reusable=True, last_error_code="azure_create_http_400_preset_source_conflict",
    )
    page.reload()
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    expect(page.get_by_text("Azure Sandbox 创建失败（HTTP 400）。")).to_be_visible()
    expect(page.get_by_text("Azure 错误提及预设模板与来源存在冲突。", exact=False)).to_be_visible()
    expect(page.get_by_text("重试将使用已有 Azure 凭据", exact=False)).to_be_visible()
    expect(page.get_by_label("具有 Copilot 权限的细粒度 GitHub PAT")).to_have_count(0)
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="开始激活").click()
    assert any(path.endswith("/activation") and body == {"confirmed": True} for _, path, body in portal["calls"])


def test_invalid_device_verification_address_is_never_linked(page, portal):
    prepare_activation(portal)
    portal["activation"].update(
        device_auth_status="awaiting_user", operation_type="activate", operation_stage="device_poll",
        user_code="TEST-1234", verification_uri="https://github.com.evil.test/login/device",
        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    )
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    expect(page.get_by_text("验证码或验证地址无效", exact=False)).to_be_visible()
    expect(page.get_by_role("link", name="打开 GitHub 设备授权页面")).to_have_count(0)
    expect(page.get_by_text("TEST-1234", exact=True)).to_have_count(0)


def test_cancel_device_authorization_warns_about_retained_sandbox(page, portal):
    prepare_activation(portal)
    portal["user"]["activation_available"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="开始激活").click()
    expect(page.get_by_text("TEST-1234", exact=True)).to_be_visible()
    page.get_by_role("button", name="取消激活").click()
    expect(page.get_by_text("已创建的 Sandbox 会保留", exact=False)).to_be_visible()
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
    expect(page.get_by_text("TEST-1234", exact=True)).to_have_count(0)
    expect(page.get_by_text("设备授权已取消", exact=False)).to_be_visible()
    assert any(path.endswith("/activation/cancel") for _, path, _ in portal["calls"])


def test_resource_connection_lifecycle_and_delete_confirmation(page, portal):
    portal["user"]["copilot_authorized"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="我的 Sandbox").click()
    expect(page.get_by_text("待人工验证", exact=True)).to_be_visible()
    page.locator("button.ant-table-row-expand-icon").click()
    expect(page.get_by_text("实际连接需单独验证", exact=False)).to_be_visible()
    page.get_by_role("button", name="确认已连接").click()
    expect(page.get_by_text("仅在已使用支持的 Copilot 客户端成功连接", exact=False)).to_be_visible()
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
    expect(page.get_by_text("已确认", exact=True)).to_be_visible()
    page.get_by_role("button", name=re.compile(r"^停\s*止$")).click()
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
    expect(page.get_by_text("已停止", exact=True)).to_be_visible()
    page.get_by_role("button", name=re.compile(r"^恢\s*复$")).click()
    expect(page.get_by_text("待人工验证", exact=True)).to_be_visible()

    page.get_by_role("button", name="全部 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^删\s*除$")).click()
    expect(page.get_by_text("可能被永久删除", exact=False)).to_be_visible()
    assert not any(method == "DELETE" for method, _, _ in portal["calls"])
    page.get_by_role("button", name=re.compile(r"^删\s*除$")).last.click()
    expect(page.get_by_text("已删除（历史记录）", exact=True)).to_be_visible()
    assert any(method == "DELETE" and body["confirmed"] is True for method, _, body in portal["calls"])


def test_stopping_remains_available_when_authorization_is_revoked(page, portal):
    portal["resources"][0].update(provisioning_status="awaiting_reauthorization", readiness_status="not_ready")
    page.get_by_role("button", name="我的 Sandbox").click()
    expect(page.get_by_text("需要重新授权", exact=True)).to_be_visible()
    page.get_by_role("button", name=re.compile(r"^停\s*止$")).click()
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
    expect(page.get_by_text("已停止", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"^恢\s*复$"))).to_have_count(0)


def test_admin_reconciliation_requires_evidence_confirmation(page, portal):
    portal["resources"][0].update(
        provisioning_status="needs_reconciliation", lifecycle_status="unknown", readiness_status="not_ready",
        failed_operation_type="create", operation_id="original-create", azure_sandbox_id=None,
    )
    page.locator(".sidebar").get_by_role("button", name="全部申请").click()
    page.locator("tr[data-row-key='3']").get_by_role("button", name="资源详情").click()
    page.get_by_role("button", name="核对创建结果").click()
    expect(page.get_by_text("标签仅用于关联", exact=False)).to_be_visible()
    page.get_by_label("现有 Azure Sandbox ID").fill("candidate-sandbox")
    page.get_by_role("button", name="核验并关联").click()
    expect(page.get_by_text("请确认已完成独立核实。")).to_be_visible()
    assert not any(path.endswith("/reconcile-create") for _, path, _ in portal["calls"])
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="核验并关联").click()
    expect(page.get_by_text("核对创建结果", exact=True).first).to_be_visible()
    assert any(
        path.endswith("/reconcile-create")
        and body["confirmed"] is True
        and body["azure_sandbox_id"] == "candidate-sandbox"
        for _, path, body in portal["calls"]
    )


def test_owner_can_refresh_an_automatically_stopped_sandbox(page, portal):
    portal["user"]["copilot_authorized"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name="刷新状态").click()
    expect(page.get_by_text("已停止", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"^恢\s*复$"))).to_be_visible()
    assert any(path.endswith("/refresh") for _, path, _ in portal["calls"])
    assert not any(path.endswith("/resume") for _, path, _ in portal["calls"])


def test_language_switch_updates_visible_text_and_document_language(page, portal):
    page.locator("button.language").first.click()
    expect(page.get_by_role("button", name="My requests")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    page.locator("button.language").first.click()
    expect(page.get_by_role("button", name="我的申请")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "zh")
