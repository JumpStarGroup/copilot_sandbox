"""GitHub evidence and public-safe I/O for the ACA release workflow."""

import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


REPO = "JumpStarGroup/copilot_sandbox"
API = f"https://api.github.com/repos/{REPO}"
WORKFLOW = f"{REPO}/.github/workflows/aca-release-trusted.yml"
ENVIRONMENT = "aca-test"
SHA = re.compile(r"[0-9a-f]{40}")
NUMBER = re.compile(r"[1-9][0-9]{0,19}")
ATTEMPT = re.compile(r"[1-9][0-9]{0,9}")
VERSION = re.compile(r"v(0|[1-9][0-9]{0,9})\.(0|[1-9][0-9]{0,9})\.(0|[1-9][0-9]{0,9})")
HEAD = re.compile(r"[a-zA-Z0-9_]{1,32}")


class ReleaseError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def exchange(url, *, token="", method="GET", payload=None, codes=(200,), headers=None, limit=4_194_304,
             retry_safe=False):
    request_headers = {"Accept": "application/json", "User-Agent": "aca-release"}
    if headers:
        request_headers.update(headers)
    if token:
        request_headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        request_headers["Content-Type"] = "application/json"
    parts = urlsplit(url)
    safe_log_query = (
        retry_safe and method == "POST" and parts.scheme == "https"
        and parts.netloc == "api.loganalytics.azure.com"
        and re.fullmatch(
            r"/v1/workspaces/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
            r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/query",
            parts.path,
        )
        and isinstance(payload, dict) and isinstance(payload.get("query"), str)
    )
    if retry_safe and not safe_log_query:
        raise ReleaseError("unsafe_retry_scope")
    attempts = 2 if method == "GET" or safe_log_query else 1
    for attempt in range(attempts):
        request = Request(url, data=None if payload is None else json.dumps(payload).encode(),
                          headers=request_headers, method=method)
        try:
            with build_opener(NoRedirect).open(request, timeout=30) as response:
                body = response.read(limit + 1)
                if len(body) > limit or response.status not in codes:
                    raise ReleaseError("unexpected_response")
                return response.status, response.headers, body
        except HTTPError as error:
            with error:
                if error.code in codes:
                    return error.code, error.headers, b""
                raise ReleaseError(f"http_{error.code}") from None
        except (URLError, OSError, TimeoutError, HTTPException) as error:
            if attempt + 1 < attempts:
                time.sleep(0.25)
                continue
            reason = getattr(error, "reason", error)
            cause = type(reason if isinstance(reason, BaseException) else error).__name__
            raise ReleaseError(
                f"request_outcome_unknown:{method}:{endpoint_kind(parts)}:{cause}:attempts={attempts}"
            ) from None


def endpoint_kind(parts):
    # Only a coarse endpoint class is reported; paths and hosts may identify private resources.
    host = (parts.hostname or "").lower()
    if host == "management.azure.com":
        return "arm"
    if host == "api.loganalytics.azure.com":
        return "logs"
    if host == "api.github.com":
        return "github"
    if host.endswith(".azurecontainerapps.io"):
        return "web"
    return "other"


def github(path):
    return json.loads(exchange(API + path, token=os.environ["GH_TOKEN"])[2])


def output(variable, text):
    with Path(os.environ[variable]).open("a", encoding="utf-8") as stream:
        stream.write(text + "\n")


def summary(text):
    output("GITHUB_STEP_SUMMARY", text)


@dataclass(frozen=True)
class Candidate:
    tag: str
    sha: str
    release_id: str

    @property
    def version(self):
        match = VERSION.fullmatch(self.tag)
        if not match:
            raise ReleaseError("invalid_release_version")
        return tuple(map(int, match.groups()))


@dataclass(frozen=True)
class Cutover:
    mode: str
    source: str
    target: str
    notes_hash: str
    window: tuple[datetime, datetime] | None

    def check_window(self, minimum_seconds=0):
        if self.window:
            now = datetime.now(timezone.utc)
            if not self.window[0] <= now < self.window[1]:
                raise ReleaseError("maintenance_window_not_open")
            if (self.window[1] - now).total_seconds() < minimum_seconds:
                raise ReleaseError("maintenance_window_budget_insufficient")


def cutover(notes):
    sections = {}
    for heading in ("Features", "Fixes", "Migration and downtime"):
        match = re.search(rf"^## {heading}[ \t]*\r?$\n(.*?)(?=^## |\Z)", notes, re.M | re.S)
        if not match or not match[1].strip():
            raise ReleaseError("release_notes_incomplete")
        sections[heading] = match[1]
    details = sections["Migration and downtime"]
    mode = re.findall(r"^Mode: (rolling|maintenance)\r?$", details, re.M)
    schema = re.findall(rf"^Schema: ({HEAD.pattern}) -> ({HEAD.pattern})\r?$", details, re.M)
    if len(mode) != 1 or len(schema) != 1:
        raise ReleaseError("cutover_details_missing")
    source, target = schema[0]
    window = None
    if mode[0] == "maintenance":
        stamp = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
        matches = re.findall(rf"^Window: ({stamp}) to ({stamp})\r?$", details, re.M)
        if len(matches) != 1:
            raise ReleaseError("maintenance_window_required")
        start, end = (datetime.fromisoformat(value) for value in matches[0])
        if start >= end:
            raise ReleaseError("invalid_maintenance_window")
        window = (start, end)
    elif source != target:
        raise ReleaseError("migration_requires_maintenance")
    return Cutover(mode[0], source, target, hashlib.sha256(notes.encode()).hexdigest(), window)


def run_identity():
    run, attempt = os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]
    if not NUMBER.fullmatch(run) or not ATTEMPT.fullmatch(attempt):
        raise ReleaseError("invalid_run_identity")
    return run, attempt


def ancestor(older, newer):
    if not SHA.fullmatch(older) or not SHA.fullmatch(newer):
        raise ReleaseError("invalid_commit_identity")
    if older == newer:
        return True
    comparison = github(f"/compare/{older}...{newer}?per_page=1")
    return (comparison["status"] == "ahead" and comparison["base_commit"]["sha"] == older
            and comparison["merge_base_commit"]["sha"] == older)


def candidate():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    release = event["release"]
    tag, sha, release_id = release["tag_name"], os.environ["GITHUB_SHA"], str(release["id"])
    result = Candidate(tag, sha, release_id)
    result.version
    if (os.environ["GITHUB_EVENT_NAME"] != "release" or event["action"] != "published"
            or event["repository"]["full_name"].casefold() != REPO.casefold()
            or os.environ["GITHUB_REF"] != f"refs/tags/{tag}" or not SHA.fullmatch(sha)
            or not NUMBER.fullmatch(release_id) or release["draft"] is not False or release["prerelease"] is not False):
        raise ReleaseError("not_a_formal_release")
    published = github(f"/releases/{release_id}")
    if (str(published["id"]) != release_id or published["tag_name"] != tag
            or published["draft"] is not False or published["prerelease"] is not False
            or published["immutable"] is not True or not published["published_at"]):
        raise ReleaseError("release_changed_or_mutable")
    plan = cutover(published["body"] or "")
    reference = github(f"/git/ref/tags/{quote(tag, safe='')}")["object"]
    for _ in range(8):
        if reference["type"] != "tag":
            break
        if not SHA.fullmatch(reference["sha"]):
            raise ReleaseError("invalid_tag_object")
        reference = github(f"/git/tags/{reference['sha']}")["object"]
    if reference["type"] != "commit" or reference["sha"] != sha:
        raise ReleaseError("tag_commit_mismatch")
    main = github("/branches/main")
    if main["protected"] is not True or not ancestor(sha, main["commit"]["sha"]):
        raise ReleaseError("candidate_not_on_protected_main")
    evidence = github(f"/actions/workflows/aca-release-ci.yml/runs?head_sha={sha}&event=push&branch=main&per_page=1")
    if not evidence["workflow_runs"]:
        raise ReleaseError("main_ci_missing")
    ci = evidence["workflow_runs"][0]
    ci_file, _, ci_ref = ci["path"].partition("@")
    ci_path = ".github/workflows/aca-release-ci.yml"
    if (ci_file.casefold() not in {ci_path, f"{REPO}/{ci_path}".casefold()} or ci_ref not in {"", "main", "refs/heads/main", sha}
            or ci["head_sha"] != sha
            or ci["head_branch"] != "main" or ci["event"] != "push" or ci["conclusion"] != "success"
            or not NUMBER.fullmatch(str(ci["id"])) or not ATTEMPT.fullmatch(str(ci["run_attempt"]))
            or ci["head_repository"]["full_name"].casefold() != REPO.casefold()):
        raise ReleaseError("main_ci_not_successful")
    jobs = github(f"/actions/runs/{ci['id']}/attempts/{ci['run_attempt']}/jobs?per_page=100")
    for name in ("Backend checks", "Web build"):
        if [job["conclusion"] for job in jobs["jobs"] if job["name"] == name] != ["success"]:
            raise ReleaseError("main_ci_job_not_successful")
    return result, plan


def approval(run, attempt, environment_id, *, maintenance, environment=ENVIRONMENT):
    if not NUMBER.fullmatch(environment_id):
        raise ReleaseError("environment_not_configured")
    if environment not in {ENVIRONMENT, "aca-test-bootstrap"}:
        raise ReleaseError("invalid_approval_environment")
    destination = github(f"/environments/{environment}")
    reviewers = [rule for rule in destination["protection_rules"] if rule["type"] == "required_reviewers"]
    if (str(destination["id"]) != environment_id or len(reviewers) != 1
            or destination.get("can_admins_bypass") is not False
            or reviewers[0]["prevent_self_review"] is not True or not reviewers[0]["reviewers"]
            or destination["deployment_branch_policy"] != {"protected_branches": False, "custom_branch_policies": True}):
        raise ReleaseError("environment_protection_missing")
    policies = github(f"/environments/{environment}/deployment-branch-policies?per_page=100")
    if policies["total_count"] != 1 or [(p["type"], p["name"]) for p in policies["branch_policies"]] != [("tag", "v*")]:
        raise ReleaseError("environment_tag_policy_missing")
    if any(reviewer["type"] != "User" for reviewer in reviewers[0]["reviewers"]):
        raise ReleaseError("named_environment_reviewers_required")
    allowed = {reviewer["reviewer"]["id"] for reviewer in reviewers[0]["reviewers"]}
    execution = github(f"/actions/runs/{run}/attempts/{attempt}")
    if str(execution["id"]) != run or str(execution["run_attempt"]) != attempt:
        raise ReleaseError("approval_execution_mismatch")
    excluded = {execution["actor"]["id"], execution["triggering_actor"]["id"]}
    reviews = github(f"/actions/runs/{run}/approvals")
    for review in reviews:
        if (review["state"] == "approved" and review["user"]["type"] == "User"
                and review["user"]["id"] in allowed - excluded
                and any(str(env["id"]) == environment_id for env in review["environments"])
                # GitHub's review history is run-scoped, not attempt-scoped.
                and (not maintenance and attempt == "1" or review["comment"] == f"approve {run}/{attempt}")):
            return
    raise ReleaseError("independent_approval_not_proven")


def main():
    try:
        selected, plan = candidate()
        summary(f"### Candidate for ACA test\n\n- Version: `{selected.tag}`\n- Commit: `{selected.sha}`\n"
                f"- Cutover: `{plan.mode}`; schema `{plan.source}` → `{plan.target}`\n"
                f"- [Release notes](https://github.com/{REPO}/releases/tag/{selected.tag})")
        if plan.window:
            start, end = plan.window
            summary(f"- Maintenance window: `{start.isoformat()}` to `{end.isoformat()}`.")
        run, attempt = run_identity()
        if plan.window or attempt != "1":
            summary(f"- If you've checked the cutover conditions, use the Environment review comment `approve {run}/{attempt}`.")
        output("GITHUB_OUTPUT", f"sha={selected.sha}")
        output("GITHUB_OUTPUT", f"notes={plan.notes_hash}")
    except ReleaseError as error:
        print(f"Candidate blocked: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        raise SystemExit("Candidate evidence is missing or malformed.") from None


if __name__ == "__main__":
    main()
