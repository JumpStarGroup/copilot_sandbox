"""Original operation-feedback boundaries, retained separately from core regression."""
import re

from playwright.sync_api import expect

from test_portal import portal, prepare_activation


def test_pat_submission_clear_close_navigate_reopen_tracks_without_replay(page, portal):
    prepare_activation(portal)
    portal["user"]["pat_activation_available"] = True
    page.reload()
    page.wait_for_load_state("networkidle")
    page.locator(".sidebar").get_by_role("button", name="我的 Sandbox").click()
    page.get_by_role("button", name=re.compile(r"^激\s*活$")).click()
    pat = page.get_by_label("具有 Copilot 权限的细粒度 GitHub PAT")
    pat.fill("synthetic_pat_not_a_real_secret")
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="开始激活").click()
    expect(page.locator(".activation-panel").get_by_text("正在检查 PAT 凭据状态。", exact=True)).to_be_visible()
    # Accepted processing removes the input entirely; no rendered PAT is retained.
    expect(pat).to_have_count(0)
    expect(page.get_by_text("synthetic_pat_not_a_real_secret", exact=True)).to_have_count(0)
    assert page.evaluate("JSON.stringify(localStorage)+JSON.stringify(sessionStorage)").find(
        "synthetic_pat_not_a_real_secret") == -1
    expect(page.get_by_role("button", name="开始激活").and_(page.locator(":enabled"))).to_have_count(0)
    page.locator(".ant-modal-close").click()
    expect(page.locator(".activation-panel")).to_have_count(0)
    page.locator(".sidebar").get_by_role("button", name="我的申请").click()
    expect(page.locator(".content tr[data-row-key='3']")).to_be_visible()
    page.locator(".sidebar").get_by_role("button", name="我的 Sandbox").click()
    expect(page.get_by_text("正在检查 PAT 凭据状态。", exact=True)).to_be_visible()
    # Viewing progress must be possible while POST submission remains prohibited (AC05).
    progress = page.get_by_role("button", name="查看激活进度", exact=True)
    expect(progress).to_be_enabled()
    progress.click()
    expect(page.get_by_text("正在检查 PAT 凭据状态。", exact=True).last).to_be_visible()
    expect(page.get_by_role("button", name="开始激活").and_(page.locator(":enabled"))).to_have_count(0)
    assert sum(path.endswith("/activation") for _, path, _ in portal["calls"]) == 1
    assert not any(path.endswith("/activation/cancel") for _, path, _ in portal["calls"])
