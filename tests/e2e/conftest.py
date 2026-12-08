import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

EVIDENCE = Path(os.environ.get(
    "PORTAL_E2E_EVIDENCE",
    "docs/evidence/sandbox-operation-feedback/20261126-test-independent-1255/web-01"))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    setattr(item, "report_" + call.when, outcome.get_result())


@pytest.fixture
def page(request):
    from playwright.sync_api import sync_playwright
    base = urlsplit(os.environ["PORTAL_E2E_URL"])
    assert (
        base.scheme == "http" and base.port and base.netloc == f"127.0.0.1:{base.port}"
        and base.path in ("", "/") and not base.query and not base.fragment
    ), "Only an explicit loopback origin of an owned isolated server is authorized"
    origin = (base.scheme, base.netloc)
    folder = EVIDENCE / re.sub(r"[^a-zA-Z0-9_.-]+", "_", request.node.nodeid)
    folder.mkdir(parents=True, exist_ok=False)
    events = {"console": [], "page_errors": [], "blocked": [], "unmocked_api": []}
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1600, "height": 1100},
                                      service_workers="block")
        context.tracing.start(screenshots=True, snapshots=True, sources=True)

        def fence(route):
            url = urlsplit(route.request.url)
            if (url.scheme, url.netloc) != origin:
                events["blocked"].append(route.request.url)
                route.abort("blockedbyclient")
            elif url.path.startswith("/api/"):
                events["unmocked_api"].append(route.request.url)
                route.fulfill(status=404, json={"error": "unmocked_api_refused"})
            else:
                route.continue_()

        context.route("**/*", fence)
        tab = context.new_page()
        tab.on("console", lambda event: events["console"].append({"type": event.type, "text": event.text}))
        tab.on("pageerror", lambda error: events["page_errors"].append(str(error)))
        yield tab
        try:
            tab.screenshot(path=str(folder / "final.png"), full_page=True)
            (folder / "final-dom.html").write_text(tab.content(), encoding="utf-8")
            (folder / "browser.json").write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            context.tracing.stop(path=str(folder / "trace.zip"))
            context.close()
            browser.close()
        assert not events["unmocked_api"], events["unmocked_api"]
        assert not events["page_errors"], events["page_errors"]
