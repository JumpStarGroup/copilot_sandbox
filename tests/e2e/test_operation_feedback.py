"""Approved AC01–13 functional acceptance; all endpoints are synthetic mocks."""
from copy import deepcopy
import json
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from conftest import EVIDENCE
from mock_query import ORDERS, dataset, resource, select
from test_portal import portal, prepare_activation

ZH_APPROVAL = "批准不会创建 Sandbox；批准后，申请人在激活时再完成 SandBox 创建和Copilot 授权"
EN_APPROVAL = ("Approval does not create a Sandbox; after approval, the applicant completes "
               "Sandbox creation and Copilot authorization during activation.")
NAV = {"requests": "全部申请", "resources": "全部 Sandbox", "queue": "审批队列"}
LABELS = {"owner": "申请人", "status": "申请状态", "sandbox_type": "资源类型",
          "provisioning_status": "交付状态", "lifecycle_status": "运行状态", "readiness_status": "连接状态（人工确认）",
          "created_at": "平台记录创建时间"}
OPTIONS = {"sandbox_type": {"copilot": "Copilot Sandbox", "vscode": "VS Code Sandbox（仅预留查询）", "unknown": "未知／未识别"},
           "status": {"rejected": "已拒绝", "withdrawn": "已撤回", "unknown": "未知"},
           "provisioning_status": {"failed": "失败", "completed": "交付完成", "unknown": "未知"},
           "lifecycle_status": {"running": "运行中", "unknown": "未知"},
           "readiness_status": {"not_ready": "未就绪", "unknown": "未知"}}


def rows(page):
    return page.locator(".content tr[data-row-key]")


def row_ids(page):
    return rows(page).evaluate_all("(rows) => rows.map(row => row.dataset.rowKey)")


def confirm(page):
    page.get_by_role("button", name=re.compile(r"^确\s*认$")).last.click()


@pytest.fixture
def admin_portal(page, portal, request):
    applications, resources, candidates = dataset()
    portal.update(requests=applications, resources=resources)
    control = {"requests": applications, "resources": resources, "applicants": candidates,
               "reads": [], "writes": [], "faults": {}, "held": []}

    def handle(route):
        path = urlsplit(route.request.url).path
        query = parse_qs(urlsplit(route.request.url).query)
        method = route.request.method
        if method == "GET" and path.rsplit("/", 1)[-1] in ("requests", "resources", "applicants"):
            kind = path.rsplit("/", 1)[-1]
            control["reads"].append({"kind": kind, "query": query})
            result, total = select(control[kind], query, kind)
            fault = control["faults"].get(kind)
            if fault == "hold":
                control["held"].append((route, deepcopy(result), total, query))
                return
            if fault in (401, 403, 500):
                route.fulfill(status=fault, json={"error": "forbidden" if fault == 403 else "synthetic_failure"})
            elif fault == "nonarray":
                route.fulfill(json={"rows": result}, headers={"X-Total-Count": str(total)})
            elif fault == "html":
                route.fulfill(status=502, content_type="text/html", body="synthetic gateway failure")
            elif fault == "badjson":
                route.fulfill(content_type="application/json", body="{")
            else:
                header = {} if fault == "missing" else {"X-Total-Count": str(total if fault is None else fault)}
                route.fulfill(json=result, content_type="application/json",
                              headers={**header, "Cache-Control": "no-store"})
        elif path.endswith("/environment-name-suggestion"):
            route.fulfill(json={"environment_name": "Synthetic_SandBox_Env"})
        elif path.endswith("/decision"):
            assert route.request.headers.get("x-csrf-token") == "test-csrf"
            body = route.request.post_data_json
            id = int(path.split("/")[-2])
            control["writes"].append({"id": id, "body": body})
            item = next(row for row in control["requests"] if row["id"] == id)
            fault = control["faults"].get("decision")
            if fault == 409:
                item["status"] = "withdrawn"
                route.fulfill(status=409, json={"error": "conflict", "message": "Already handled"})
            elif fault == "unknown":
                route.abort("failed")
            else:
                item["status"] = "approved" if body["decision"] == "approve" else "rejected"
                if item["status"] == "approved":
                    item.update(resource_id=resource(id)["id"], delivery_status="awaiting_activation",
                                sandbox_creation_status="not_created")
                    control["resources"].append(resource(id, azure_sandbox_id=None,
                                                        provisioning_status="awaiting_activation"))
                route.fulfill(json=item)
        else:
            # This route never falls through to the network.
            control.setdefault("unhandled", []).append(path)
            route.fulfill(status=404, json={"error": "unmocked_admin_refused"})

    page.route("**/api/v1/admin/**", handle)
    yield control
    file = EVIDENCE / (re.sub(r"[^a-zA-Z0-9_.-]+", "_", request.node.nodeid) + "-mock.json")
    file.write_text(json.dumps({k: control[k] for k in ("reads", "writes", "faults")}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    assert not control.get("unhandled"), control.get("unhandled")


def navigate(page, kind):
    page.locator(".sidebar").get_by_role("button", name=NAV[kind]).click()


def await_ids(page, wanted):
    expect(rows(page)).to_have_count(len(wanted))
    expect(page.locator(".content tbody")).to_be_visible()
    expect(page.locator(".list-controls")).to_contain_text("共")
    assert row_ids(page) == [str(id) for id in wanted]


def release(control, index=0):
    route, result, total, query = control["held"].pop(index)
    route.fulfill(json=result, content_type="application/json",
                  headers={"X-Total-Count": str(total), "Cache-Control": "no-store"})


def enum_select(page, field, values):
    select_box = page.locator(f'.admin-query-panel .ant-select[aria-label="{LABELS[field]}"]')
    select_box.click()
    for value in values:
        page.locator(".ant-select-dropdown:visible").get_by_title(OPTIONS[field][value], exact=True).click()
    page.keyboard.press("Escape")


def expected_order(data, field, direction):
    # Separate oracle from mock select: tuple key, fixed unknown tail and deterministic ties.
    known = [r for r in data if field not in ORDERS or r[field] in ORDERS[field]]
    unknown = [r for r in data if r not in known]
    ties = lambda r: (r["created_at"], r["id"])
    known = sorted(known, key=ties, reverse=True)
    unknown = sorted(unknown, key=ties, reverse=True)
    if field == "owner":
        known.sort(key=lambda r: r["owner_user_id"])
        known.sort(key=lambda r: r["owner"].lower(), reverse=direction == "desc")
    else:
        known.sort(key=lambda r: ORDERS[field].index(r[field]) if field in ORDERS else r[field],
                   reverse=direction == "desc")
    return known + unknown


@pytest.mark.parametrize("pat,device", [(False, False), (False, True), (True, False), (True, True)])
def test_exact_bilingual_rendered_approval_and_environment_gates(page, portal, pat, device):
    portal["user"].update(pat_activation_available=pat, activation_available=device)
    page.reload()
    page.wait_for_load_state("networkidle")
    expect(page.locator(".auth-alert .ant-alert-message")).to_have_text(ZH_APPROVAL)
    expect(page.locator(".alert .ant-alert-message")).to_contain_text(
        "PAT 激活已开放测试" if pat else "已启用设备授权" if device else "当前环境未启用激活")
    page.locator("button.language").first.click()
    expect(page.locator(".auth-alert .ant-alert-message")).to_have_text(EN_APPROVAL)
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator(".alert .ant-alert-message")).to_contain_text(
        "PAT activation is enabled for testing" if pat else "Device authorization is enabled" if device else "Activation is disabled")
    page.screenshot(path=str(EVIDENCE / f"approval-en-{pat}-{device}.png"), full_page=True)
    page.locator("button.language").first.click()
    expect(page.locator(".auth-alert .ant-alert-message")).to_have_text(ZH_APPROVAL)
    page.screenshot(path=str(EVIDENCE / f"approval-zh-{pat}-{device}.png"), full_page=True)
    prepare_activation(portal)
    page.locator(".sidebar").get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    expect(page.get_by_role("button", name="开始激活")).to_be_disabled()
    page.get_by_role("checkbox").check()
    if pat:
        expect(page.get_by_role("button", name="开始激活")).to_be_disabled()
        page.get_by_label("具有 Copilot 权限的细粒度 GitHub PAT").fill("synthetic_pat_not_a_credential")
    if pat or device:
        expect(page.get_by_role("button", name="开始激活")).to_be_enabled()
    else:
        expect(page.get_by_role("button", name="开始激活")).to_be_disabled()
    assert not portal["calls"]


def test_pending_first_load_no_empty_flash_and_true_empty(page, admin_portal):
    c = admin_portal
    c["faults"]["requests"] = "hold"
    page.evaluate("""window.emptyFlashes = []; new MutationObserver(() => {
      if (document.body.innerText.includes('暂无待审批申请')) window.emptyFlashes.push('empty');
    }).observe(document.body, {subtree:true,childList:true});""")
    navigate(page, "queue")
    expect(page.get_by_text("正在读取记录…", exact=True)).to_be_visible()
    expect(page.get_by_text("暂无待审批申请。", exact=True)).to_have_count(0)
    assert c["reads"][-1]["query"]["status"] == ["pending"]
    release(c)
    await_ids(page, [46])
    expect(page.get_by_role("columnheader", name="审批状态", exact=True)).to_be_visible()
    expect(page.get_by_role("columnheader", name=re.compile("资源类型"))).to_be_visible()
    assert page.evaluate("window.emptyFlashes") == []
    c["requests"][45]["status"] = "withdrawn"
    c["faults"].pop("requests")
    navigate(page, "requests")
    navigate(page, "queue")
    expect(page.get_by_text("暂无待审批申请。", exact=True)).to_be_visible()


@pytest.mark.parametrize("fault", ["missing", "-1", "NaN", "1.2", "9007199254740992", "0", "nonarray", "html", "badjson", 500])
def test_admin_failed_or_invalid_total_is_not_empty(page, admin_portal, fault):
    admin_portal["faults"]["requests"] = fault
    navigate(page, "requests")
    expect(page.get_by_text("管理员记录读取失败。", exact=True)).to_be_visible()
    expect(page.get_by_text("暂无申请。", exact=True)).to_have_count(0)
    expect(page.get_by_text("无匹配记录。", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="下一页", exact=True)).to_be_disabled()
    admin_portal["faults"].clear()
    page.get_by_role("button", name="重新读取状态", exact=True).click()
    expect(rows(page)).to_have_count(20)
    expect(page.get_by_text("管理员记录读取失败。", exact=True)).to_have_count(0)


@pytest.mark.parametrize("kind,field", [
    ("requests", "owner"), ("requests", "status"), ("requests", "sandbox_type"), ("requests", "created_at"),
    ("resources", "owner"), ("resources", "sandbox_type"), ("resources", "provisioning_status"),
    ("resources", "lifecycle_status"), ("resources", "readiness_status"), ("resources", "created_at"),
])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_global_three_page_sort_and_server_total(page, admin_portal, kind, field, direction):
    c = admin_portal
    navigate(page, kind)
    expect(rows(page)).to_have_count(20)
    header = page.get_by_role("columnheader", name=re.compile("^" + re.escape(LABELS[field])))
    header.click()
    if direction == "desc":
        expect(page.locator(".content th.ant-table-column-sort")).to_have_count(1)
        header.click()
    data = c[kind] if kind == "requests" else [r for r in c[kind] if (r.get("azure_sandbox_id") or "").strip()]
    wanted = expected_order(data, field, direction)
    collected = []
    for offset in (0, 20, 40):
        await_ids(page, [r["id"] for r in wanted[offset:offset + 20]])
        collected.extend(row_ids(page))
        query = [r for r in c["reads"] if r["kind"] == kind][-1]["query"]
        assert query["sort_by"] == [field] and query["sort_order"] == [direction]
        assert query["offset"] == [str(offset)] and query["limit"] == ["20"]
        if kind == "resources":
            assert query["created_only"] == ["true"]
        expect(page.locator(".list-controls")).to_contain_text(str(len(wanted)))
        if offset < 40:
            page.get_by_role("button", name="下一页", exact=True).click()
    assert collected == [str(r["id"]) for r in wanted]
    assert set(collected) == {str(r["id"]) for r in wanted}
    expect(page.get_by_role("button", name="下一页", exact=True)).to_be_disabled()


def test_exact_applicant_literal_lookup_or_and_cross_page_filters(page, admin_portal):
    c = admin_portal
    navigate(page, "resources")
    expect(rows(page)).to_have_count(20)
    reads_before = len([r for r in c["reads"] if r["kind"] == "resources"])
    page.get_by_role("textbox", name="输入申请人 login 查找").fill("tArGeT")
    expect(page.get_by_role("button", name="下一页候选", exact=True)).to_be_disabled()
    # Candidate readiness, then open the independently paged dropdown.
    select_box = page.locator('.ant-select[aria-label="选择精确申请人"]')
    select_box.click()
    expect(page.get_by_title("target · GitHub 2001", exact=True)).to_be_visible()
    assert len([r for r in c["reads"] if r["kind"] == "resources"]) == reads_before
    page.get_by_title("target · GitHub 2001", exact=True).click()
    await_ids(page, [r["id"] for r in sorted(c["resources"], key=lambda r: r["created_at"], reverse=True)
                     if r["owner_user_id"] == 101])
    enum_select(page, "provisioning_status", ["failed", "completed"])
    enum_select(page, "sandbox_type", ["copilot"])
    wanted = [r for r in c["resources"] if r["owner_user_id"] == 101 and r["sandbox_type"] == "copilot"
              and r["provisioning_status"] in ("failed", "completed")]
    wanted.sort(key=lambda r: r["created_at"], reverse=True)
    await_ids(page, [r["id"] for r in wanted])
    query = [r for r in c["reads"] if r["kind"] == "resources"][-1]["query"]
    assert query["owner_user_id"] == ["101"] and set(query["provisioning_status"]) == {"failed", "completed"}
    assert "q" not in query and len(wanted) == 2
    page.get_by_role("textbox", name="输入申请人 login 查找").fill("")
    expect(rows(page)).not_to_have_count(2)
    page.get_by_role("button", name="清除筛选", exact=True).first.click()
    page.get_by_role("textbox", name="输入申请人 login 查找").fill("_%")
    select_box.click()
    expect(page.get_by_title("literal_% · GitHub 2003", exact=True)).to_be_visible()
    expect(page.get_by_title("target · GitHub 2001", exact=True)).to_have_count(0)


@pytest.mark.parametrize("kind,field,value", [
    ("requests", "status", "rejected"), ("requests", "status", "withdrawn"), ("requests", "status", "unknown"),
    ("requests", "sandbox_type", "unknown"), ("resources", "sandbox_type", "unknown"),
    ("resources", "provisioning_status", "unknown"), ("resources", "lifecycle_status", "unknown"),
    ("resources", "readiness_status", "unknown"), ("resources", "lifecycle_status", "running"),
    ("resources", "sandbox_type", "vscode"), ("requests", "sandbox_type", "vscode"),
])
def test_each_axis_and_history_unknown_or_vscode_empty(page, admin_portal, kind, field, value):
    navigate(page, kind)
    expect(rows(page)).to_have_count(20)
    enum_select(page, field, [value])
    data = admin_portal[kind]
    wanted = [r for r in data if r[field] == value and (kind == "requests" or (r.get("azure_sandbox_id") or "").strip())]
    wanted.sort(key=lambda r: r["created_at"], reverse=True)
    if wanted:
        await_ids(page, [r["id"] for r in wanted])
        expect(rows(page).first).to_contain_text(OPTIONS[field][value])
    else:
        expect(page.get_by_text("无匹配记录。", exact=True)).to_be_visible()
        expect(page.locator(".list-controls")).to_contain_text("0")
    assert not admin_portal["writes"]


@pytest.mark.parametrize("decision", ["approve", "reject", "conflict", "unknown"])
def test_pending_decision_end_page_relocation_and_no_automatic_replay(page, admin_portal, decision):
    c = admin_portal
    c["requests"][:] = [{"id": i, "status": "pending", "sandbox_type": "copilot", "owner": "queue",
                        "owner_user_id": 1, "purpose": f"queue-{i}", "created_at": f"2026-11-01T00:{i:02}:00Z"}
                       for i in range(1, 22)]
    if decision == "conflict":
        c["faults"]["decision"] = 409
    if decision == "unknown":
        c["faults"]["decision"] = "unknown"
    navigate(page, "queue")
    expect(rows(page)).to_have_count(20)
    page.get_by_role("button", name="下一页", exact=True).click()
    await_ids(page, [1])
    page.get_by_role("button", name=re.compile(r"^审\s*批$")).click()
    expect(page.get_by_label("环境名称")).to_have_value("Synthetic_SandBox_Env")
    if decision == "reject":
        page.get_by_role("button", name=re.compile(r"^拒\s*绝$")).click()
        page.get_by_label("原因").fill("synthetic rejection")
    confirm(page)
    if decision == "unknown":
        await_ids(page, [1])
    else:
        await_ids(page, list(range(21, 1, -1)))
    assert len(c["writes"]) == 1 and c["writes"][0]["id"] == 1
    navigate(page, "requests")
    expect(rows(page)).to_have_count(20)
    assert len(c["writes"]) == 1
