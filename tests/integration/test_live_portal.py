import os
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from backend.database import require_current_schema
from backend.models import AuditEntry, SandboxRequest, SandboxResource, User


playwright = pytest.importorskip("playwright.sync_api")
PORTAL_URL = os.environ.get("LIVE_PORTAL_URL")
MYSQL_URL = os.environ.get("MYSQL_TEST_DATABASE_URL")
TEST_JWT_SECRET = os.environ.get("LIVE_TEST_JWT_SECRET")
pytestmark = pytest.mark.skipif(
    not (PORTAL_URL and MYSQL_URL and TEST_JWT_SECRET),
    reason="Set LIVE_PORTAL_URL, MYSQL_TEST_DATABASE_URL and LIVE_TEST_JWT_SECRET for the live local test.",
)


def test_browser_api_and_mysql_request_approval():
    assert PORTAL_URL is not None and MYSQL_URL is not None and TEST_JWT_SECRET is not None
    jwt_secret = TEST_JWT_SECRET
    url = make_url(MYSQL_URL)
    if not url.database or not url.database.startswith("sandbox_test_"):
        pytest.fail("The live portal test requires a dedicated sandbox_test_ database.")
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    require_current_schema(engine, attempts=1)
    token = uuid4().hex[:12]
    owner_id = None
    admin_id = None
    try:
        with Session(engine, expire_on_commit=False) as db:
            owner = User(github_id=uuid4().int % (2**62), login=f"test{token}", copilot_authorized=True)
            admin = User(
                github_id=uuid4().int % (2**62), login=f"admin{token}",
                admin_binding_login="local-test-admin",
            )
            db.add_all([owner, admin])
            db.commit()
            owner_id, admin_id = owner.id, admin.id

        def signed_cookie(user_id):
            now = datetime.now(timezone.utc)
            return jwt.encode({
                "sub": str(user_id), "csrf": "synthetic-csrf", "version": 0,
                "iat": now, "exp": now + timedelta(minutes=5),
            }, jwt_secret, algorithm="HS256")

        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True)
            owner_context = browser.new_context()
            owner_context.add_cookies([{
                "name": "sandbox_session", "value": signed_cookie(owner_id),
                "url": PORTAL_URL, "httpOnly": True, "sameSite": "Lax",
            }])
            owner_page = owner_context.new_page()
            owner_page.goto(PORTAL_URL)
            owner_page.wait_for_load_state("networkidle")
            owner_page.get_by_placeholder("描述你计划如何使用此环境").fill("Live local test")
            owner_page.get_by_role("button", name="提交申请").click()
            playwright.expect(owner_page.get_by_text("Live local test", exact=True)).to_be_visible()
            playwright.expect(owner_page.get_by_text("待审批", exact=True)).to_be_visible()

            admin_context = browser.new_context()
            admin_context.add_cookies([{
                "name": "sandbox_session", "value": signed_cookie(admin_id),
                "url": PORTAL_URL, "httpOnly": True, "sameSite": "Lax",
            }])
            admin_page = admin_context.new_page()
            admin_page.goto(PORTAL_URL)
            admin_page.wait_for_load_state("networkidle")
            admin_page.get_by_role("button", name="审批队列").click()
            row = admin_page.get_by_role("row").filter(has_text="Live local test")
            row.get_by_role("button", name=re.compile(r"^审\s*批$")).click()
            admin_page.get_by_role("button", name=re.compile(r"^确\s*认$")).click()
            playwright.expect(row.get_by_text("已批准", exact=True)).to_be_visible()
            playwright.expect(row.get_by_text("排队中", exact=True)).to_be_visible()
            browser.close()

        with Session(engine) as db:
            request = db.scalar(select(SandboxRequest).where(SandboxRequest.user_id == owner_id))
            assert request is not None and request.status == "approved"
            resource = db.scalar(select(SandboxResource).where(SandboxResource.request_id == request.id))
            assert resource is not None
            assert resource.azure_sandbox_id is None and resource.readiness_status != "ready"
    finally:
        if owner_id is not None:
            with Session(engine) as db:
                request_ids = list(db.scalars(select(SandboxRequest.id).where(SandboxRequest.user_id == owner_id)))
                if request_ids:
                    db.execute(delete(AuditEntry).where(AuditEntry.request_id.in_(request_ids)))
                    db.execute(delete(SandboxResource).where(SandboxResource.request_id.in_(request_ids)))
                    db.execute(delete(SandboxRequest).where(SandboxRequest.id.in_(request_ids)))
                db.execute(delete(User).where(User.id.in_([owner_id, admin_id])))
                db.commit()
        engine.dispose()
