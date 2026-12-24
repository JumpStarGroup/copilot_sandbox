"""Read-only rehearsal of the daily ACA test release before a formal Release is published.

Audience: the Infra team (release maintainers with read access to the target Azure
environment). It needs a local `az login` that can read the ACA apps, Entra and Log
Analytics. App team developers do not need Azure access and should not run this tool;
see docs/development/aca-release-runbook.md section 4.

Loads the trusted release logic from --trusted-dir (a checkout of exactly --trusted-sha), then:
1. checks the GitHub/Entra trust chain for that SHA and the candidate commit;
2. checks the static contract between that release logic and the candidate commit;
3. runs the trusted logic's own pre-write gates against the live ACA target with the local
   Azure CLI user, stopping before the first write (the `reserved` checkpoint).

Only GET requests and Log Analytics queries are sent; any other request is blocked and fails
the rehearsal. A pass is evidence, not a guarantee: approval, OIDC token exchange, image
builds, migration Job receipts and rollout are only exercised by the real Release run.
"""

import argparse
import ast
import base64
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

REQUIRED_MIGRATION_ACTIONS = {"inspect", "drain", "fence", "upgrade", "reopen"}
DOCKERFILES = ("backend/Dockerfile", "frontend/Dockerfile.aca")
CI_JOBS = ("Backend checks", "Web build")
STATIC_MARKERS = (
    ("backend/aca_release_gate.py", "ACA_RELEASE_GATE_REQUIRED"),
    ("backend/aca_readiness.py", "/readyz"),
    ("backend/aca_readiness.py", "8081"),
    ("backend/app.py", "/api/health"),
    ("backend/cloud_release.py", "ACA_RELEASE "),
)


def migration_actions(source):
    """Return the `action` choices declared by backend/cloud_release.py."""
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument"
                and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value == "action"):
            for keyword in node.keywords:
                if keyword.arg == "choices":
                    return set(ast.literal_eval(keyword.value))
    return set()


def caller_pins(source, workflow):
    """Return every SHA that the caller workflow pins for the trusted workflow."""
    return re.findall(rf"uses:\s*{re.escape(workflow)}@([0-9a-f]{{40}})\s*$", source, re.M)


def cutover_suggestion(deployed_head, candidate_head):
    """Suggest the Release-notes cutover lines from the Alembic heads of the two commits."""
    if deployed_head == candidate_head:
        return ["Mode: rolling", f"Schema: {candidate_head} -> {candidate_head}"]
    return ["Mode: maintenance", f"Schema: {deployed_head} -> {candidate_head}",
            "Window: <UTC start>Z to <UTC end>Z   (confirmed with the environment owner)"]


def alembic_head(repo, sha):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    archive = subprocess.run(["git", "-C", repo, "archive", "--format=tar", sha, "--", "migrations", "alembic.ini"],
                             capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory(prefix="aca-rehearsal-schema-") as temporary:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            tar.extractall(temporary, filter="data")
        config = Config(str(Path(temporary, "alembic.ini")))
        config.set_main_option("script_location", str(Path(temporary, "migrations")))
        heads = ScriptDirectory.from_config(config).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"expected one Alembic head at {sha[:7]}, found {heads}")
    return heads[0]


class Rehearsal:
    def __init__(self):
        self.rows = []

    def record(self, status, name, detail=""):
        self.rows.append((status, name, detail))
        print(f"[{status}] {name}" + (f" - {detail}" if detail else ""), flush=True)

    def check(self, name, func):
        try:
            detail = func()
        except Exception as error:  # noqa: BLE001 - every failure is reported, none is retried
            self.record("FAIL", name, f"{type(error).__name__}: {error}")
            return False
        self.record("PASS", name, detail or "")
        return True

    @property
    def failed(self):
        return any(status == "FAIL" for status, _, _ in self.rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--trusted-dir", required=True, help="checkout of the trusted release logic")
    parser.add_argument("--trusted-sha", required=True, help="full SHA the caller pins (and Entra trusts)")
    parser.add_argument("--candidate-sha", help="candidate commit; defaults to the protected main head")
    parser.add_argument("--next-tag", required=True, help="the Release tag you intend to publish, e.g. v0.1.14")
    parser.add_argument("--resource-group", default="rg-sandbox-sea")
    parser.add_argument("--app-prefix", default="ca-sandbox-")
    parser.add_argument("--job", default="job-sandbox-first-migration")
    parser.add_argument("--entra-app", default="github-aca-test-bootstrap")
    args = parser.parse_args()

    trusted_dir = Path(args.trusted_dir).resolve()
    head = subprocess.run(["git", "-C", str(trusted_dir), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    if head != args.trusted_sha:
        raise SystemExit(f"--trusted-dir is at {head}, not --trusted-sha {args.trusted_sha}; check it out first.")
    sys.path.insert(0, str(trusted_dir / "scripts" / "azure"))
    import aca_release as release  # noqa: E402
    import release_gate as gate  # noqa: E402

    counts = Counter()
    real_exchange = gate.exchange

    def guarded_exchange(url, *, method="GET", payload=None, **kwargs):
        parts = urlsplit(url)
        kind = gate.endpoint_kind(parts)
        if method == "GET" or (method == "POST" and parts.netloc == "api.loganalytics.azure.com"
                               and parts.path.endswith("/query")):
            counts[f"{method}:{kind}"] += 1
            return real_exchange(url, method=method, payload=payload, **kwargs)
        counts[f"BLOCKED:{method}:{kind}"] += 1
        raise gate.ReleaseError(f"rehearsal_write_blocked:{method}:{kind}")

    real_executable = release.executable

    def executable(command, **kwargs):
        if os.name == "nt" and command and command[0] == "az":
            result = subprocess.run(subprocess.list2cmdline(command), shell=True, capture_output=True,
                                    timeout=kwargs.get("timeout", 90), check=False)
            if result.returncode:
                raise gate.ReleaseError(f"az_failed_{result.returncode}")
            return result.stdout
        return real_executable(command, **kwargs)

    gate.exchange = release.exchange = guarded_exchange
    release.executable = executable
    release.login = lambda *_, **__: None

    def az(*command):
        result = subprocess.run(["az", *command, "-o", "json", "--only-show-errors"], capture_output=True,
                                text=True, check=True, shell=os.name == "nt")
        return json.loads(result.stdout)

    os.environ["GH_TOKEN"] = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True,
                                            check=True).stdout.strip()
    os.environ["GITHUB_STEP_SUMMARY"] = str(Path(tempfile.mkdtemp(prefix="aca-rehearsal-")) / "summary.md")
    os.environ["TRUSTED_WORKFLOW_SHA"] = args.trusted_sha

    report = Rehearsal()
    repo = gate.github("")
    main_branch = gate.github("/branches/main")
    candidate_sha = args.candidate_sha or main_branch["commit"]["sha"]
    print(f"trusted={args.trusted_sha}\ncandidate={candidate_sha}\nnext_tag={args.next_tag}\n", flush=True)

    def on_protected_main(sha):
        def check():
            if main_branch["protected"] is not True or not gate.ancestor(sha, main_branch["commit"]["sha"]):
                raise gate.ReleaseError("not_on_protected_main")
        return check

    def main_ci(sha):
        def check():
            runs = gate.github("/actions/workflows/aca-release-ci.yml/runs?"
                               f"head_sha={sha}&event=push&branch=main&per_page=1")["workflow_runs"]
            if not runs or runs[0]["conclusion"] != "success":
                raise gate.ReleaseError("main_push_ci_missing_or_not_successful")
            jobs = gate.github(f"/actions/runs/{runs[0]['id']}/attempts/{runs[0]['run_attempt']}/jobs?per_page=100")
            for name in CI_JOBS:
                if [job["conclusion"] for job in jobs["jobs"] if job["name"] == name] != ["success"]:
                    raise gate.ReleaseError(f"ci_job_not_successful:{name}")
            return f"run {runs[0]['id']}"
        return check

    # 1. Trust chain: caller pin == Entra subject == trusted SHA on protected main.
    subject = (f"repo:{repo['owner']['login']}@{repo['owner']['id']}/{repo['name']}@{repo['id']}"
               f":environment:{gate.ENVIRONMENT}:event_name:release:job_workflow_ref:{gate.WORKFLOW}@{args.trusted_sha}")
    report.check("trusted SHA is on protected main", on_protected_main(args.trusted_sha))
    report.check("trusted SHA has successful main push CI", main_ci(args.trusted_sha))

    def caller_pin():
        source = gate.github(f"/contents/.github/workflows/aca-release.yml?ref={candidate_sha}")
        pins = caller_pins(base64.b64decode(source["content"]).decode(), gate.WORKFLOW)
        if pins != [args.trusted_sha]:
            raise gate.ReleaseError(f"caller_at_candidate_pins_{pins}")
        return "caller at the candidate commit pins the trusted SHA"
    report.check("caller pin", caller_pin)

    def entra_subject():
        apps = az("ad", "app", "list", "--display-name", args.entra_app)
        if len(apps) != 1:
            raise gate.ReleaseError("entra_app_not_unique")
        credentials = az("ad", "app", "federated-credential", "list", "--id", apps[0]["id"])
        match = [c for c in credentials if c["subject"] == subject]
        if (len(match) != 1 or match[0]["issuer"] != "https://token.actions.githubusercontent.com"
                or match[0]["audiences"] != ["api://AzureADTokenExchange"]):
            raise gate.ReleaseError("entra_federated_credential_missing_for_trusted_sha")
        return f"credential `{match[0]['name']}`"
    report.check("Entra federated credential", entra_subject)

    def github_secret():
        secret = gate.github(f"/environments/{gate.ENVIRONMENT}/secrets/ACA_RELEASE_OIDC_SUBJECT")
        return f"value unreadable by design; updated {secret['updated_at']} - confirm it was set to the subject above"
    report.check("GitHub Environment subject secret (metadata only)", github_secret)

    def environment_protection():
        environment = gate.github(f"/environments/{gate.ENVIRONMENT}")
        reviewers = [r for r in environment["protection_rules"] if r["type"] == "required_reviewers"]
        policies = gate.github(f"/environments/{gate.ENVIRONMENT}/deployment-branch-policies?per_page=100")
        if (len(reviewers) != 1 or reviewers[0]["prevent_self_review"] is not True
                or environment.get("can_admins_bypass") is not False
                or [(p["type"], p["name"]) for p in policies["branch_policies"]] != [("tag", "v*")]):
            raise gate.ReleaseError("environment_protection_missing")
        return ", ".join(r["reviewer"]["login"] for r in reviewers[0]["reviewers"])
    report.check("aca-test protection rules", environment_protection)

    # 2. Candidate commit and its contract with the trusted logic.
    report.check("candidate is on protected main", on_protected_main(candidate_sha))
    report.check("candidate has successful main push CI", main_ci(candidate_sha))

    repo_root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                               check=True).stdout.strip()
    if subprocess.run(["git", "-C", repo_root, "cat-file", "-e", f"{candidate_sha}^{{commit}}"]).returncode:
        subprocess.run(["git", "-C", repo_root, "fetch", "--quiet", "origin", "main"], check=True)
    worktree = Path(tempfile.mkdtemp(prefix="aca-rehearsal-candidate-")) / "candidate"
    subprocess.run(["git", "-C", repo_root, "worktree", "add", "--detach", "--quiet", str(worktree), candidate_sha],
                   check=True)
    apps = {name: az("containerapp", "show", "-g", args.resource_group, "-n", f"{args.app_prefix}{name}")
            for name in release.APPS}
    try:
        report.check("build context accepted by trusted logic",
                     lambda: f"{len(release.archive_manifest(str(worktree), candidate_sha))} entries")
        def dockerfiles():
            missing = [file for file in DOCKERFILES if not Path(worktree, file).is_file()]
            if missing:
                raise gate.ReleaseError(f"missing_{missing}")
        report.check("Dockerfiles present", dockerfiles)

        def migration_cli():
            actions = migration_actions(Path(worktree, "backend/cloud_release.py").read_text(encoding="utf-8"))
            if not REQUIRED_MIGRATION_ACTIONS <= actions:
                raise gate.ReleaseError(f"missing_actions_{sorted(REQUIRED_MIGRATION_ACTIONS - actions)}")
            return ",".join(sorted(actions))
        report.check("migration CLI actions", migration_cli)

        def entrypoints():
            found = []
            for name in ("api", "worker", "keepalive"):
                command = apps[name]["properties"]["template"]["containers"][0].get("command") or []
                if command[:2] != ["python", "-m"] or len(command) != 3:
                    raise gate.ReleaseError(f"{name}_unexpected_command_{command}")
                module = Path(worktree, *command[2].split(".")).with_suffix(".py")
                if not module.is_file():
                    raise gate.ReleaseError(f"{name}_entrypoint_missing_{command[2]}")
                found.append(f"{name}={command[2]}")
            return " ".join(found)
        report.check("App entrypoints exist in candidate", entrypoints)

        def markers():
            for file, marker in STATIC_MARKERS:
                if marker not in Path(worktree, file).read_text(encoding="utf-8"):
                    raise gate.ReleaseError(f"missing_{marker}_in_{file}")
        report.check("gate/readiness/health markers", markers)
    finally:
        subprocess.run(["git", "-C", repo_root, "worktree", "remove", "--force", str(worktree)], check=False)

    # 3. Pre-write gates of the trusted logic against the live target.
    workspace = az("monitor", "log-analytics", "workspace", "list", "-g", args.resource_group)
    servers = az("mysql", "flexible-server", "list", "-g", args.resource_group)
    registries = az("acr", "list", "-g", args.resource_group)
    entra = az("ad", "app", "list", "--display-name", args.entra_app)
    environment_id = gate.github(f"/environments/{gate.ENVIRONMENT}")["id"]
    os.environ.update({
        "ACA_RELEASE_GITHUB_ENVIRONMENT_ID": str(environment_id),
        "ACA_RELEASE_AZURE_CLIENT_ID": entra[0]["appId"],
        "ACA_RELEASE_AZURE_TENANT_ID": az("account", "show")["tenantId"],
        "ACA_RELEASE_OIDC_SUBJECT": subject,
        "ACA_RELEASE_ACA_ENVIRONMENT_ID": apps["web"]["properties"]["managedEnvironmentId"],
        "ACA_RELEASE_REGISTRY_ID": registries[0]["id"],
        "ACA_RELEASE_MIGRATION_JOB_ID": az("containerapp", "job", "show", "-g", args.resource_group,
                                           "-n", args.job)["id"],
        "ACA_RELEASE_LOG_WORKSPACE_ID": workspace[0]["customerId"],
        "ACA_RELEASE_MYSQL_HOST": servers[0]["fullyQualifiedDomainName"],
        **{f"ACA_RELEASE_{name.upper()}_ID": apps[name]["id"] for name in release.APPS},
    })
    target = release.Azure(release.release_target_from_environment())
    state = {}

    def checkpoint():
        state["cp"] = cp = target.checkpoint()
        decision = cp.decision(release.Candidate(args.next_tag, candidate_sha, "0"), "0", "1")
        if decision != "new":
            raise gate.ReleaseError(f"unexpected_decision_{decision}")
        return f"{cp.stage} {cp.selected.tag} at {cp.selected.sha[:7]}"

    def schema():
        deployed = alembic_head(repo_root, state["cp"].selected.sha)
        candidate = alembic_head(repo_root, candidate_sha)
        state["cutover"] = cutover_suggestion(deployed, candidate)
        return f"deployed commit head {deployed}; candidate head {candidate}"

    def baseline():
        _, host = release.registry(target)
        cp = state["cp"]
        release.ready_baseline(target, host, cp.verified_baseline() if cp.stage == "verified" else None)
        return "four Apps ready on verified digests; keepalive switches consistent; homepage and /api/health ok"

    def job_template():
        target.job_template()

    for name, func in (("release checkpoint accepts the next tag", checkpoint),
                       ("Alembic heads", schema),
                       ("migration Job template is safe", job_template),
                       ("migration Job idle", target.assert_job_idle),
                       ("live baseline (stops before first write)", baseline)):
        if not report.check(name, func):
            break

    print(f"\nrequests={dict(sorted(counts.items()))}")
    if "cutover" in state:
        print("\nSuggested `## Migration and downtime` lines:\n  " + "\n  ".join(state["cutover"]))
    print(f"\nresult={'FAIL' if report.failed else 'PASS'}")
    sys.exit(1 if report.failed else 0)


if __name__ == "__main__":
    main()
