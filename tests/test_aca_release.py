import base64
import hashlib
import io
import json
import tarfile
import zipfile
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect, text

from backend import cloud_release


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def release_modules(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "azure"))
    import aca_release
    import release_gate

    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.txt"))
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    return aca_release, release_gate


def notes(source="0004_pat_credential", target="0007_wechat_attempts", mode="maintenance"):
    return (f"## Features\nNew features\n## Fixes\nNone\n## Migration and downtime\n"
            f"Mode: {mode}\nSchema: {source} -> {target}\n"
            "Window: 2026-01-01T09:00:00Z to 2099-01-01T10:00:00Z\n")


def configure_release_environment(monkeypatch, target):
    values = {
        "ACA_RELEASE_GITHUB_ENVIRONMENT_ID": target["github_environment_id"],
        "ACA_RELEASE_AZURE_CLIENT_ID": target["client"],
        "ACA_RELEASE_AZURE_TENANT_ID": target["tenant"],
        "ACA_RELEASE_OIDC_SUBJECT": target["oidc_subject"],
        "ACA_RELEASE_ACA_ENVIRONMENT_ID": target["environment"],
        "ACA_RELEASE_REGISTRY_ID": target["registry"],
        "ACA_RELEASE_MIGRATION_JOB_ID": target["job"],
        "ACA_RELEASE_LOG_WORKSPACE_ID": target["log_workspace"],
        "ACA_RELEASE_API_ID": target["apps"]["api"],
        "ACA_RELEASE_WORKER_ID": target["apps"]["worker"],
        "ACA_RELEASE_KEEPALIVE_ID": target["apps"]["keepalive"],
        "ACA_RELEASE_WEB_ID": target["apps"]["web"],
        "ACA_RELEASE_MYSQL_HOST": target["mysql_host"],
    }
    for key, value in values.items():
        monkeypatch.setenv(key, str(value))


@pytest.mark.parametrize(("url", "method", "retry_safe", "payload"), (
    ("https://management.azure.com/subscriptions/example", "GET", False, None),
    ("https://api.loganalytics.azure.com/v1/workspaces/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/query",
     "POST", True, {"query": "print 1"}),
))
def test_exchange_retries_only_idempotent_read_requests(
        release_modules, monkeypatch, url, method, retry_safe, payload):
    from urllib.error import URLError

    _, gate = release_modules
    calls = []

    class Response:
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return b"{}"

    class Opener:
        def open(self, request, timeout):
            calls.append((request, timeout))
            if len(calls) == 1:
                raise URLError("temporary network failure")
            return Response()

    monkeypatch.setattr(gate, "build_opener", lambda *_args: Opener())
    monkeypatch.setattr(gate.time, "sleep", lambda _seconds: None)

    status, _, body = gate.exchange(
        url, method=method, payload=payload, retry_safe=retry_safe
    )

    assert status == 200 and body == b"{}"
    assert len(calls) == 2


def test_exchange_never_retries_job_start_after_unknown_outcome(release_modules, monkeypatch):
    from urllib.error import URLError

    _, gate = release_modules
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(request)
            raise URLError("temporary network failure")

    monkeypatch.setattr(gate, "build_opener", lambda *_args: Opener())
    monkeypatch.setattr(gate.time, "sleep", lambda _seconds: pytest.fail("unsafe retry"))

    with pytest.raises(
            gate.ReleaseError,
            match="^request_outcome_unknown:POST:arm:URLError:attempts=1$"):
        gate.exchange(
            "https://management.azure.com/subscriptions/example/jobs/job/start",
            method="POST",
            payload={},
        )

    assert len(calls) == 1


def test_exchange_reports_endpoint_class_for_truncated_read_without_resource_path(
        release_modules, monkeypatch):
    from http.client import IncompleteRead

    _, gate = release_modules

    class Opener:
        def open(self, request, timeout):
            raise IncompleteRead(b"partial")

    monkeypatch.setattr(gate, "build_opener", lambda *_args: Opener())
    monkeypatch.setattr(gate.time, "sleep", lambda _seconds: None)

    with pytest.raises(gate.ReleaseError) as error:
        gate.exchange(
            "https://api.loganalytics.azure.com/v1/workspaces/"
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/query",
            method="POST", payload={"query": "print 1"}, retry_safe=True,
        )

    assert str(error.value) == "request_outcome_unknown:POST:logs:IncompleteRead:attempts=2"
    assert "aaaaaaaa" not in str(error.value)


def test_exchange_rejects_retry_permission_for_mutating_requests(release_modules, monkeypatch):
    _, gate = release_modules
    monkeypatch.setattr(
        gate, "build_opener",
        lambda *_args: pytest.fail("request must be rejected before network access"),
    )

    with pytest.raises(gate.ReleaseError, match="^unsafe_retry_scope$"):
        gate.exchange(
            "https://management.azure.com/subscriptions/example/jobs/job/start",
            method="POST",
            payload={},
            retry_safe=True,
        )


@pytest.mark.parametrize(("caller_file", "trusted_file", "job", "extra", "mapping_count"), (
    ("aca-release.yml.example", "aca-release-trusted.yml", "publish", (), 3),
    ("aca-release-bootstrap.yml.example", "aca-bootstrap-trusted.yml", "recovery",
     ("ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID",), 3),
))
def test_callers_pass_environment_secret_names_to_protected_steps_and_unscoped_guard(
        release_modules, caller_file, trusted_file, job, extra, mapping_count):
    release, _ = release_modules
    workflows = ROOT / ".github" / "workflows"
    caller = (workflows / caller_file).read_text(encoding="utf-8")
    trusted = (workflows / trusted_file).read_text(encoding="utf-8")
    variable = "ACA_RELEASE_GITHUB_ENVIRONMENT_ID"
    names = set(release.RELEASE_CONFIG_KEYS.values()).union(extra) - {variable}

    caller_secrets = caller.partition("    secrets:\n")[2].partition("    permissions:\n")[0]
    assert set(caller_secrets.splitlines()) == {
        f"      {name}: ${{{{ secrets.{name} }}}}" for name in names
    }
    declarations = trusted.partition("    secrets:\n")[2].partition("\n\n")[0].splitlines()
    assert set(zip(declarations[::2], declarations[1::2], strict=True)) == {
        (f"      {name}:", "        required: true") for name in names
    }
    candidate_job, protected = trusted.split(f"\n  {job}:\n", 1)
    if job == "recovery":
        protected = protected.split("\n  continuation:\n", 1)[0]
    assert "\n    environment:" not in candidate_job
    entry = "aca_bootstrap" if extra else "aca_release"
    assert f"run: python3 trusted/scripts/azure/{entry}.py candidate" in candidate_job
    assert variable not in candidate_job
    assert protected.count(f"{variable}: ${{{{ vars.{variable} }}}}") == mapping_count - 1
    assert "ACA_RELEASE_TARGET:" not in trusted
    for name in names:
        expression = f"{name}: ${{{{ secrets.{name} }}}}"
        assert candidate_job.count(expression) == 1
        assert protected.count(expression) == mapping_count - 1


def test_caller_scope_rejects_each_non_environment_value(release_modules):
    release, _ = release_modules
    extra = ("ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID",)
    names = set(release.RELEASE_CONFIG_KEYS.values()).union(extra) - {"ACA_RELEASE_GITHUB_ENVIRONMENT_ID"}
    release.assert_no_caller_release_secrets({}, extra=extra)
    release.assert_no_caller_release_secrets({name: "" for name in names}, extra=extra)
    for name in names:
        with pytest.raises(release.ReleaseError, match=f"^caller_secret_not_environment_scoped_{name}$") as error:
            release.assert_no_caller_release_secrets({name: "synthetic-caller-value"}, extra=extra)
        assert "synthetic-caller-value" not in str(error.value)
    with pytest.raises(release.ReleaseError, match="caller_secret_not_environment_scoped"):
        release.assert_no_caller_release_secrets({"ACA_RELEASE_AZURE_CLIENT_ID": " "}, extra=extra)


def test_daily_candidate_blocks_workspace_secret_fallback_before_verifying_release(release_modules, monkeypatch):
    aca, _ = release_modules
    monkeypatch.setattr(aca.sys, "argv", ["aca_release.py", "candidate"])
    monkeypatch.setattr(aca, "verify_candidate", lambda: pytest.fail("Candidate must be blocked before release checks"))
    monkeypatch.setenv("ACA_RELEASE_LOG_WORKSPACE_ID", "synthetic-caller-value")
    with pytest.raises(SystemExit, match="caller_secret_not_environment_scoped_ACA_RELEASE_LOG_WORKSPACE_ID"):
        aca.main()


def test_bootstrap_candidate_rejects_caller_secret_before_release_check(bootstrap_module, monkeypatch):
    bootstrap = bootstrap_module
    monkeypatch.setenv("ACA_RELEASE_AZURE_CLIENT_ID", "synthetic-caller-value")
    monkeypatch.setattr("sys.argv", ["aca_bootstrap", "candidate"])
    monkeypatch.setattr(bootstrap, "check_candidate", lambda: pytest.fail("release check was reached"))
    with pytest.raises(SystemExit, match="caller_secret_not_environment_scoped_ACA_RELEASE_AZURE_CLIENT_ID"):
        bootstrap.main()


def test_bootstrap_evidence_failure_reports_phase_without_payload(bootstrap_module, monkeypatch, tmp_path):
    bootstrap = bootstrap_module
    monkeypatch.setattr("sys.argv", ["aca_bootstrap", "prepare"])

    def malformed():
        raise TypeError("synthetic-private-payload")

    monkeypatch.setattr(bootstrap, "check_candidate", malformed)
    with pytest.raises(SystemExit, match="candidate/TypeError") as error:
        bootstrap.main()
    summary = (tmp_path / "summary.txt").read_text(encoding="utf-8")
    assert "candidate/TypeError" in summary
    assert "synthetic-private-payload" not in str(error.value) + summary


@pytest.mark.parametrize(("tag", "marker", "changed", "allowed"), (
    ("v0.1.4", "Recovery: v0.1.3", False, True),
    ("v0.1.5", "Recovery: v0.1.3", False, True),
    ("v0.1.3", "Recovery: v0.1.3", False, False),
    ("v0.1.4", "", False, False),
    ("v0.1.4", "Recovery: v0.1.2", False, False),
    ("v0.1.4", "Recovery: v0.1.3\nRecovery: v0.1.3", False, False),
    ("v0.1.4", "Recovery: v0.1.3", True, False),
))
def test_bootstrap_recovery_release_is_bound_to_published_notes(
        bootstrap_module, monkeypatch, tmp_path, tag, marker, changed, allowed):
    bootstrap = bootstrap_module
    from release_gate import cutover
    body = notes(bootstrap.SOURCE, bootstrap.TARGET) + marker + "\n"
    plan = cutover(body + ("changed" if changed else ""))
    selected = bootstrap.release.Candidate(tag, "a" * 40, "21")
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"release": {"body": body}}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setattr(bootstrap, "candidate", lambda: (selected, plan))
    if allowed:
        assert bootstrap.check_candidate() == (selected, plan, "recovery")
    else:
        with pytest.raises(bootstrap.ReleaseError, match="not_the_approved_bootstrap_release|bootstrap_release_notes_changed"):
            bootstrap.check_candidate()


@pytest.mark.parametrize(("tag", "marker", "attestations", "allowed"), (
    ("v0.1.8", "Continuation: v0.1.7/50244236678/1",
     "DBA verification: evidence-123\nExternal writer isolation: evidence-456", True),
    ("v0.1.7", "Continuation: v0.1.7/50244236678/1",
     "DBA verification: evidence-123\nExternal writer isolation: evidence-456", False),
    ("v0.1.8", "Continuation: v0.1.6/50244236678/1",
     "DBA verification: evidence-123\nExternal writer isolation: evidence-456", False),
    ("v0.1.8", "Continuation: v0.1.7/50244236678/1",
     "DBA verification: REQUIRED\nExternal writer isolation: evidence-456", False),
    ("v0.1.8", "Continuation: v0.1.7/50244236678/1",
     "DBA verification: evidence-123", False),
    ("v0.1.8", "Continuation: v0.1.7/50244236678/1", "", False),
))
def test_bootstrap_continuation_release_requires_exact_incident_and_attestations(
        bootstrap_module, monkeypatch, tmp_path, tag, marker, attestations, allowed):
    bootstrap = bootstrap_module
    from release_gate import cutover
    body = notes(bootstrap.SOURCE, bootstrap.TARGET) + marker + "\n"
    if attestations:
        body += attestations + "\n"
    plan = cutover(body)
    selected = bootstrap.release.Candidate(tag, "a" * 40, "31")
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"release": {"body": body}}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setattr(bootstrap, "candidate", lambda: (selected, plan))
    if allowed:
        assert bootstrap.check_candidate() == (selected, plan, "continuation")
    else:
        with pytest.raises(bootstrap.ReleaseError,
                           match="not_the_approved_bootstrap_release|bootstrap_continuation_attestation_missing"):
            bootstrap.check_candidate()


@pytest.mark.parametrize("stage", ("start-api", "update-worker", "reopen", "verify", "verified"))
def test_continuation_checkpoint_is_canonical_and_bounded(bootstrap_module, stage):
    bootstrap = bootstrap_module
    checkpoint = bootstrap.ContinuationCheckpoint(
        stage, bootstrap.release.Candidate("v0.1.8", "a" * 40, "31"),
        "42", "1", "b" * 64, "c" * 64)
    encoded = checkpoint.encode()
    assert len(encoded) <= 256
    assert bootstrap.ContinuationCheckpoint.parse(encoded) == checkpoint
    with pytest.raises(bootstrap.ReleaseError, match="bootstrap_continuation_checkpoint_invalid"):
        bootstrap.ContinuationCheckpoint.parse(encoded.replace("|" + stage + "|", "|unknown|"))


@pytest.mark.parametrize(("scenario", "error"), (
    ("arm_revision_projection", None),
    ("app_cooldown_changed", "bootstrap_continuation_api_baseline_mismatch"),
    ("old_polling_changed", "bootstrap_continuation_api_baseline_mismatch"),
    ("new_suffix_changed", "bootstrap_continuation_api_configuration_mismatch"),
    ("new_storage_explicit_null", "bootstrap_continuation_api_configuration_mismatch"),
    ("new_environment_changed", "bootstrap_continuation_api_configuration_mismatch"),
    ("app_environment_changed", "bootstrap_continuation_api_configuration_mismatch"),
))
def test_continuation_verifies_api_revision_with_arm_projection(bootstrap_module, scenario, error):
    bootstrap = bootstrap_module
    release = bootstrap.release
    host = "test.azurecr.io"
    old_digest = "sha256:" + "a" * 64
    new_digest = "sha256:" + "b" * 64
    image = release.image_ref(host, "api", new_digest)
    old_template = {
        "revisionSuffix": "",
        "scale": {"minReplicas": 1, "maxReplicas": 1, "cooldownPeriod": 300, "pollingInterval": 30},
        "containers": [{"name": "api", "image": release.image_ref(host, "api", old_digest),
                        "resources": {"cpu": 0.5, "memory": "1Gi", "ephemeralStorage": "2Gi"},
                        "env": [{"name": "DATABASE_URL", "secretRef": "app-database-url"}]}],
    }
    record = {"identity": {"type": "UserAssigned"}, "properties": {
        "configuration": {"activeRevisionsMode": "Single"}, "template": old_template,
        "runningStatus": "Stopped", "latestRevisionName": bootstrap.FAILED_API_REVISION,
        "latestReadyRevisionName": bootstrap.FAILED_API_REVISION,
    }}
    document = {"fingerprints": {"api": bootstrap.configuration(record)}, "base": {"api": old_digest},
                "digests": {"backend": new_digest}}
    az = SimpleNamespace(registry_host=host, target={"mysql_host": "db.example.test"})
    az.configured_template = lambda *args: bootstrap.BootstrapAzure.configured_template(az, *args)
    az.legacy_app = lambda _: record
    az.stopped_legacy = lambda _: True
    app_template = az.configured_template("api", old_template, image, "r50244236678-a1", None)
    record["properties"]["template"] = app_template
    before, after = deepcopy(old_template), deepcopy(app_template)
    for revision in (before, after):
        revision["revisionSuffix"] = None
        revision["scale"].update(cooldownPeriod=None, pollingInterval=None)
        del revision["containers"][0]["resources"]["ephemeralStorage"]
    az.revisions = lambda _: [
        {"name": "ca-sandbox-api--legacy", "properties": {"template": before, "active": False}},
        {"name": bootstrap.FAILED_API_REVISION, "properties": {
            "template": after, "active": True, "provisioningState": "Provisioned",
            "healthState": "Healthy", "replicas": 0,
        }},
    ]
    if scenario == "app_cooldown_changed":
        app_template["scale"]["cooldownPeriod"] = 360
    elif scenario == "old_polling_changed":
        before["scale"]["pollingInterval"] = 60
    elif scenario == "new_suffix_changed":
        after["revisionSuffix"] = "different"
    elif scenario == "new_storage_explicit_null":
        after["containers"][0]["resources"]["ephemeralStorage"] = None
    elif scenario == "new_environment_changed":
        after["containers"][0]["env"][0]["secretRef"] = "other"
    elif scenario == "app_environment_changed":
        app_template["containers"][0]["env"][0]["secretRef"] = "other"

    if error:
        with pytest.raises(bootstrap.ReleaseError, match=f"^{error}$"):
            bootstrap.verify_failed_api_revision(az, document, None)
    else:
        assert bootstrap.verify_failed_api_revision(az, document, None) == (image, bootstrap.FAILED_API_REVISION)


@pytest.mark.parametrize(("scenario", "error"), (
    ("success", None), ("api_changed", "bootstrap_continuation_api_revision_changed"),
    ("inspect_unknown", "inspect_outcome_unknown"), ("worker_update_unknown", "configure_failed"),
    ("duplicate_after_inspect", "bootstrap_continuation_correlation_already_used"),
))
def test_continuation_starts_exact_api_then_updates_apps_and_never_replays_upgrade(
        bootstrap_module, release_modules, monkeypatch, scenario, error):
    bootstrap = bootstrap_module
    aca, _ = release_modules
    selected = aca.Candidate("v0.1.8", "a" * 40, "31")
    original = aca.Checkpoint(
        "inspect", aca.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"),
        bootstrap.ORIGINAL_RUN, "1", "1", manifest_digest="sha256:" + "b" * 64)
    recovery = aca.Checkpoint(
        "update-api", aca.Candidate("v0.1.7", bootstrap.FAILED_CANDIDATE_SHA, "21"),
        bootstrap.FAILED_RUN, "1", "1", manifest_digest=bootstrap.FAILED_ARTIFACT_DIGEST)
    plan = bootstrap.cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    backend_digest, web_digest = "sha256:" + "c" * 64, "sha256:" + "d" * 64
    backend = aca.image_ref("test.azurecr.io", "api", backend_digest)
    api_image = backend
    manifest_digest = "e" * 64
    evidence = {
        "original": original, "api_image": api_image, "api_revision": bootstrap.FAILED_API_REVISION,
        "backend": backend, "client_id": "keepalive-client", "original_execution": "/jobs/migration/executions/original",
        "failed_executions": ("/jobs/migration/executions/si4fhsr",
                              "/jobs/migration/executions/lqbrerq", "/jobs/migration/executions/6mlivhs"),
        "history_cutoff": "2026-12-01T00:00:00Z",
    }
    document = {"digests": {"backend": backend_digest, "web": web_digest}}
    monkeypatch.setenv("TRUSTED_ARTIFACT_ID", "45")
    monkeypatch.setenv("TRUSTED_ARTIFACT_DIGEST", manifest_digest)
    monkeypatch.setenv("TRUSTED_INSPECT_EXECUTION", "/jobs/migration/executions/inspect-fixed")
    monkeypatch.setattr(bootstrap, "continuation_source_evidence", lambda *args, **kwargs: evidence)
    monkeypatch.setattr(bootstrap, "read_continuation_manifest", lambda *args, **kwargs: document)
    verified_inspect = []

    def verify_inspect(*args):
        if scenario == "inspect_unknown":
            raise aca.ReleaseError("inspect_outcome_unknown")
        verified_inspect.append(True)

    monkeypatch.setattr(bootstrap, "verify_continuation_inspect", verify_inspect)
    api_revision = ((aca.image_ref("test.azurecr.io", "api", "sha256:" + "f" * 64))
                    if scenario == "api_changed" else api_image)
    monkeypatch.setattr(bootstrap, "verify_failed_api_revision",
                        lambda *args: (api_revision, bootstrap.FAILED_API_REVISION))
    monkeypatch.setattr(bootstrap, "check_original_app", lambda *args: None)
    authorization_budgets = []
    monkeypatch.setattr(bootstrap, "check_recovery_authorization",
                        lambda selected, plan, budget: authorization_budgets.append(budget))
    def check_history(*args, **kwargs):
        if scenario == "duplicate_after_inspect":
            raise aca.ReleaseError("bootstrap_continuation_correlation_already_used")

    monkeypatch.setattr(bootstrap, "assert_continuation_history", check_history)
    events = []

    class FakeAzure:
        target = {"mysql_host": "example.mysql.database.azure.com"}
        apps = {name: f"/apps/{name}" for name in aca.APPS}
        job = "/jobs/migration"
        registry_host = "test.azurecr.io"

        def __init__(self):
            self.running = dict.fromkeys(aca.APPS, False)
            self.images = {}
            self.checkpoint = None

        def bootstrap_checkpoint(self):
            return original

        def recovery_checkpoint(self):
            return recovery

        def continuation_checkpoint(self):
            return self.checkpoint

        def tags(self):
            return {bootstrap.KEY: original.encode(), bootstrap.RECOVERY_KEY: recovery.encode()}

        def assert_execution_history(self, executions, **kwargs):
            events.append(("history", tuple(executions)))

        def record_continuation(self, old, prior, previous, current):
            assert (old, prior, previous) == (original, recovery, self.checkpoint)
            self.checkpoint = current
            events.append(("checkpoint", current.stage))
            return current

        def finish_continuation(self, old, prior, previous, current, daily):
            assert (old, prior) == (original, recovery)
            assert (previous.stage, current.stage, daily.stage) == ("verify", "verified", "closed")
            events.append(("finish", "verified"))

        def stopped_legacy(self, name):
            return not self.running[name]

        def assert_shell(self, *args, **kwargs):
            events.append(("shell", "keepalive"))

        def app_state(self, name):
            return "Running" if self.running[name] else "Stopped"

        def lifecycle(self, name, action):
            assert action == "start"
            self.running[name] = True
            events.append(("start", name))

        def configure(self, name, image, suffix, client_id):
            if scenario == "worker_update_unknown" and name == "worker":
                raise aca.ReleaseError("configure_failed")
            self.images[name] = image
            events.append(("update", name))

        def ready(self, name, image, *, run=None, revision_name=None):
            if name == "api":
                assert revision_name == bootstrap.FAILED_API_REVISION
            elif run is not None:
                assert run == "42"
            return (image, revision_name or f"{name}--r42-a1") if self.running[name] else None

        def migration_execution(self, image, action, correlation, sha, source="", **kwargs):
            assert action == "reopen"
            assert correlation == f"{bootstrap.FAILED_RUN}-{bootstrap.FAILED_ATTEMPT}-reopen"
            assert sha == bootstrap.FAILED_CANDIDATE_SHA and source == bootstrap.TARGET
            assert kwargs["expected_executions"][-1] == "/jobs/migration/executions/inspect-fixed"
            events.append(("job", action))
            return self.job + "/executions/reopen-fixed", {
                "action": action, "correlation": correlation, "source": bootstrap.TARGET,
                "target": bootstrap.TARGET, "result": "opened", "gate": "open",
            }

        def assert_keepalive_config(self):
            events.append(("config", "keepalive"))

        def probes(self):
            events.append(("probes", "all"))

    az = FakeAzure()
    if error:
        with pytest.raises(aca.ReleaseError, match=error):
            bootstrap.continuation_complete(az, selected, plan, "42", "1", "", "")
    else:
        bootstrap.continuation_complete(az, selected, plan, "42", "1", "", "")
        assert authorization_budgets[0] == 25 * 60
        names = [name for kind, name in events if kind in {"start", "update"}]
        assert names == ["api", "worker", "worker", "keepalive", "keepalive", "web", "web"]
        assert events.index(("start", "api")) < events.index(("update", "worker"))
        assert events.index(("update", "web")) < events.index(("job", "reopen")) < events.index(("finish", "verified"))
        assert not any(kind == "job" and name == "upgrade" for kind, name in events)
        assert verified_inspect == [True]
    if scenario in {"api_changed", "inspect_unknown", "duplicate_after_inspect"}:
        assert not any(kind in {"checkpoint", "update", "start", "job"} for kind, _ in events)
    if scenario == "worker_update_unknown":
        assert az.checkpoint.stage == "update-worker"
        assert not any(kind == "job" for kind, _ in events)


@pytest.mark.parametrize(("scenario", "error"), (
    ("legacy", None), ("bound_inspect", None), ("bound_reopen", None),
    ("prior_inspect", "bootstrap_continuation_correlation_already_used"),
    ("prior_reopen", "bootstrap_continuation_correlation_already_used"),
    ("embedded_inspect", "bootstrap_continuation_correlation_already_used"),
    ("duplicate_inspect", "bootstrap_continuation_correlation_already_used"),
    ("missing_template", "bootstrap_continuation_history_incomplete"),
    ("missing_args", "bootstrap_continuation_history_incomplete"),
    ("empty_command", "bootstrap_continuation_history_incomplete"),
    ("next_page", "bootstrap_continuation_history_incomplete"),
))
def test_continuation_history_rejects_replayed_or_unverifiable_correlations(bootstrap_module, scenario, error):
    bootstrap = bootstrap_module
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.job = "/jobs/migration"
    old_id = f"{az.job}/executions/old"
    inspect_id = f"{az.job}/executions/inspect"
    reopen_id = f"{az.job}/executions/reopen"
    fixed = f"{bootstrap.FAILED_RUN}-{bootstrap.FAILED_ATTEMPT}"

    def execution(execution_id, args):
        return {"id": execution_id, "properties": {
            "status": "Succeeded", "startTime": "2026-12-01T00:00:00Z",
            "template": {"containers": [{"command": ["python"], "args": args}]},
        }}

    records = {old_id: execution(old_id, ["preflight", "legacy"])}
    inspect = inspect_id if scenario in {"bound_inspect", "bound_reopen", "duplicate_inspect"} else None
    reopen = reopen_id if scenario == "bound_reopen" else None
    if inspect:
        records[inspect_id] = execution(inspect_id, ["inspect", f"{fixed}-inspect"])
    if reopen:
        records[reopen_id] = execution(reopen_id, ["reopen", f"{fixed}-reopen"])
    if scenario in {"prior_inspect", "prior_reopen", "duplicate_inspect", "embedded_inspect"}:
        action = "reopen" if scenario == "prior_reopen" else "inspect"
        argument = f"{fixed}-{action}"
        if scenario == "embedded_inspect":
            argument = f"--correlation={argument}"
        records[old_id]["properties"]["template"]["containers"][0]["args"] = [action, argument]
    if scenario == "missing_template":
        del records[old_id]["properties"]["template"]
    if scenario == "missing_args":
        del records[old_id]["properties"]["template"]["containers"][0]["args"]
    if scenario == "empty_command":
        records[old_id]["properties"]["template"]["containers"][0]["command"] = []
    expected = tuple(value for value in (old_id, inspect, reopen) if value)
    az.assert_execution_history = lambda *args, **kwargs: None
    az.arm = lambda path: (
        {"value": list(records.values()), **({"nextLink": "next"} if scenario == "next_page" else {})}
        if path == az.job + "/executions" else records[path])
    kwargs = {"inspect_execution": inspect, "reopen_execution": reopen}
    if error:
        with pytest.raises(bootstrap.ReleaseError, match=error):
            bootstrap.assert_continuation_history(az, expected, "2026-12-02T00:00:00Z", **kwargs)
    else:
        bootstrap.assert_continuation_history(az, expected, "2026-12-02T00:00:00Z", **kwargs)


@pytest.mark.parametrize("action", ("inspect", "reopen"))
def test_continuation_prepare_stops_before_job_when_old_correlation_exists(
        bootstrap_module, monkeypatch, action):
    bootstrap = bootstrap_module
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.job = "/jobs/migration"
    old_id = az.job + "/executions/old"
    old = {"id": old_id, "properties": {"status": "Failed", "startTime": "2026-12-01T00:00:00Z",
           "template": {"containers": [{"command": ["python"], "args": [
               action, f"{bootstrap.FAILED_RUN}-{bootstrap.FAILED_ATTEMPT}-{action}"]}]}}}
    az.arm = lambda path: {"value": [old]} if path.endswith("/executions") else old
    az.assert_execution_history = lambda *args, **kwargs: None
    az.bootstrap_checkpoint = lambda: "original"
    az.recovery_checkpoint = lambda: "recovery"
    az.continuation_checkpoint = lambda: None
    az.tags = lambda: {}
    az.migration_execution = lambda *args, **kwargs: pytest.fail("must not start an inspect Job")
    evidence = {"original": "original", "original_execution": old_id, "failed_executions": (),
                "history_cutoff": "2026-12-02T00:00:00Z"}
    monkeypatch.setattr(bootstrap, "continuation_source_evidence", lambda *args, **kwargs: evidence)
    authorization_budgets = []
    monkeypatch.setattr(bootstrap, "check_recovery_authorization",
                        lambda selected, plan, budget: authorization_budgets.append(budget))
    plan = type("Plan", (), {"check_window": lambda self, budget: None})()
    with pytest.raises(bootstrap.ReleaseError, match="bootstrap_continuation_correlation_already_used"):
        bootstrap.continuation_prepare(az, None, plan, "42", "1", "", "")
    assert authorization_budgets == [25 * 60]


def test_continuation_prepare_reuses_the_fixed_inspect_without_starting_a_job(
        bootstrap_module, monkeypatch, tmp_path):
    bootstrap = bootstrap_module
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.job = "/jobs/job-sandbox-first-migration"
    inspect_id = f"{az.job}/executions/{bootstrap.CONTINUATION_INSPECT_EXECUTION}"
    original_id = f"{az.job}/executions/original"
    failed_ids = tuple(f"{az.job}/executions/{name}" for name in bootstrap.FAILED_EXECUTIONS.values())
    correlation = f"{bootstrap.FAILED_RUN}-{bootstrap.FAILED_ATTEMPT}-inspect"
    records = {}
    for execution_id, args in (
        (original_id, ["preflight", "original"]),
        *((execution_id, ["failed", "legacy"]) for execution_id in failed_ids),
        (inspect_id, ["inspect", correlation, bootstrap.FAILED_CANDIDATE_SHA]),
    ):
        records[execution_id] = {"id": execution_id, "properties": {
            "template": {"containers": [{"command": ["python"], "args": args}]},
        }}
    az.arm = lambda path: (
        {"value": list(records.values())} if path == az.job + "/executions" else records[path])
    az.assert_execution_history = lambda *args, **kwargs: None
    az.bootstrap_checkpoint = lambda: "original"
    az.recovery_checkpoint = lambda: "recovery"
    az.continuation_checkpoint = lambda: None
    az.tags = lambda: {}
    az.migration_execution = lambda *args, **kwargs: pytest.fail("must not start another Job")
    evidence = {
        "original": "original", "original_execution": original_id, "failed_executions": failed_ids,
        "history_cutoff": "2026-12-01T00:00:00Z",
    }

    def source_evidence(*args, **kwargs):
        assert kwargs["expected_inspect_execution"] == inspect_id
        return evidence

    verified = []
    monkeypatch.setattr(bootstrap, "continuation_source_evidence", source_evidence)
    monkeypatch.setattr(bootstrap, "check_recovery_authorization", lambda *args, **kwargs: None)
    monkeypatch.setattr(bootstrap, "continuation_manifest",
                        lambda *args: {"original": {"inspect_execution": inspect_id}})
    monkeypatch.setattr(bootstrap, "verify_continuation_inspect",
                        lambda *args: verified.append(args[1]["original"]["inspect_execution"]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output.txt"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    plan = type("Plan", (), {"check_window": lambda self, budget: None})()

    bootstrap.continuation_prepare(az, None, plan, "42", "1", "", "")

    assert verified == [inspect_id]
    assert f"inspect_execution={inspect_id}" in (tmp_path / "output.txt").read_text()
    assert "Reused the previously completed" in (tmp_path / "summary.md").read_text()


@pytest.mark.parametrize(("scenario", "error"), (
    ("valid", None),
    ("wrong_execution", "bootstrap_continuation_inspect_identity_mismatch"),
    ("wrong_resources", "bootstrap_continuation_inspect_mismatch"),
))
def test_verify_continuation_inspect_binds_exact_execution_and_job_resources(
        bootstrap_module, scenario, error):
    bootstrap = bootstrap_module
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.job = "/jobs/job-sandbox-first-migration"
    az.target = {"mysql_host": "example.mysql.database.azure.com"}
    execution_id = f"{az.job}/executions/{bootstrap.CONTINUATION_INSPECT_EXECUTION}"
    resource_template = {"cpu": 1, "memory": "2Gi"}
    container = {
        "name": "migration", "image": "example.azurecr.io/api@sha256:" + "a" * 64,
        "command": ["python", "-m", "backend.cloud_release"],
        "args": ["inspect", f"{bootstrap.FAILED_RUN}-{bootstrap.FAILED_ATTEMPT}-inspect",
                 bootstrap.FAILED_CANDIDATE_SHA],
        "env": [
            {"name": "DATABASE_URL", "secretRef": bootstrap.release.MIGRATION_SECRET},
            {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
            {"name": "MYSQL_HOST", "value": az.target["mysql_host"]},
        ],
        "resources": resource_template.copy(),
    }
    if scenario == "wrong_resources":
        container["resources"]["cpu"] = 2
    response = {"id": execution_id, "properties": {
        "status": "Succeeded", "startTime": "2026-12-21T06:08:34Z", "endTime": "2026-12-21T06:09:29Z",
        "template": {"containers": [container]},
    }}
    az.assert_execution_history = lambda *args, **kwargs: None
    az.arm = lambda path: response
    az.job_template = lambda: {"resources": resource_template}
    az.job_result = lambda *args, **kwargs: {
        "action": "inspect", "correlation": f"{bootstrap.FAILED_RUN}-{bootstrap.FAILED_ATTEMPT}-inspect",
        "source": bootstrap.TARGET, "target": bootstrap.TARGET,
        "result": "schema_current", "gate": "fenced",
    }
    inspect_id = execution_id + "-other" if scenario == "wrong_execution" else execution_id
    document = {"original": {"inspect_execution": inspect_id}}
    evidence = {
        "original_execution": f"{az.job}/executions/original",
        "failed_executions": (), "history_cutoff": "2026-12-01T00:00:00Z",
        "backend": container["image"],
    }

    if error:
        with pytest.raises(bootstrap.ReleaseError, match=f"^{error}$"):
            bootstrap.verify_continuation_inspect(az, document, evidence)
    else:
        bootstrap.verify_continuation_inspect(az, document, evidence)


@pytest.mark.parametrize(("scenario", "error"), (
    ("valid", None), ("wrong_owner", "bootstrap_continuation_checkpoint_conflict"),
    ("invalid_transition", "bootstrap_continuation_transition_rejected"),
))
def test_continuation_checkpoint_preserves_original_tags_and_rejects_replay(
        bootstrap_module, monkeypatch, scenario, error):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.apps = {"web": "/apps/web"}
    original = aca.Checkpoint(
        "inspect", aca.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"),
        bootstrap.ORIGINAL_RUN, "1", "1", manifest_digest="sha256:" + "b" * 64)
    recovery = aca.Checkpoint(
        "update-api", aca.Candidate("v0.1.7", bootstrap.FAILED_CANDIDATE_SHA, "21"),
        bootstrap.FAILED_RUN, "1", "1", manifest_digest=bootstrap.FAILED_ARTIFACT_DIGEST)
    selected = aca.Candidate("v0.1.8", "a" * 40, "31")
    old_hash = hashlib.sha256(recovery.encode().encode()).hexdigest()
    tags = {bootstrap.KEY: original.encode(), bootstrap.RECOVERY_KEY: recovery.encode(), "unrelated": "keep"}
    writes = []
    az.tags = lambda: dict(tags)

    def arm(path, version, *, method, payload):
        assert path == "/apps/web/providers/Microsoft.Resources/tags/default"
        assert version == "2021-04-01" and method == "PATCH"
        writes.append(payload)
        tags.update(payload["properties"]["tags"])

    az.arm = arm
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", selected.sha)
    monkeypatch.setenv("TRUSTED_ARTIFACT_DIGEST", "d" * 64)
    first = bootstrap.ContinuationCheckpoint("start-api", selected, "42", "1", "d" * 64, old_hash)
    if scenario == "wrong_owner":
        tags[bootstrap.RECOVERY_KEY] = replace(recovery, stage="verify").encode()
    if scenario == "invalid_transition":
        first = replace(first, stage="reopen")
    if error:
        with pytest.raises(aca.ReleaseError, match=error):
            az.record_continuation(original, recovery, None, first)
        assert writes == []
    else:
        assert az.record_continuation(original, recovery, None, first) == first
        assert tags[bootstrap.KEY] == original.encode()
        assert tags[bootstrap.RECOVERY_KEY] == recovery.encode()
        assert tags["unrelated"] == "keep"
        assert tags[bootstrap.CONTINUATION_KEY] == first.encode()
        assert len(writes) == 1


@pytest.mark.parametrize("scenario", ("valid", "arm_empty_storage", "short_execution_name", "wrong_args",
                                      "wrong_receipt", "storage_set", "cpu_changed"))
def test_failed_recovery_job_verification_binds_all_three_fixed_executions(
        bootstrap_module, scenario):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.job = "/jobs/job-sandbox-first-migration"
    az.registry_host = "test.azurecr.io"
    az.target = {"mysql_host": "example.mysql.database.azure.com"}
    backend_digest = "sha256:" + "c" * 64
    image = aca.image_ref(az.registry_host, "api", backend_digest)
    resources = {"cpu": 0.25, "memory": "0.5Gi"}
    az.job_template = lambda: {"resources": resources}
    expectations = {
        "preflight": ("legacy_snapshot_unfenced", ""),
        "bootstrap": ("bootstrap_fenced", ""),
        "upgrade": ("migrated", bootstrap.SOURCE),
    }
    execution_names = {
        "preflight": "job-sandbox-first-migration-si4fhsr",
        "bootstrap": "job-sandbox-first-migration-lqbrerq",
        "upgrade": "job-sandbox-first-migration-6mlivhs",
    }
    original_id = f"{az.job}/executions/job-sandbox-first-migration-original"
    expected_ids = tuple(f"{az.job}/executions/{name}" for name in execution_names.values())

    def arm(path):
        if path == f"{az.job}/executions":
            listed = expected_ids if scenario != "short_execution_name" else (
                f"{az.job}/executions/si4fhsr", *expected_ids[1:])
            return {"value": [
                {"id": execution_id, "properties": {"status": "Succeeded"}}
                for execution_id in (original_id, *listed)
            ]}
        name = path.rsplit("/", 1)[-1]
        action = next(key for key, value in execution_names.items() if value == name)
        result, source = expectations[action]
        args = [action, f"{bootstrap.FAILED_RUN}-1-{action}", bootstrap.FAILED_CANDIDATE_SHA]
        if source:
            args.append(source)
        if scenario == "wrong_args" and action == "upgrade":
            args[-1] = "0007_wechat_attempts"
        execution_resources = dict(resources)
        if scenario == "arm_empty_storage":
            execution_resources["ephemeralStorage"] = ""
        elif scenario == "storage_set" and action == "bootstrap":
            execution_resources["ephemeralStorage"] = "2Gi"
        elif scenario == "cpu_changed" and action == "bootstrap":
            execution_resources.update(cpu=0.5, ephemeralStorage="")
        container = {
            "name": "migration", "image": image, "command": ["python", "-m", "backend.cloud_release"],
            "args": args,
            "env": [{"name": "DATABASE_URL", "secretRef": aca.MIGRATION_SECRET},
                    {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
                    {"name": "MYSQL_HOST", "value": az.target["mysql_host"]}],
            "resources": execution_resources,
        }
        return {"id": path, "properties": {
            "status": "Succeeded", "startTime": "2026-12-18T07:00:00Z",
            "endTime": "2026-12-18T07:01:00Z",
            "template": {"containers": [container]},
        }}

    az.arm = arm
    receipts = []

    def job_result(name, correlation, action, *, interval):
        assert name == execution_names[action]
        assert interval == ("2026-12-18T06:50:00Z", "2026-12-18T07:11:00Z")
        result, _ = expectations[action]
        receipt = {"action": action, "correlation": correlation, "source": bootstrap.SOURCE,
                   "target": bootstrap.TARGET, "result": result}
        if action != "preflight":
            receipt["gate"] = "fenced"
        if scenario == "wrong_receipt" and action == "upgrade":
            receipt["result"] = "pending"
        receipts.append(receipt)
        return receipt

    az.job_result = job_result
    if scenario in {"valid", "arm_empty_storage"}:
        verified = bootstrap.verify_failed_recovery_executions(
            az, original_id, "2026-12-18T06:00:00Z",
            {"digests": {"backend": backend_digest}}, None)
        assert verified == expected_ids
        assert len(receipts) == 3
    else:
        error = {
            "short_execution_name": "migration_execution_history_changed",
            "wrong_args": "bootstrap_continuation_execution_mismatch",
            "wrong_receipt": "bootstrap_continuation_execution_receipt_mismatch",
            "storage_set": "bootstrap_continuation_execution_mismatch",
            "cpu_changed": "bootstrap_continuation_execution_mismatch",
        }[scenario]
        with pytest.raises(aca.ReleaseError, match=error):
            bootstrap.verify_failed_recovery_executions(
                az, original_id, "2026-12-18T06:00:00Z",
                {"digests": {"backend": backend_digest}}, None)


def test_recovery_target_fingerprint_uses_old_projection_without_weakening_new_binding(bootstrap_module):
    bootstrap = bootstrap_module
    target = {"github_environment_id": 1, "oidc_subject": "subject", "client": "client",
              "log_workspace": "workspace", "registry": "registry"}
    legacy = bootstrap.target_fingerprint(target, "identity", legacy=True)
    target["log_workspace"] = "different-workspace"
    assert bootstrap.target_fingerprint(target, "identity", legacy=True) == legacy
    assert bootstrap.target_fingerprint(target, "identity") != legacy


@pytest.mark.parametrize("changed", ("candidate", "target", "run", "original", "workspace", "valid"))
def test_recovery_manifest_binds_new_attempt_original_inspect_and_current_target(
        bootstrap_module, bootstrap_target, monkeypatch, changed):
    bootstrap = bootstrap_module
    az, *_ = bootstrap_target
    original_candidate = bootstrap.release.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10")
    original = bootstrap.release.Checkpoint(
        "inspect", original_candidate, bootstrap.ORIGINAL_RUN, bootstrap.ORIGINAL_ATTEMPT,
        bootstrap.ORIGINAL_ATTEMPT, manifest_digest="sha256:" + "d" * 64)
    selected = bootstrap.release.Candidate("v0.1.4", "a" * 40, "21")
    document = {
        "protocol": 1, "candidate": asdict(selected), "run": "42", "attempt": "2",
        "notes": "b" * 64, "target": bootstrap.target_fingerprint(az.target, az.identity),
        "original": {
            "checkpoint": original.encode(), "candidate": asdict(original_candidate),
            "run": bootstrap.ORIGINAL_RUN, "attempt": bootstrap.ORIGINAL_ATTEMPT, "release_id": "10",
            "trusted_sha": bootstrap.ORIGINAL_TRUSTED_SHA, "artifact_id": "11",
            "artifact_digest": original.manifest_digest, "notes": "c" * 64,
        },
        "digests": {"backend": "sha256:" + "e" * 64, "web": "sha256:" + "f" * 64},
        "base": dict.fromkeys(bootstrap.OLD_APPS, "sha256:" + "1" * 64),
        "fingerprints": dict.fromkeys(bootstrap.OLD_APPS, "2" * 64), "build_context": "3" * 64,
    }
    if changed == "candidate":
        document["candidate"]["sha"] = "4" * 40
    elif changed == "target":
        document["target"] = "4" * 64
    elif changed == "run":
        document["run"] = "43"
    elif changed == "original":
        document["original"]["checkpoint"] = "tampered"
    elif changed == "workspace":
        az.target["log_workspace"] = "b0000000-0000-0000-0000-000000000003"

    monkeypatch.setattr(bootstrap.release, "download_document", lambda *args, **kwargs: document)
    if changed == "valid":
        assert bootstrap.read_recovery_manifest(
            az, original, selected, run="42", attempt="2", notes_hash="b" * 64,
            expected_id="12", expected_digest="sha256:" + "4" * 64) == document
    else:
        with pytest.raises(bootstrap.ReleaseError, match="bootstrap_recovery_manifest_mismatch"):
            bootstrap.read_recovery_manifest(
                az, original, selected, run="42", attempt="2", notes_hash="b" * 64,
                expected_id="12", expected_digest="sha256:" + "4" * 64)


def test_build_context_archive_manifest_ignores_timestamps_but_binds_content_and_mode(
        release_modules, monkeypatch, tmp_path):
    release, _ = release_modules

    def archive(content, mode=0o644, mtime=1):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as tar:
            data = content.encode()
            info = tarfile.TarInfo("backend/module.py")
            info.size, info.mode, info.mtime = len(data), mode, mtime
            tar.addfile(info, io.BytesIO(data))
        return stream.getvalue()

    current = {"bytes": archive("same")}

    def executable(args, **kwargs):
        return b"a" * 40 if args[-2:] == ["rev-parse", "HEAD"] else current["bytes"]

    monkeypatch.setattr(release, "executable", executable)
    first = release.archive_manifest(str(tmp_path), "a" * 40)
    current["bytes"] = archive("same", mtime=9999)
    assert release.archive_manifest(str(tmp_path), "a" * 40) == first
    current["bytes"] = archive("changed", mtime=9999)
    assert release.archive_manifest(str(tmp_path), "a" * 40) != first
    current["bytes"] = archive("same", mode=0o755)
    assert release.archive_manifest(str(tmp_path), "a" * 40) != first


def test_bootstrap_recovery_checkpoint_preserves_original_and_unrelated_tags(
        bootstrap_module, release_target, monkeypatch):
    bootstrap = bootstrap_module
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", "a" * 40)
    target, records, *_ = release_target
    tag_path = target["apps"]["web"] + "/providers/Microsoft.Resources/tags/default"
    original = bootstrap.release.Checkpoint(
        "inspect", bootstrap.release.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"),
        bootstrap.ORIGINAL_RUN, bootstrap.ORIGINAL_ATTEMPT, bootstrap.ORIGINAL_ATTEMPT,
        manifest_digest="sha256:" + "d" * 64)
    records[tag_path]["properties"]["tags"] = {"bootstrap-checkpoint": original.encode(), "keep": "value"}
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.apps = {"web": target["apps"]["web"]}
    az.tags = lambda: dict(records[tag_path]["properties"]["tags"])

    def arm(path, version, *, method, payload):
        assert path == tag_path and method == "PATCH"
        records[tag_path]["properties"]["tags"].update(payload["properties"]["tags"])

    az.arm = arm
    current = bootstrap.release.Checkpoint(
        "inspect", bootstrap.release.Candidate("v0.1.4", "a" * 40, "21"),
        "42", "1", "1", manifest_digest="sha256:" + "e" * 64)
    az.record_recovery(original, None, current)
    assert records[tag_path]["properties"]["tags"]["bootstrap-checkpoint"] == original.encode()
    assert records[tag_path]["properties"]["tags"]["keep"] == "value"
    assert bootstrap.RECOVERY_KEY in records[tag_path]["properties"]["tags"]
    with pytest.raises(bootstrap.ReleaseError, match="bootstrap_recovery_transition_rejected"):
        az.record_recovery(original, current, current)


def test_bootstrap_recovery_checkpoint_refuses_changed_original_without_writing(
        bootstrap_module, release_target):
    bootstrap = bootstrap_module
    target, records, writes, *_ = release_target
    tag_path = target["apps"]["web"] + "/providers/Microsoft.Resources/tags/default"
    original = bootstrap.release.Checkpoint(
        "inspect", bootstrap.release.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"),
        bootstrap.ORIGINAL_RUN, bootstrap.ORIGINAL_ATTEMPT, bootstrap.ORIGINAL_ATTEMPT,
        manifest_digest="sha256:" + "d" * 64)
    records[tag_path]["properties"]["tags"] = {"bootstrap-checkpoint": "changed"}
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.apps = {"web": target["apps"]["web"]}
    az.tags = lambda: dict(records[tag_path]["properties"]["tags"])
    az.arm = lambda *args, **kwargs: writes.append((args, kwargs))
    current = replace(original, stage="preflight")
    with pytest.raises(bootstrap.ReleaseError, match="bootstrap_recovery_checkpoint_conflict"):
        az.record_recovery(original, None, current)
    assert not writes


def test_bootstrap_recovery_final_watermark_preserves_original_and_unrelated_tags(
        bootstrap_module, release_target):
    bootstrap = bootstrap_module
    gate = bootstrap.release
    target, records, *_ = release_target
    tag_path = target["apps"]["web"] + "/providers/Microsoft.Resources/tags/default"
    original = gate.Checkpoint(
        "inspect", gate.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"),
        bootstrap.ORIGINAL_RUN, bootstrap.ORIGINAL_ATTEMPT, bootstrap.ORIGINAL_ATTEMPT,
        manifest_digest="sha256:" + "d" * 64)
    selected = gate.Candidate("v0.1.4", "a" * 40, "21")
    previous = gate.Checkpoint("verify", selected, "42", "1", "1", manifest_digest="sha256:" + "e" * 64)
    recovered = replace(previous, stage="verified", manifest_digest=None,
                        digests=("sha256:" + "f" * 64, "sha256:" + "1" * 64))
    daily = gate.Checkpoint("closed", selected, "42", "1", "1")
    records[tag_path]["properties"]["tags"] = {
        bootstrap.KEY: original.encode(), bootstrap.RECOVERY_KEY: previous.encode(), "keep": "value",
    }
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.apps = {"web": target["apps"]["web"]}
    az.tags = lambda: dict(records[tag_path]["properties"]["tags"])
    az.arm = lambda path, version, *, method, payload: records[tag_path]["properties"]["tags"].update(
        payload["properties"]["tags"])
    az.finish_recovery(original, previous, recovered, daily)
    tags = records[tag_path]["properties"]["tags"]
    assert gate.Checkpoint.parse(tags[bootstrap.KEY]) == original
    assert gate.Checkpoint.parse(tags[bootstrap.RECOVERY_KEY]) == recovered
    assert gate.Checkpoint.parse(tags[gate.KEY]) == daily
    assert tags["keep"] == "value"


@pytest.mark.parametrize(("phase", "budget"), (("prepare", 60 * 60), ("complete", 25 * 60)))
@pytest.mark.parametrize("offset", (-1, 0))
def test_continuation_window_boundary_before_cloud_reads(
        bootstrap_module, release_modules, monkeypatch, phase, budget, offset):
    from datetime import datetime, timedelta, timezone
    from release_gate import Cutover

    bootstrap = bootstrap_module
    _, gate = release_modules
    now = datetime(2026, 12, 21, 2, 0, tzinfo=timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    class CloudReadReached(Exception):
        pass

    def cloud_read(*args, **kwargs):
        raise CloudReadReached

    monkeypatch.setattr(gate, "datetime", FrozenDateTime)
    monkeypatch.setattr(bootstrap, "continuation_source_evidence", cloud_read)
    az = type("Azure", (), {
        "job": "/jobs/job-sandbox-first-migration",
        "bootstrap_checkpoint": cloud_read,
    })()
    plan = Cutover("maintenance", bootstrap.SOURCE, bootstrap.TARGET, "a" * 64,
                   (now, now + timedelta(seconds=budget + offset)))
    action = bootstrap.continuation_prepare if phase == "prepare" else bootstrap.continuation_complete
    if offset < 0:
        with pytest.raises(bootstrap.ReleaseError, match="maintenance_window_budget_insufficient"):
            action(az, None, plan, "42", "1", "", "")
    else:
        with pytest.raises(CloudReadReached):
            action(az, None, plan, "42", "1", "", "")


@pytest.mark.parametrize(("phase", "budget"), (("prepare", 135 * 60), ("complete", 85 * 60)))
def test_recovery_requires_full_job_window_before_cloud_reads(bootstrap_module, monkeypatch, phase, budget):
    from datetime import datetime, timedelta, timezone
    from release_gate import Cutover

    bootstrap = bootstrap_module
    now = datetime.now(timezone.utc)
    plan = Cutover("maintenance", bootstrap.SOURCE, bootstrap.TARGET, "a" * 64,
                   (now, now + timedelta(seconds=budget - 1)))
    az = type("NoCloudRead", (), {"bootstrap_checkpoint": lambda self: pytest.fail("cloud read before budget")})()
    with pytest.raises(bootstrap.ReleaseError, match="maintenance_window_budget_insufficient"):
        if phase == "prepare":
            bootstrap.recovery_prepare(az, None, plan, "42", "1", "", "")
        else:
            bootstrap.recovery_complete(az, None, plan, "42", "1", "", "")


@pytest.mark.parametrize("budget", (135 * 60, 85 * 60))
@pytest.mark.parametrize(("offset", "error"), (
    (-1, "maintenance_window_not_open"),
    (0, None),
    (1, "maintenance_window_budget_insufficient"),
    ("end", "maintenance_window_not_open"),
))
def test_recovery_window_exact_budget_boundaries(release_modules, monkeypatch, budget, offset, error):
    from datetime import datetime, timedelta, timezone

    _, gate = release_modules
    start = datetime(2026, 12, 18, 1, 0, tzinfo=timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return start + timedelta(seconds=budget if offset == "end" else offset)

    monkeypatch.setattr(gate, "datetime", FrozenDateTime)
    plan = gate.Cutover("maintenance", "source", "target", "a" * 64,
                        (start, start + timedelta(seconds=budget)))
    if error:
        with pytest.raises(gate.ReleaseError, match=error):
            plan.check_window(budget)
    else:
        plan.check_window(budget)


@pytest.mark.parametrize("change", ("valid", "notes", "candidate", "approval", "expired"))
def test_recovery_rechecks_approval_and_candidate_before_each_write(
        bootstrap_module, monkeypatch, change):
    bootstrap = bootstrap_module
    selected = bootstrap.release.Candidate("v0.1.4", "a" * 40, "21")
    plan = bootstrap.cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    changed_plan = replace(plan, notes_hash="b" * 64)
    monkeypatch.setattr(bootstrap, "check_candidate", lambda: (
        replace(selected, tag="v0.1.5") if change == "candidate" else selected,
        changed_plan if change == "notes" else plan, "recovery"))
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", selected.sha)
    monkeypatch.setenv("APPROVAL_NOTES_HASH", plan.notes_hash)
    monkeypatch.setenv("ACA_RELEASE_GITHUB_ENVIRONMENT_ID", "30")
    if change == "expired":
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        plan = replace(plan, window=(now - timedelta(hours=2), now - timedelta(seconds=1)))
        monkeypatch.setattr(bootstrap, "check_candidate", lambda: (selected, plan, "recovery"))

    def approval(run, attempt, environment_id, **kwargs):
        assert (run, attempt, environment_id) == ("42", "1", "30")
        assert kwargs == {"maintenance": True, "environment": "aca-test-bootstrap"}
        if change == "approval":
            raise bootstrap.ReleaseError("independent_approval_not_proven")

    monkeypatch.setattr(bootstrap, "approval", approval)
    if change == "valid":
        bootstrap.check_recovery_authorization(selected, plan, 85 * 60)
    else:
        error = {"notes": "approved_candidate_mismatch", "candidate": "approved_candidate_mismatch",
                 "approval": "independent_approval_not_proven", "expired": "maintenance_window_not_open"}[change]
        with pytest.raises(bootstrap.ReleaseError, match=error):
            bootstrap.check_recovery_authorization(selected, plan, 85 * 60)


@pytest.mark.parametrize(("changed", "error"), (
    ("valid", None),
    ("workflow", "bootstrap_original_workflow_mismatch"),
    ("current_workflow", "bootstrap_original_workflow_mismatch"),
    ("current_attempt", "bootstrap_original_attempt_history_changed"),
    ("current_state", "bootstrap_original_run_mismatch"),
    ("tag", "bootstrap_original_tag_mismatch"),
))
def test_original_release_evidence_is_pinned_to_the_single_failed_attempt(
        bootstrap_module, monkeypatch, changed, error):
    bootstrap = bootstrap_module
    gate = bootstrap.release
    selected = gate.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10")
    checkpoint = gate.Checkpoint(
        "inspect", selected, bootstrap.ORIGINAL_RUN, bootstrap.ORIGINAL_ATTEMPT,
        bootstrap.ORIGINAL_ATTEMPT, manifest_digest="sha256:" + "d" * 64)
    run = {
        "id": int(bootstrap.ORIGINAL_RUN), "run_attempt": 1, "event": "release",
        "status": "completed", "conclusion": "failure", "head_sha": bootstrap.ORIGINAL_SHA,
        "created_at": "2026-12-17T10:00:00Z", "updated_at": "2026-12-17T10:10:00Z",
        "referenced_workflows": [{
            "path": bootstrap.WORKFLOW + "@" + bootstrap.ORIGINAL_TRUSTED_SHA,
            "sha": bootstrap.ORIGINAL_TRUSTED_SHA,
        }],
    }
    current_run = run | {"updated_at": "2026-12-17T10:09:59Z",
                         "referenced_workflows": [run["referenced_workflows"][0].copy()]}
    release_record = {
        "id": 10, "tag_name": bootstrap.FIRST_TAG, "draft": False, "prerelease": False,
        "immutable": True, "published_at": "2026-12-01T10:00:00Z",
        "body": notes(bootstrap.SOURCE, bootstrap.TARGET),
    }
    tag = {"object": {"type": "commit", "sha": bootstrap.ORIGINAL_SHA}}
    if changed == "workflow":
        run["referenced_workflows"][0]["sha"] = "e" * 40
    elif changed == "current_workflow":
        current_run["referenced_workflows"][0]["sha"] = "e" * 40
    elif changed == "current_attempt":
        current_run["run_attempt"] = 2
    elif changed == "current_state":
        current_run["status"] = "in_progress"
    elif changed == "tag":
        tag["object"]["sha"] = "e" * 40
    responses = {
        f"/actions/runs/{bootstrap.ORIGINAL_RUN}/attempts/{bootstrap.ORIGINAL_ATTEMPT}": run,
        f"/actions/runs/{bootstrap.ORIGINAL_RUN}": current_run,
        f"/releases/tags/{bootstrap.FIRST_TAG}": release_record,
        f"/git/ref/tags/{bootstrap.FIRST_TAG}": tag,
    }
    monkeypatch.setattr(gate, "github", lambda path: responses[path])
    if error is None:
        original_run, plan = bootstrap.original_release_evidence(None, checkpoint)
        assert original_run == run
        assert (plan.source, plan.target) == (bootstrap.SOURCE, bootstrap.TARGET)
    else:
        with pytest.raises(gate.ReleaseError, match=error):
            bootstrap.original_release_evidence(None, checkpoint)


def test_failed_recovery_jobs_require_exact_github_api_names(bootstrap_module):
    bootstrap = bootstrap_module
    candidate = {
        "name": "aca-test / Verify first Release candidate",
        "run_attempt": 1,
        "conclusion": "success",
    }
    recovery = {
        "name": "aca-test / Verify evidence and recover the ACA deployment",
        "run_attempt": 1,
        "conclusion": "failure",
    }
    assert bootstrap.verify_failed_recovery_jobs([candidate, recovery]) == (candidate, recovery)

    for jobs, error in (
        ([candidate | {"name": "Verify first Release candidate"}, recovery],
         "bootstrap_continuation_original_jobs_mismatch"),
        ([candidate, recovery | {"name": "Verify evidence and recover the ACA deployment"}],
         "bootstrap_continuation_original_jobs_mismatch"),
        ([candidate, recovery, recovery.copy()], "bootstrap_continuation_original_jobs_incomplete"),
    ):
        with pytest.raises(bootstrap.ReleaseError, match=error):
            bootstrap.verify_failed_recovery_jobs(jobs)


@pytest.mark.parametrize("changed", (
    "valid", "old_history", "before_preflight", "args", "environment", "new_extra", "old_running",
    "missing_start", "missing_end", "null_end", "invalid_end", "overlap", "missing_original_start",
    "next_page", "duplicate_original",
))
def test_original_preflight_requires_exact_execution_and_historical_receipt(
        bootstrap_module, monkeypatch, changed):
    bootstrap = bootstrap_module
    gate = bootstrap.release
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.job = "/subscriptions/test/resourceGroups/test/providers/Microsoft.App/jobs/migration"
    az.registry_host = "test.azurecr.io"
    az.target = {"mysql_host": "mysql.example.azure.com"}
    az.job_template = lambda: {}
    image = gate.image_ref(az.registry_host, "api", "sha256:" + "a" * 64)
    correlation = f"{bootstrap.ORIGINAL_RUN}-{bootstrap.ORIGINAL_ATTEMPT}-preflight"
    container = {
        "name": "migration", "image": image, "command": ["python", "-m", "backend.cloud_release"],
        "args": ["preflight", correlation, bootstrap.ORIGINAL_SHA],
        "env": [
            {"name": "DATABASE_URL", "secretRef": gate.MIGRATION_SECRET},
            {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
            {"name": "MYSQL_HOST", "value": az.target["mysql_host"]},
        ],
    }
    if changed == "args":
        container["args"][0] = "upgrade"
    elif changed == "environment":
        container["env"][-1]["value"] = "other.mysql.database.azure.com"
    original_execution = {
        "id": az.job + "/executions/execution-1",
        "properties": {"status": "Succeeded", "startTime": "2026-12-17T10:01:00Z",
                       "template": {"containers": [container]}},
    }
    history = [original_execution]
    if changed == "old_history":
        history.extend({
            "id": f"{az.job}/executions/legacy-{index}",
            "properties": {"status": status, "startTime": f"2026-12-0{index + 1}T00:00:00Z",
                           "endTime": f"2026-12-0{index + 1}T00:01:00Z"},
        } for index, status in enumerate(("Succeeded", "Succeeded", "Failed", "Failed", "Succeeded")))
    elif changed in {"before_preflight", "overlap", "missing_end", "null_end", "invalid_end"}:
        props = {"status": "Failed", "startTime": "2026-12-17T10:00:30Z"}
        end_times = {"before_preflight": "2026-12-17T10:00:59Z", "overlap": "2026-12-17T10:01:01Z",
                     "null_end": None, "invalid_end": ""}
        if changed in end_times:
            props["endTime"] = end_times[changed]
        history.append({"id": az.job + "/executions/before-original-preflight", "properties": props})
    elif changed == "new_extra":
        history.append({
            "id": az.job + "/executions/new-unexpected",
            "properties": {"status": "Succeeded", "startTime": "2026-12-17T10:20:00Z"},
        })
    elif changed == "old_running":
        history.append({
            "id": az.job + "/executions/old-running",
            "properties": {"status": "Running", "startTime": "2026-12-01T00:00:00Z"},
        })
    elif changed == "missing_start":
        history.append({"id": az.job + "/executions/old-unknown-time",
                        "properties": {"status": "Failed"}})
    elif changed == "missing_original_start":
        del original_execution["properties"]["startTime"]
    elif changed == "duplicate_original":
        history.append(original_execution.copy())

    def arm(path):
        return {"value": history} | ({"nextLink": "next-page"} if changed == "next_page" else {})

    az.arm = arm
    results = []
    az.job_result = lambda *args, **kwargs: results.append((args, kwargs)) or {
        "action": "preflight", "correlation": correlation, "source": bootstrap.SOURCE,
        "target": bootstrap.TARGET, "result": "legacy_snapshot_unfenced",
    }
    run = {"created_at": "2026-12-17T10:00:00Z", "updated_at": "2026-12-17T10:10:00Z"}
    document = {"digests": {"backend": "sha256:" + "a" * 64}}
    if changed in {"valid", "old_history", "before_preflight", "missing_end", "null_end"}:
        assert bootstrap.verify_original_preflight(az, run, document) == (
            az.job + "/executions/execution-1", "2026-12-17T10:01:00Z")
        assert results[0][1]["interval"] == ("2026-12-17T09:50:00Z", "2026-12-17T10:20:00Z")
    else:
        with pytest.raises(gate.ReleaseError):
            bootstrap.verify_original_preflight(az, run, document)
        assert not results


@pytest.mark.parametrize("history", ("exact", "extra_succeeded", "extra_failed", "wrong_id", "missing",
                                     "duplicate", "next_page", "early_extra", "late_extra", "old_history",
                                     "preflight_unknown", "wrong_receipt", "app_restarted",
                                     "budget_before_inspect", "notes_before_inspect",
                                     "window_after_preflight", "notes_after_preflight"))
def test_recovery_only_fences_with_two_verified_preflight_execution_ids(bootstrap_module, monkeypatch, history):
    bootstrap = bootstrap_module
    gate = bootstrap.release
    selected = gate.Candidate("v0.1.4", "a" * 40, "21")
    original = gate.Checkpoint(
        "inspect", gate.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"), bootstrap.ORIGINAL_RUN,
        bootstrap.ORIGINAL_ATTEMPT, bootstrap.ORIGINAL_ATTEMPT, manifest_digest="sha256:" + "d" * 64)
    plan = bootstrap.cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    digests = {role: "sha256:" + digit * 64 for role, digit in (("backend", "b"), ("web", "c"))}
    old_document = {"digests": digests, "base": {}, "fingerprints": {}, "notes": plan.notes_hash}
    recovery_document = old_document | {"build_context": hashlib.sha256(b"{}").hexdigest(), "original": {
        "release_id": "10", "artifact_id": "5", "artifact_digest": original.manifest_digest, "notes": plan.notes_hash,
    }}
    az = bootstrap.BootstrapAzure.__new__(bootstrap.BootstrapAzure)
    az.target = {"mysql_host": "example.mysql.database.azure.com"}
    az.job = "/jobs/migration"
    az.registry_host = "example.azurecr.io"
    original_run = {"created_at": "2026-12-17T10:00:00Z"}
    original_id = az.job + "/executions/original-preflight"
    fresh_id = az.job + "/executions/fresh-preflight"
    extra_id = az.job + "/executions/other-run"
    executions = [{"id": original_id, "properties": {
        "status": "Succeeded", "startTime": "2026-12-17T10:01:00Z"}}]
    if history == "old_history":
        for day, status in enumerate(("Succeeded", "Succeeded", "Failed", "Failed", "Succeeded"), start=1):
            props = {"status": status, "startTime": f"2026-12-0{day}T00:00:00Z"}
            if status == "Succeeded":
                props["endTime"] = f"2026-12-0{day}T00:01:00Z"
            executions.append({"id": f"{az.job}/executions/legacy-{day}", "properties": props})
    checkpoints, actions = [], []
    paginated = False

    class FenceReached(Exception):
        pass

    def record_recovery(old, previous, current):
        assert old == original
        checkpoints.append(current.stage)
        if (history, current.stage) in {("early_extra", "preflight"), ("late_extra", "fence")}:
            executions.append({"id": extra_id, "properties": {
                "status": "Succeeded", "startTime": "2026-12-17T10:30:00Z"}})
        return current

    def arm(path, *, method="GET", payload=None):
        if (path, method) == (az.job + "/executions", "GET"):
            return {"value": executions} | ({"nextLink": "next-page"} if paginated else {})
        if (path, method) == (fresh_id, "GET"):
            return next(item for item in executions if item["id"] == fresh_id)
        assert (path, method) == (az.job + "/start", "POST")
        action, correlation, sha = payload["containers"][0]["args"]
        actions.append(action)
        assert (correlation, sha) == (f"42-1-{action}", selected.sha)
        if action == "bootstrap":
            raise FenceReached
        assert action == "preflight"
        executions.insert(0, {"id": fresh_id, "properties": {
            "status": "Succeeded", "startTime": "2026-12-17T10:10:00Z", "template": payload}})
        return {"id": fresh_id, "name": "fresh-preflight"}

    def job_result(name, correlation, action):
        nonlocal paginated
        assert (name, correlation, action) == ("fresh-preflight", "42-1-preflight", "preflight")
        if history in {"extra_succeeded", "extra_failed"}:
            executions.append({"id": extra_id, "properties": {
                "status": history.split("_")[1].title(), "startTime": "2026-12-17T10:20:00Z"}})
        elif history == "wrong_id":
            executions[0] = {"id": extra_id, "properties": {"status": "Succeeded"}}
        elif history == "missing":
            executions.pop()
        elif history == "duplicate":
            executions[0] = executions[1]
        elif history == "next_page":
            paginated = True
        elif history == "preflight_unknown":
            raise gate.ReleaseError("migration_outcome_unknown")
        return {"action": action, "correlation": correlation, "source": bootstrap.SOURCE,
                "target": bootstrap.TARGET,
                "result": "unexpected" if history == "wrong_receipt" else "legacy_snapshot_unfenced"}

    az.arm, az.job_result, az.record_recovery = arm, job_result, record_recovery
    az.tags = lambda: {bootstrap.KEY: original.encode()}
    az.stopped_legacy = lambda name: history != "app_restarted" or not actions
    az.assert_shell = lambda *args, **kwargs: None
    az.job_template = lambda: {"resources": {"cpu": 0.25, "memory": "0.5Gi"}}
    for module, name, value in (
        (bootstrap, "original_release_evidence", (original_run, None)),
        (bootstrap, "original_artifact", ({"id": 5}, old_document)),
        (bootstrap, "read_recovery_manifest", recovery_document),
        (bootstrap, "check_original_apps", None),
        (bootstrap, "verify_original_preflight", (original_id, "2026-12-17T10:01:00Z")),
        (gate, "archive_manifest", {}),
        (gate, "registry", ("example", az.registry_host)),
        (gate, "images", digests),
    ):
        monkeypatch.setattr(module, name, lambda *args, _value=value, **kwargs: _value)
    monkeypatch.setenv("TRUSTED_ARTIFACT_ID", "6")
    monkeypatch.setenv("TRUSTED_ARTIFACT_DIGEST", "e" * 64)
    def authorize(*args):
        if not checkpoints and history in {"budget_before_inspect", "notes_before_inspect"}:
            raise gate.ReleaseError("maintenance_window_budget_insufficient" if history.startswith("budget")
                                    else "bootstrap_release_notes_changed")
        if actions and history in {"window_after_preflight", "notes_after_preflight"}:
            raise gate.ReleaseError("maintenance_window_not_open" if history.startswith("window")
                                    else "bootstrap_release_notes_changed")

    monkeypatch.setattr(bootstrap, "check_recovery_authorization", authorize)

    if history in {"exact", "old_history"}:
        with pytest.raises(FenceReached):
            bootstrap.recovery_complete(az, selected, plan, "42", "1", "", "")
        assert checkpoints == ["inspect", "preflight", "fence"]
        assert actions == ["preflight", "bootstrap"]
    else:
        error = {"preflight_unknown": "migration_outcome_unknown", "wrong_receipt": "bootstrap_preflight_result_mismatch",
                 "app_restarted": "legacy_processes_restarted",
                 "budget_before_inspect": "maintenance_window_budget_insufficient",
                 "notes_before_inspect": "bootstrap_release_notes_changed",
                 "window_after_preflight": "maintenance_window_not_open",
                 "notes_after_preflight": "bootstrap_release_notes_changed"}.get(
                     history, "migration_execution_history_changed")
        with pytest.raises(gate.ReleaseError, match=error):
            bootstrap.recovery_complete(az, selected, plan, "42", "1", "", "")
        if history in {"budget_before_inspect", "notes_before_inspect"}:
            assert checkpoints == [] and actions == []
        else:
            assert checkpoints == (["inspect", "preflight", "fence"] if history == "late_extra"
                                   else ["inspect", "preflight"])
            assert actions == ([] if history == "early_extra" else ["preflight"])


def test_recovery_workflow_has_readonly_first_gate_and_requires_uploaded_evidence():
    workflow = (ROOT / ".github" / "workflows" / "aca-bootstrap-trusted.yml").read_text(encoding="utf-8")
    candidate, remainder = workflow.split("\n  recovery:\n", 1)
    recovery, continuation = remainder.split("\n  continuation:\n", 1)
    continuation, closeout = continuation.split("\n  closeout:\n", 1)
    assert "environment:" not in candidate and "id-token: write" not in candidate
    assert "mode: ${{ steps.candidate.outputs.mode }}" in candidate
    assert recovery.count("environment: aca-test-bootstrap") == 1
    assert recovery.index("recovery-prepare") < recovery.index("actions/upload-artifact@") < recovery.index("recovery-complete")
    assert "aca-bootstrap-recovery-${{ github.run_attempt }}" in recovery
    assert "az acr build" not in recovery and " run seal" not in recovery
    assert "TRUSTED_ARTIFACT_ID: ${{ steps.recovery.outputs.artifact-id }}" in recovery
    assert "TRUSTED_ARTIFACT_DIGEST: ${{ steps.recovery.outputs.artifact-digest }}" in recovery
    assert "if: needs.candidate.outputs.mode == 'continuation'" in continuation
    assert continuation.count("environment: aca-test-bootstrap") == 1
    assert (continuation.index("continuation-prepare") < continuation.index("actions/upload-artifact@")
            < continuation.index("continuation-complete"))
    assert "TRUSTED_INSPECT_EXECUTION: ${{ steps.inspect.outputs.inspect_execution }}" in continuation
    assert "az acr build" not in continuation and "upgrade" not in continuation
    assert "if: needs.candidate.outputs.mode == 'closeout'" in closeout
    assert closeout.count("environment: aca-test-bootstrap") == 1
    assert closeout.count("actions/checkout@") == 1 and "path: trusted" in closeout
    assert "run: python3 trusted/scripts/azure/aca_bootstrap.py closeout" in closeout
    assert "upload-artifact" not in closeout and "az acr build" not in closeout
    assert "TRUSTED_WORKFLOW_SHA: ${{ needs.candidate.outputs.trusted }}" in closeout


@pytest.mark.parametrize("scenario, error", (
    ("formal", None), ("prerelease", "not_a_formal_release"), ("edited", "not_a_formal_release"),
    ("draft", "not_a_formal_release"), ("push", "not_a_formal_release"), ("moved", "tag_commit_mismatch"),
    ("mutable", "release_changed_or_mutable"), ("diverged", "candidate_not_on_protected_main"),
    ("skipped_ci", "main_ci_job_not_successful"),
))
def test_candidate_requires_current_formal_release_and_ci_on_fixed_main_commit(release_modules, monkeypatch, tmp_path,
                                                                       scenario, error):
    _, gate = release_modules
    tag, sha, main = "v1.4.0", "a" * 40, "b" * 40
    release = {"id": 10, "tag_name": tag, "draft": scenario == "draft", "prerelease": scenario == "prerelease"}
    path = tmp_path / "event.json"
    path.write_text(json.dumps({"repository": {"full_name": gate.REPO}, "release": release,
                                "action": "edited" if scenario == "edited" else "published"}), encoding="utf-8")
    for key, value in {"GITHUB_EVENT_NAME": "push" if scenario == "push" else "release",
                       "GITHUB_EVENT_PATH": str(path), "GITHUB_REF": f"refs/tags/{tag}", "GITHUB_SHA": sha}.items():
        monkeypatch.setenv(key, value)
    api = {
        "/releases/10": release | {"immutable": scenario != "mutable", "published_at": "2026-01-01", "body": notes()},
        f"/git/ref/tags/{tag}": {"object": {"type": "tag", "sha": "c" * 40}},
        f"/git/tags/{'c' * 40}": {"object": {"type": "commit", "sha": main if scenario == "moved" else sha}},
        "/branches/main": {"protected": True, "commit": {"sha": main}},
        f"/compare/{sha}...{main}?per_page=1": {
            "status": "diverged" if scenario == "diverged" else "ahead",
            "base_commit": {"sha": sha}, "merge_base_commit": {"sha": sha},
        },
        f"/actions/workflows/aca-release-ci.yml/runs?head_sha={sha}&event=push&branch=main&per_page=1": {
            "workflow_runs": [{"id": 22, "run_attempt": 1, "path": f"{gate.REPO}/.github/workflows/aca-release-ci.yml@main",
                               "head_sha": sha, "head_branch": "main", "event": "push", "conclusion": "success",
                               "head_repository": {"full_name": gate.REPO}}],
        },
        "/actions/runs/22/attempts/1/jobs?per_page=100": {"jobs": [
            {"name": "Backend checks", "conclusion": "skipped" if scenario == "skipped_ci" else "success"},
            {"name": "Web build", "conclusion": "success"},
        ]},
    }
    monkeypatch.setattr(gate, "github", api.__getitem__)
    if error:
        with pytest.raises(gate.ReleaseError, match=error):
            gate.candidate()
    else:
        selected, plan = gate.candidate()
        assert selected == gate.Candidate(tag, sha, "10")
        assert plan.mode == "maintenance"


@pytest.mark.parametrize(("status", "comment", "reviewer", "attempt", "ok"), (
    ("rejected", "", 5, "1", False),
    ("approved", "", 1, "1", False),
    ("approved", "", 5, "1", True),
    ("approved", "approve 42/1", 5, "2", False),
    ("approved", "approve 42/2", 5, "2", True),
))
@pytest.mark.parametrize("environment", ("aca-test", "aca-test-bootstrap"))
def test_approval_is_independent_and_reused_approval_cannot_unlock_rerun(release_modules, monkeypatch,
                                                                     status, comment, reviewer, attempt, ok, environment):
    _, gate = release_modules
    api = {
        f"/environments/{environment}": {
            "id": 30, "deployment_branch_policy": {"custom_branch_policies": True, "protected_branches": False},
            "can_admins_bypass": False,
            "protection_rules": [{"type": "required_reviewers", "prevent_self_review": True,
                                  "reviewers": [{"type": "User", "reviewer": {"id": uid}} for uid in (1, 5)]}],
        },
        f"/environments/{environment}/deployment-branch-policies?per_page=100": {
            "total_count": 1, "branch_policies": [{"type": "tag", "name": "v*"}],
        },
        f"/actions/runs/42/attempts/{attempt}": {"id": 42, "run_attempt": int(attempt),
                                                "actor": {"id": 1}, "triggering_actor": {"id": 2}},
        "/actions/runs/42/approvals": [{"state": status, "comment": comment, "user": {"type": "User", "id": reviewer},
                                        "environments": [{"id": 30}]}],
    }
    monkeypatch.setattr(gate, "github", api.__getitem__)
    if ok:
        gate.approval("42", attempt, "30", maintenance=False, environment=environment)
    else:
        with pytest.raises(gate.ReleaseError, match="independent_approval_not_proven"):
            gate.approval("42", attempt, "30", maintenance=False, environment=environment)


@pytest.mark.parametrize("scenario", ("rejected", "notes_edited"))
def test_unapproved_or_changed_candidate_never_reaches_azure(
        release_modules, release_target, monkeypatch, scenario):
    aca, gate = release_modules
    target, *_ = release_target
    selected = gate.Candidate("v1.4.0", "a" * 40, "10")
    plan = gate.cutover(notes())
    monkeypatch.setattr(aca, "candidate", lambda: (selected, plan))
    monkeypatch.setattr(aca.sys, "argv", ["aca_release.py", "prepare"])
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", selected.sha)
    monkeypatch.setenv("APPROVAL_NOTES_HASH", plan.notes_hash if scenario == "rejected" else "b" * 64)
    configure_release_environment(monkeypatch, target)

    def rejected(*args, **kwargs):
        raise gate.ReleaseError("independent_approval_not_proven")

    monkeypatch.setattr(aca, "approval", rejected)
    monkeypatch.setattr(aca, "Azure", lambda _: pytest.fail("No Azure before approval"))
    with pytest.raises(SystemExit, match=("independent_approval_not_proven" if scenario == "rejected"
                                         else "approved_candidate_mismatch")):
        aca.main()


@pytest.mark.parametrize("scope", ("other_workflow", "weak_subject", "pinned"))
def test_azure_login_depends_on_actual_pinned_workflow_identity(release_modules, monkeypatch, scope):
    aca, gate = release_modules
    sha = "a" * 40
    ref = f"{gate.WORKFLOW}@{sha}"
    if scope == "other_workflow":
        ref = ref.replace("trusted", "untrusted")
    sub = f"repo:JumpStarGroup@11/copilot_sandbox@22:environment:aca-test:event_name:release:job_workflow_ref:{ref}"
    if scope == "weak_subject":
        sub = sub.split(":event_name")[0]
    claims = {"sub": sub, "iss": "https://token.actions.githubusercontent.com", "aud": "api://AzureADTokenExchange",
              "event_name": "release", "run_id": "42", "run_attempt": "1", "ref": "refs/tags/v1.0.0",
              "job_workflow_sha": sha, "job_workflow_ref": ref, "repository": gate.REPO, "environment": "aca-test"}
    jwt = "mock." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".mock"
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", "https://pipelines.actions.githubusercontent.com/test?x=1")
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "test-only")
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v1.0.0")
    monkeypatch.setattr(aca, "exchange", lambda *a, **kw: (200, {}, json.dumps({"value": jwt}).encode()))
    commands = []
    monkeypatch.setattr(aca, "executable", commands.append)
    target = {"oidc_subject": sub, "client": "client", "tenant": "tenant"}
    if scope == "pinned":
        aca.login(target, sha)
        assert len(commands) == 1 and "--federated-token" in commands[0]
    else:
        with pytest.raises(gate.ReleaseError, match="oidc_claim_mismatch"):
            aca.login(target, sha)
        assert not commands


def test_checkpoint_blocks_in_flight_stale_and_unknown_replays(release_modules, monkeypatch):
    aca, gate = release_modules
    newer = gate.Candidate("v1.10.0", "a" * 40, "2")
    older = gate.Candidate("v1.9.0", "b" * 40, "3")
    interrupted = aca.Checkpoint("upgrade", newer, "42", "1", "1")
    with pytest.raises(gate.ReleaseError, match="stale_release"):
        interrupted.decision(older, "43", "1")
    with pytest.raises(gate.ReleaseError, match="reconciliation_required"):
        interrupted.decision(newer, "42", "2")
    with pytest.raises(gate.ReleaseError, match="reconciliation_required"):
        interrupted.decision(replace(newer, tag="v2.0.0"), "43", "1")
    assert replace(interrupted, stage="retryable").decision(newer, "42", "2") == "resume"
    verified = replace(interrupted, stage="verified", digests=("sha256:" + "d" * 64, "sha256:" + "e" * 64))
    assert aca.Checkpoint.parse(verified.encode()) == verified
    assert verified.decision(newer, "42", "3") == "verify"
    monkeypatch.setattr(aca, "ancestor", lambda previous, desired: False)
    with pytest.raises(gate.ReleaseError, match="stale_release_commit"):
        verified.decision(replace(older, tag="v2.0.0"), "45", "1")


@pytest.fixture
def release_target(release_modules, monkeypatch):
    aca, _ = release_modules
    tenant = "00000000-0000-0000-0000-000000000001"
    scope = f"/subscriptions/{tenant}/resourceGroups/release-test/providers"
    target = {
        "github_environment_id": 30, "client": tenant, "tenant": tenant, "oidc_subject": "synthetic",
        "environment": f"{scope}/Microsoft.App/managedEnvironments/release",
        "registry": f"{scope}/Microsoft.ContainerRegistry/registries/testrelease",
        "log_workspace": "a0000000-0000-0000-0000-000000000002",
        "job": f"{scope}/Microsoft.App/jobs/migration", "mysql_host": "example.mysql.database.azure.com",
        "apps": {name: f"{scope}/Microsoft.App/containerApps/test-{name}" for name in aca.APPS},
    }
    host = "testrelease.azurecr.io"
    identity = f"{scope}/Microsoft.ManagedIdentity/userAssignedIdentities/test-pull"
    records = {
        target["registry"]: {"id": target["registry"], "properties": {"loginServer": host, "adminUserEnabled": False}},
        target["job"]: {
            "id": target["job"], "identity": {"type": "UserAssigned", "userAssignedIdentities": {identity: {}}},
            "properties": {"environmentId": target["environment"], "provisioningState": "Succeeded",
                           "configuration": {"triggerType": "Manual", "replicaRetryLimit": 0, "replicaTimeout": 600,
                                             "manualTriggerConfig": {"parallelism": 1, "replicaCompletionCount": 1},
                                             "secrets": [{"name": "migration-database-url"}],
                                             "registries": [{"identity": identity, "server": host}]},
                           "template": {"containers": [{"name": "migration", "env": [
                               {"name": "DATABASE_URL", "secretRef": "migration-database-url"}],
                           }]}}
        },
        target["job"] + "/executions": {"value": []},
    }
    for (name, path), seed in zip(target["apps"].items(), "abec", strict=True):
        image = aca.image_ref(host, name, "sha256:" + seed * 64)
        revision = f"test-{name}--baseline"
        template = {"containers": [{"name": name, "image": image}], "scale": {"minReplicas": 2}}
        container = template["containers"][0]
        if name != "web":
            container["env"] = [{"name": "ACA_RELEASE_GATE_REQUIRED", "value": "true"},
                                {"name": "CONDITIONAL_KEEPALIVE_ENABLED", "value": "false"}]
        if name in aca.BACKGROUND:
            container["probes"] = [{"type": kind, "httpGet": {"path": "/readyz", "port": 8081}}
                                   for kind in ("Startup", "Readiness")]
        records[path] = {"id": path, "properties": {
            "environmentId": target["environment"], "provisioningState": "Succeeded", "runningStatus": "Running",
            "configuration": {"activeRevisionsMode": "Single", "ingress": None if name in aca.BACKGROUND else {
                "external": name == "web", "allowInsecure": False, "fqdn": "web.example.azurecontainerapps.io",
            }},
            "latestRevisionName": revision, "latestReadyRevisionName": revision, "template": template,
        }}
        records[path + "/revisions"] = {"value": [{"name": revision, "properties": {
            "active": True, "provisioningState": "Provisioned", "runningState": "Running", "replicas": 2,
            "trafficWeight": 100, "healthState": "Healthy", "template": template,
        }}]}
    tag_path = target["apps"]["web"] + "/providers/Microsoft.Resources/tags/default"
    records[tag_path] = {"properties": {"tags": {}}}
    writes, probes = [], []

    def arm(self, path, version=aca.APP_API, *, method="GET", payload=None):
        if method != "GET":
            writes.append((path, method, payload))
            assert path == tag_path and payload["operation"] == "Merge"
            records[path]["properties"]["tags"].update(payload["properties"]["tags"])
        return records[path]

    def exchange(url, **kwargs):
        assert url in {"https://web.example.azurecontainerapps.io/", "https://web.example.azurecontainerapps.io/api/health"}
        probes.append(url)
        return 200, {}, b'{"status":"ok","database":"ok"}'

    monkeypatch.setattr(aca.Azure, "arm", arm)
    monkeypatch.setattr(aca, "exchange", exchange)
    return target, records, records[tag_path]["properties"]["tags"], writes, probes


@pytest.mark.parametrize("name", ("api", "web"))
@pytest.mark.parametrize(("ports", "valid"), (
    (None, True),
    ([], True),
    ([{"external": False}], True),
    ([{"external": True}], False),
    ([{}], False),
    (["invalid"], False),
    ({}, False),
    (False, False),
))
def test_app_validates_nullable_additional_port_mappings(release_modules, release_target, name, ports, valid):
    aca, _ = release_modules
    target, records, *_ = release_target
    props = records[target["apps"][name]]["properties"]
    props["configuration"]["ingress"]["additionalPortMappings"] = ports
    az = aca.Azure(target)

    if valid:
        assert az.app(name) is props
    else:
        with pytest.raises(aca.ReleaseError, match=f"{name}_topology_changed"):
            az.app(name)


def test_split_environment_configuration_reconstructs_existing_target(release_modules, release_target, monkeypatch):
    aca, _ = release_modules
    target, *_ = release_target
    configure_release_environment(monkeypatch, target)

    assert aca.release_target_from_environment() == target


@pytest.mark.parametrize(("key", "value", "error"), (
    ("ACA_RELEASE_AZURE_TENANT_ID", "", "release_config_missing"),
    ("ACA_RELEASE_OIDC_SUBJECT", "   ", "release_config_missing"),
    ("ACA_RELEASE_GITHUB_ENVIRONMENT_ID", "not-a-number", "release_config_invalid"),
    ("ACA_RELEASE_AZURE_CLIENT_ID", "not-a-guid", "release_config_invalid"),
    ("ACA_RELEASE_REGISTRY_ID", "synthetic-invalid-value", "release_config_invalid"),
    ("ACA_RELEASE_LOG_WORKSPACE_ID", "synthetic-not-a-workspace-guid", "release_config_invalid"),
    ("ACA_RELEASE_MYSQL_HOST", "synthetic-invalid-value", "release_config_invalid"),
    ("ACA_RELEASE_OIDC_SUBJECT", "synthetic\ninvalid", "release_config_invalid"),
))
def test_split_environment_configuration_rejects_missing_or_invalid_values_without_echo(
        release_modules, release_target, monkeypatch, key, value, error):
    aca, _ = release_modules
    target, *_ = release_target
    configure_release_environment(monkeypatch, target)
    monkeypatch.setenv(key, value)

    with pytest.raises(aca.ReleaseError, match=error) as failure:
        aca.release_target_from_environment()
    assert key in str(failure.value)
    assert not value or value not in str(failure.value)


@pytest.mark.parametrize("key", (
    "ACA_RELEASE_GITHUB_ENVIRONMENT_ID", "ACA_RELEASE_AZURE_CLIENT_ID", "ACA_RELEASE_AZURE_TENANT_ID",
    "ACA_RELEASE_OIDC_SUBJECT", "ACA_RELEASE_ACA_ENVIRONMENT_ID", "ACA_RELEASE_REGISTRY_ID",
    "ACA_RELEASE_MIGRATION_JOB_ID", "ACA_RELEASE_LOG_WORKSPACE_ID",
    "ACA_RELEASE_API_ID", "ACA_RELEASE_WORKER_ID", "ACA_RELEASE_KEEPALIVE_ID",
    "ACA_RELEASE_WEB_ID", "ACA_RELEASE_MYSQL_HOST",
))
def test_each_split_environment_value_is_required(release_modules, release_target, monkeypatch, key):
    aca, _ = release_modules
    target, *_ = release_target
    configure_release_environment(monkeypatch, target)
    monkeypatch.delenv(key)

    with pytest.raises(aca.ReleaseError, match=f"release_config_missing_{key}"):
        aca.release_target_from_environment()


def test_legacy_json_does_not_fallback_when_split_configuration_is_missing(
        release_modules, release_target, monkeypatch):
    aca, _ = release_modules
    target, *_ = release_target
    configure_release_environment(monkeypatch, target)
    for key in aca.RELEASE_CONFIG_KEYS.values():
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ACA_RELEASE_TARGET", json.dumps(target))

    with pytest.raises(aca.ReleaseError, match="release_config_missing_ACA_RELEASE_GITHUB_ENVIRONMENT_ID"):
        aca.release_target_from_environment()


@pytest.mark.parametrize(("scenario", "error"), (
    ("initial", None), ("closed", None), ("changed_after_prepare", "api_baseline_changed"),
    ("unready_after_prepare", "worker_baseline_not_ready"),
    ("verified_drift", "api_baseline_changed"), ("floating_tag", "image_not_immutable"),
    ("wrong_repository", "api_baseline_changed"), ("no_checkpoint", "checkpoint_missing_or_invalid"),
))
def test_new_release_uses_only_an_authorized_healthy_baseline(release_modules, release_target, monkeypatch,
                                                            tmp_path, scenario, error):
    aca, gate = release_modules
    target, records, tags, writes, probes = release_target
    plan = gate.cutover(notes("same_head", "same_head", "rolling"))
    selected = gate.Candidate("v2.0.0", "b" * 40, "22")
    previous = gate.Candidate("-", "a" * 40, "0") if scenario == "initial" else gate.Candidate("v1.0.0", "a" * 40, "21")
    cp = aca.Checkpoint("closed", previous, "0", "0", "0") if scenario == "initial" else (
        aca.Checkpoint("closed", previous, "41", "1", "1"))
    if scenario == "verified_drift":
        cp = replace(cp, stage="verified", digests=("sha256:" + "d" * 64, "sha256:" + "c" * 64))
    if scenario != "no_checkpoint":
        tags[aca.KEY] = cp.encode()
    container = records[target["apps"]["api"]]["properties"]["template"]["containers"][0]
    if scenario == "floating_tag":
        container["image"] = container["image"].split("@")[0] + ":latest"
    if scenario == "wrong_repository":
        container["image"] = container["image"].replace("sandbox-backend", "other")
    manifest_path = tmp_path / "manifest.json"
    configure_release_environment(monkeypatch, target)
    for key, value in {"APPROVAL_CANDIDATE_SHA": selected.sha, "APPROVAL_NOTES_HASH": plan.notes_hash,
                       "TRUSTED_ARTIFACT_ID": "7",
                       "TRUSTED_ARTIFACT_DIGEST": "e" * 64}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(aca, "candidate", lambda: (selected, plan))
    monkeypatch.setattr(aca, "approval", lambda run, attempt, env, **kwargs: None)
    monkeypatch.setattr(aca, "ancestor", lambda before, after: (before, after) == (previous.sha, selected.sha))
    proposed = {"backend": "sha256:" + "8" * 64, "web": "sha256:" + "9" * 64}
    builds, releases = [], []
    monkeypatch.setattr(aca, "images", lambda *args: builds.append(args) or proposed)
    monkeypatch.setattr(aca.Publish, "finish", lambda self, *args, **kwargs: releases.append((args, kwargs)))
    monkeypatch.setattr(aca.sys, "argv", ["aca_release.py", "prepare", "--manifest", str(manifest_path)])
    if error and not scenario.endswith("_after_prepare"):
        with pytest.raises(SystemExit, match=error):
            aca.main()
        assert not writes and not builds and not manifest_path.exists()
        return
    aca.main()
    assert len(builds) == 1 and len(probes) == 2 and aca.Checkpoint.parse(tags[aca.KEY]).stage == "reserved"
    manifest = json.loads(manifest_path.read_bytes())
    assert manifest["base"] == {name: "sha256:" + seed * 64 for name, seed in zip(aca.APPS, "abec", strict=True)}
    assert set(manifest) == {"protocol", "candidate", "run", "attempt", "digests", "base", "plan"}
    monkeypatch.setattr(aca, "download_manifest", lambda cp, **kwargs: manifest)
    monkeypatch.setattr(aca.sys, "argv", ["aca_release.py", "deploy", "--manifest", str(manifest_path)])
    if error:
        if scenario == "changed_after_prepare":
            container["image"] = aca.image_ref("testrelease.azurecr.io", "api", "sha256:" + "0" * 64)
        else:
            records[target["apps"]["worker"] + "/revisions"]["value"][0]["properties"]["replicas"] = 0
        with pytest.raises(SystemExit, match=error):
            aca.main()
        assert not releases
    else:
        aca.main()
        assert len(probes) == 4 and len(releases) == 1
        assert releases[0][1] == {"verify_attempt": None, "resume": False}
    assert aca.Checkpoint.parse(tags[aca.KEY]).stage == "images"
    assert len(writes) == 2


@pytest.mark.parametrize("unrelated", (False, True))
def test_retryable_uses_original_manifest_even_when_apps_are_stopped(release_modules, release_target, monkeypatch,
                                                                     unrelated):
    aca, gate = release_modules
    target, records, tags, writes, probes = release_target
    selected = gate.Candidate("v2.0.0", "b" * 40, "22")
    plan = gate.cutover(notes("same_head", "same_head"))
    digest = "sha256:" + "d" * 64
    tags[aca.KEY] = aca.Checkpoint("retryable", selected, "42", "1", "1", manifest_digest=digest).encode()
    proposed = {"backend": "sha256:" + "8" * 64, "web": "sha256:" + "9" * 64}
    manifest = {"digests": proposed, "base": {n: "sha256:" + s * 64 for n, s in zip(aca.APPS, "abec", strict=True)},
                "plan": [plan.mode, plan.source, plan.target]}
    for path in target["apps"].values():
        records[path]["properties"]["runningStatus"] = "Stopped"
    if unrelated:
        unrelated_image = aca.image_ref("testrelease.azurecr.io", "api", "sha256:" + "0" * 64)
        revision = records[target["apps"]["api"] + "/revisions"]["value"][0]
        revision["properties"]["template"] = {"containers": [{"name": "api", "image": unrelated_image}]}
    configure_release_environment(monkeypatch, target)
    for key, value in {"GITHUB_RUN_ATTEMPT": "2", "APPROVAL_CANDIDATE_SHA": selected.sha,
                       "APPROVAL_NOTES_HASH": plan.notes_hash}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(aca, "candidate", lambda: (selected, plan))
    monkeypatch.setattr(aca, "approval", lambda *args, **kwargs: None)
    def download(cp, *, expected_digest):
        assert expected_digest == digest and cp.manifest_attempt == "1"
        return manifest

    monkeypatch.setattr(aca, "download_manifest", download)
    reused, finished = [], []
    monkeypatch.setattr(aca, "images", lambda *args, prior: reused.append(prior))
    monkeypatch.setattr(aca.Publish, "finish", lambda self, desired, plan, **kwargs: finished.append((desired, kwargs)))
    monkeypatch.setattr(aca.sys, "argv", ["aca_release.py", "deploy"])
    if unrelated:
        with pytest.raises(SystemExit, match="api_baseline_changed"):
            aca.main()
        assert not writes and not reused and not finished
    else:
        aca.main()
        assert reused == [proposed]
        assert finished == [({name: aca.image_ref("testrelease.azurecr.io", name, proposed[
            "web" if name == "web" else "backend"]) for name in aca.APPS}, {"verify_attempt": None, "resume": True})]
        assert aca.Checkpoint.parse(tags[aca.KEY]).attempt == "2"
    assert not probes


@pytest.mark.parametrize("changed", ("worker_ingress", "web_http", "job_identity", "job_secret", "job_null_secrets"))
def test_release_rejects_changes_to_critical_target_settings(release_modules, release_target, changed):
    aca, gate = release_modules
    target, records, _, writes, _ = release_target
    az = aca.Azure(target)
    job = records[target["job"]]["properties"]
    if changed == "job_identity":
        job["configuration"]["registries"][0]["identity"] = "system"
    elif changed == "job_secret":
        job["template"]["containers"][0]["env"][0]["secretRef"] = "other"
    elif changed == "job_null_secrets":
        job["configuration"]["secrets"] = None
    else:
        role = {"worker_ingress": "worker", "web_http": "web"}[changed]
        settings = records[target["apps"][role]]["properties"]["configuration"]
        settings["ingress"] = {"external": True, "allowInsecure": True}
        with pytest.raises(gate.ReleaseError, match=f"{role}_topology_changed"):
            az.app(role)
        return
    with pytest.raises(gate.ReleaseError, match="unsafe_migration_"):
        az.job_template()
    assert not writes


@pytest.mark.parametrize("scenario", ("migrate", "rolling", "rerun", "migration_unknown", "not_idle", "probe_failed"))
def test_release_writes_only_safe_phases_and_reports_verified_after_four_apps(release_modules, monkeypatch, scenario):
    aca, gate = release_modules
    selected = gate.Candidate("v1.2.3", "a" * 40, "21")
    source, target = "older_head", "current_head"
    desired = {name: f"repo/{name}@sha256:" + ("b" if name == "web" else "a") * 64 for name in aca.APPS}
    plan = gate.cutover(notes(target if scenario == "rolling" else source, target,
                              "rolling" if scenario == "rolling" else "maintenance"))
    cp = aca.Checkpoint("reserved", selected, "42", "1", "2" if scenario == "rerun" else "1")
    monkeypatch.setattr(aca.time, "sleep", lambda _: None)
    events = []
    summary_records = []
    monkeypatch.setattr(aca, "summary", summary_records.append)

    class FakeAzure:
        revision = dict.fromkeys(aca.APPS, "old")
        images = dict.fromkeys(aca.APPS, "old")
        running = dict.fromkeys(aca.APPS, scenario != "rerun")
        head = target if scenario in {"rolling", "rerun"} else source
        gate = "fenced" if scenario == "rerun" else "open"
        checkpoint = cp

        def record(self, previous, current):
            assert previous == self.checkpoint
            events.append(("record", current.stage))
            self.checkpoint = current
            return current

        def migration(self, image, action, correlation, sha, expected):
            assert self.checkpoint.stage == action
            assert image == desired["api"]
            assert sha == selected.sha
            events.append(("job", action))
            if action == "inspect":
                result = "schema_current" if self.head == target else "migration_pending"
            elif action == "drain":
                assert self.gate == "open" and all(self.running.values())
                self.gate = result = "draining"
            elif action == "fence":
                assert self.gate == "draining" and all(self.running.values())
                assert expected == self.head
                if scenario == "not_idle":
                    result = "busy"
                else:
                    self.gate = result = "fenced"
            elif action == "reopen":
                assert self.gate == "fenced" and all(self.running.values())
                assert expected == target
                self.gate, result = "open", "opened"
            else:
                assert self.gate == "fenced" and not any(self.running.values())
                if scenario == "migration_unknown":
                    raise gate.ReleaseError("migration_outcome_unknown")
                result = "migrated"
            output = {"source": self.head, "target": target, "result": result, "gate": self.gate}
            if action == "upgrade":
                self.head = target
            return output

        def app(self, name):
            return {"template": {"containers": [{"image": self.images[name]}]},
                    "latestRevisionName": self.revision[name]}

        def app_state(self, name):
            return "Running" if self.running[name] else "Stopped"

        def ready(self, name, image, *, run):
            if self.running[name] and self.images[name] == image and self.revision[name].startswith(f"{name}--r{run}-"):
                return image, self.revision[name]
            return None

        def stopped(self, name):
            return True if not self.running[name] else None

        def lifecycle(self, name, action):
            assert self.checkpoint.stage == f"{action}-{name}"
            events.append((action, name))
            self.running[name] = action == "start"

        def update(self, name, image, suffix):
            assert self.checkpoint.stage == f"update-{name}"
            assert self.head == target
            events.append(("update", name))
            self.images[name] = image
            self.revision[name] = f"{name}--{suffix}"

        def probes(self):
            events.append(("probes", "all"))
            assert all(self.running.values())
            if scenario == "probe_failed":
                raise gate.ReleaseError("api_or_database_unhealthy")

    azure = FakeAzure()
    if scenario == "rerun":
        azure.images["api"], azure.revision["api"], azure.running["api"] = desired["api"], "api--r42-a1", True
    publish = aca.Publish(azure, cp)
    if scenario in {"migration_unknown", "not_idle", "probe_failed"}:
        with pytest.raises(gate.ReleaseError):
            publish.finish(desired, plan)
        assert azure.checkpoint.stage != "verified"
        assert not any("**Verified**" in message for message in summary_records)
        if scenario != "probe_failed":
            assert not any(action in {"update", "start", "probes"} for action, _ in events)
        if scenario == "not_idle":
            assert ("stop", "worker") not in events and ("job", "upgrade") not in events
        return
    publish.finish(desired, plan, resume=scenario == "rerun")
    assert [name for action, name in events if action == "update"] == list(aca.APPS[scenario == "rerun":])
    assert (("job", "upgrade") in events) == (scenario == "migrate")
    assert [name for action, name in events if action == "job"] == {
        "rolling": ["inspect"], "rerun": ["inspect", "reopen"],
        "migrate": ["inspect", "drain", "fence", "upgrade", "reopen"],
    }[scenario]
    assert events[-2:] == [("probes", "all"), ("record", "verified")]
    assert all(any(f"`{name}`:" in msg for msg in summary_records) for name in aca.APPS)


@pytest.mark.parametrize(("evidence", "error"), [
    (("schema_current", "open", "current_head", "current_head"), None),
    (("schema_current", "fenced", "current_head", "current_head"), "verified_release_gate_not_open"),
    (("schema_current", "draining", "current_head", "current_head"), "verified_release_gate_not_open"),
    (("migration_pending", "open", "older_head", "current_head"), "verified_release_schema_mismatch"),
    (("schema_current", "open", "other_head", "other_head"), "verified_release_schema_mismatch"),
    (None, "migration_outcome_unknown"),
])
def test_verified_release_rechecks_database_without_replaying_cutover(release_modules, monkeypatch, evidence, error):
    aca, gate = release_modules
    selected = gate.Candidate("v1.2.3", "a" * 40, "21")
    backend, web = ("sha256:" + letter * 64 for letter in "ab")
    cp = aca.Checkpoint("verified", selected, "42", "1", "2", (backend, web))
    plan = gate.cutover(notes("older_head", "current_head", "maintenance"))
    desired = {name: aca.image_ref("test.azurecr.io", name, digest)
               for name, digest in cp.verified_baseline().items()}
    events, summaries = [], []
    monkeypatch.setattr(aca, "summary", summaries.append)

    class FakeAzure:
        def migration(self, image, action, correlation, sha):
            events.append(action)
            assert (image, action, correlation, sha) == (desired["api"], "inspect", "42-3-inspect", selected.sha)
            if evidence is None:
                raise gate.ReleaseError("migration_outcome_unknown")
            return dict(zip(("result", "gate", "source", "target"), evidence, strict=True))

        def probes(self):
            events.append("probes")

        def ready(self, name, image, *, run):
            assert image == desired[name] and run == "42"
            events.append(name)
            return image, f"{name}--r42-a2"

    publish = aca.Publish(FakeAzure(), cp)
    if error:
        with pytest.raises(gate.ReleaseError, match=error):
            publish.finish(desired, plan, verify_attempt="3")
        assert events == ["inspect"]
        assert not any("**Verified**" in message for message in summaries)
    else:
        publish.finish(desired, plan, verify_attempt="3")
        assert events == ["inspect", "probes", *aca.APPS]
        assert any("**Verified**" in message for message in summaries)
    assert publish.checkpoint == cp


def test_job_override_cannot_change_persistent_job_or_receive_database_password(release_modules, monkeypatch):
    aca, _ = release_modules
    az = aca.Azure.__new__(aca.Azure)
    az.target = {"mysql_host": "sample.mysql.database.azure.com"}
    az.job = "/jobs/release"
    az.job_template = lambda: {"resources": {"cpu": 0.25, "memory": "0.5Gi"}}
    az.assert_job_idle = lambda: None
    az.job_result = lambda *args: {"result": "schema_current"}
    calls = []

    def arm(path, *, method="GET", payload=None):
        calls.append((path, method, payload))
        if payload:
            return {"name": "job-001", "id": "/jobs/release/executions/job-001"}
        return {"id": path, "properties": {"status": "Succeeded", "template": calls[0][2]}}

    monkeypatch.setattr(az, "arm", arm)
    az.migration("test@sha256:" + "3" * 64, "inspect", "42-1-inspect", "a" * 40)
    assert [(path, method) for path, method, _ in calls] == [
        ("/jobs/release/start", "POST"), ("/jobs/release/executions/job-001", "GET"),
    ]
    template, = calls[0][2]["containers"]
    assert template["env"][0] == {"name": "DATABASE_URL", "secretRef": "migration-database-url"}
    assert template["args"] == ["inspect", "42-1-inspect", "a" * 40]


def test_aca_ready_requires_the_actual_active_revision_digest_and_worker_replica(release_modules):
    aca, _ = release_modules
    az = aca.Azure.__new__(aca.Azure)
    image = "test@sha256:" + "a" * 64
    actual = {"containers": [{"image": image}]}
    revision = "worker--r42-a1"
    az.app = lambda _: {"runningStatus": "Running", "latestRevisionName": revision, "template": actual,
                        "latestReadyRevisionName": revision}
    active = {"active": True, "provisioningState": "Provisioned", "runningState": "Running", "replicas": 0,
              "healthState": "Healthy",
              "template": {"containers": [{"image": "test@sha256:" + "b" * 64}]}}
    az.revisions = lambda _: [{"name": revision, "properties": active}]
    assert az.ready("worker", image, run="42") is None
    active["replicas"] = 1
    assert az.ready("worker", image, run="42") is None
    active["template"] = actual
    assert az.ready("worker", image, run="42") == (image, revision)
    assert az.ready("worker", image, run="99") is None
    assert az.ready("worker", image, revision_name=revision) == (image, revision)
    assert az.ready("worker", image, revision_name="worker--unexpected") is None


def test_web_cold_probe_never_wakes_unverified_route(release_modules, monkeypatch):
    aca, _ = release_modules
    az = aca.Azure.__new__(aca.Azure)
    desired = "test@sha256:" + "a" * 64
    template = {"containers": [{"image": desired}]}
    revision = "web--r42-a1"
    az.app = lambda _: {
        "runningStatus": "Running", "latestRevisionName": revision, "latestReadyRevisionName": revision,
        "template": template, "configuration": {"ingress": {"fqdn": "web.test.azurecontainerapps.io"}},
    }
    active = {"active": True, "provisioningState": "Provisioned", "runningState": "ScaleToZero",
              "replicas": 0, "template": template, "trafficWeight": 0}
    az.revisions = lambda _: [{"name": revision, "properties": active}]
    calls = []
    monkeypatch.setattr(aca, "exchange", lambda url, **kwargs: calls.append(url))
    assert az.ready("web", desired, run="42") is None and not calls
    active["trafficWeight"] = 100
    assert az.ready("web", desired, run="42") is None
    assert calls == ["https://web.test.azurecontainerapps.io/healthz"]
    active.update(replicas=1, runningState="Running", healthState="Healthy")
    assert az.ready("web", desired, run="42") == (desired, revision)


def test_v2_verified_checkpoint_binds_keepalive_and_rejects_v1(release_modules):
    aca, gate = release_modules
    candidate = gate.Candidate("v" + ".".join(["9" * 10] * 3), "a" * 40, "9" * 20)
    backend, web = ("sha256:" + ch * 64 for ch in "bd")
    checkpoint = aca.Checkpoint("verified", candidate, "9" * 20, "9" * 10, "9" * 10, (backend, web))
    encoded = checkpoint.encode()
    assert len(encoded) <= 256
    assert aca.Checkpoint.parse(encoded).verified_baseline() == {
        "api": backend, "worker": backend, "keepalive": backend, "web": web,
    }
    with pytest.raises(gate.ReleaseError, match="checkpoint_missing_or_invalid"):
        aca.Checkpoint.parse("1" + encoded[1:])


def test_update_patches_only_revision_template_and_preserves_existing_settings(release_modules):
    aca, _ = release_modules
    az = aca.Azure.__new__(aca.Azure)
    az.apps = {"api": "/apps/api"}
    template = {"containers": [{"name": "api", "image": "old", "env": [{"name": "X", "secretRef": "x"}]}],
                "scale": {"minReplicas": 1}, "revisionSuffix": "old"}
    az.app = lambda _: {"template": template, "configuration": {"ingress": {"external": False}}}
    writes = []
    az.arm = lambda path, **request: writes.append((path, request))
    az.update("api", "next", "r42-a1")
    assert writes == [("/apps/api", {"method": "PATCH", "payload": {"properties": {"template": {
        "containers": [{"name": "api", "image": "next", "env": [{"name": "X", "secretRef": "x"}]}],
        "scale": {"minReplicas": 1}, "revisionSuffix": "r42-a1",
    }}}})]


@pytest.mark.parametrize(("scenario", "error"), (
    ("idle", None),
    ("busy", "legacy_work_busy"),
    ("partial_gate", "legacy_gate_already_present"),
    ("later_column", "legacy_schema_structure_mismatch"),
    ("later_view", "legacy_later_schema_present"),
    ("missing_index", "legacy_schema_structure_mismatch"),
    ("wrong_revision", "unrecognized_schema"),
))
def test_legacy_preflight_is_read_only_and_never_claims_old_writers_are_drained(tmp_path, monkeypatch, scenario, error):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(config, "0004_pat_credential")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            if scenario == "busy":
                connection.execute(text(
                    "INSERT INTO users (id, github_id, login, session_version, copilot_auth_status, created_at, updated_at) "
                    "VALUES (1, 42, 'test-user', 1, 'not_connected', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
                connection.execute(text(
                    "INSERT INTO sandbox_requests (id, user_id, sandbox_type, purpose, status, created_at, updated_at) "
                    "VALUES (1, 1, 'copilot', 'preflight', 'approved', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
                connection.execute(text(
                    "INSERT INTO sandbox_resources (id, request_id, owner_user_id, environment_name, "
                    "provisioning_status, lifecycle_status, readiness_status, operation_type, attempt_count, "
                    "created_at, updated_at) VALUES ('resource', 1, 1, 'test', 'completed', 'running', "
                    "'ready', 'stop', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
            elif scenario == "partial_gate":
                connection.execute(text("CREATE TABLE aca_release_gate (id INTEGER PRIMARY KEY)"))
            elif scenario == "later_column":
                connection.execute(text("ALTER TABLE sandbox_resources ADD COLUMN pat_updated_at DATETIME"))
            elif scenario == "later_view":
                connection.execute(text("CREATE VIEW wechat_instances AS SELECT 1 AS id"))
            elif scenario == "missing_index":
                connection.execute(text("DROP INDEX ix_sandbox_resources_claim"))
            elif scenario == "wrong_revision":
                connection.execute(text("UPDATE alembic_version SET version_num = 'unknown'"))

        @event.listens_for(engine, "before_cursor_execute")
        def prevent_target_writes(_conn, _cursor, statement, _parameters, _context, _executemany):
            assert statement.lstrip().upper().startswith(("SELECT", "PRAGMA", "WITH"))

        with engine.connect() as connection:
            if error:
                with pytest.raises(cloud_release.ReleaseMigrationError, match=error):
                    cloud_release.migrate(connection, config, "preflight", "", "42:" + "a" * 40)
            else:
                result = cloud_release.migrate(connection, config, "preflight", "", "42:" + "a" * 40)
                assert result == {"source": "0004_pat_credential", "target": "0009_keepalive_rules",
                                  "result": "legacy_snapshot_unfenced"}
    finally:
        engine.dispose()


def test_legacy_preflight_job_reports_correlated_unfenced_result(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'legacy-cli.db'}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("MYSQL_HOST", "mysql.example")
    command.upgrade(config, "0004_pat_credential")
    monkeypatch.setattr(cloud_release, "database_url", lambda user: url)
    monkeypatch.setattr("sys.argv", ["cloud_release", "preflight", "42-1-preflight", "a" * 40])

    cloud_release.main()

    line = capsys.readouterr().out.strip()
    assert line.startswith("ACA_RELEASE ")
    assert json.loads(line.removeprefix("ACA_RELEASE ")) == {
        "correlation": "42-1-preflight", "action": "preflight", "source": "0004_pat_credential",
        "target": "0009_keepalive_rules", "result": "legacy_snapshot_unfenced",
    }


@pytest.fixture
def bootstrap_module(release_modules):
    import aca_bootstrap
    return aca_bootstrap


@pytest.fixture
def bootstrap_target(bootstrap_module, release_target, monkeypatch):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    target, records, _, writes, _ = release_target
    scope = target["apps"]["worker"].split("/providers/")[0]
    identity = scope + "/providers/Microsoft.ManagedIdentity/userAssignedIdentities/keepalive"
    records.pop(target["apps"]["keepalive"])
    records.pop(target["apps"]["keepalive"] + "/revisions")
    for name in bootstrap.OLD_APPS:
        record = records[target["apps"][name]]
        record["location"] = "test-region"
        record["identity"] = {"type": "UserAssigned", "userAssignedIdentities": {
            scope + f"/providers/Microsoft.ManagedIdentity/userAssignedIdentities/{name}": {},
        }}
        if name != "worker":
            record["properties"]["configuration"]["ingress"]["targetPort"] = 8080 if name == "web" else 5000
        container = aca.single(record["properties"]["template"])
        container["env"] = [{"name": "DATABASE_URL", "secretRef": "existing-database"},
                            {"name": "PRESERVE_SETTING", "value": "original"}]
        if name != "web":
            container["env"].extend({"name": setting, "value": "original-" + setting}
                                    for setting in bootstrap.AZURE_SETTINGS)
        if name == "worker":
            container.pop("probes")
    records[identity] = {"id": identity, "properties": {
        "tenantId": target["tenant"], "clientId": target["tenant"], "principalId": target["tenant"],
    }}
    original_arm = aca.Azure.arm

    def arm(self, path, version=aca.APP_API, *, method="GET", payload=None):
        if method == "GET":
            return original_arm(self, path, version)
        writes.append((path, method, json.loads(json.dumps(payload))))
        if method == "PUT":
            records[path] = json.loads(json.dumps(payload)) | {"id": path}
            records[path]["properties"].update(provisioningState="Succeeded", runningStatus="Running")
            records[path + "/revisions"] = {"value": [{"properties": {"replicas": 1}}]}
        elif method == "POST" and path.endswith("/stop"):
            app = path.removesuffix("/stop")
            records[app]["properties"]["runningStatus"] = "Stopped"
            for revision in records[app + "/revisions"]["value"]:
                revision["properties"]["replicas"] = 0
        elif method == "PATCH":
            records[path]["properties"]["template"] = payload["properties"]["template"]
        else:
            pytest.fail(f"Unexpected bootstrap ARM operation: {method}")
        return {}

    monkeypatch.setattr(bootstrap.BootstrapAzure, "arm", arm)
    monkeypatch.setattr(bootstrap.BootstrapAzure, "optional_app", lambda self, name: records.get(self.apps[name]))
    az = bootstrap.BootstrapAzure(target, identity, "aca-test")
    return az, records, writes


def test_bootstrap_legacy_baseline_accepts_null_web_secret_metadata(bootstrap_module, bootstrap_target):
    az, records, writes = bootstrap_target
    config = records[az.apps["web"]]["properties"]["configuration"]
    config["secrets"] = None
    digests, _ = az.legacy_baseline()
    assert set(digests) == set(bootstrap_module.OLD_APPS)
    assert not writes
    config["secrets"] = {}
    with pytest.raises(bootstrap_module.ReleaseError, match="invalid_secret_metadata"):
        az.legacy_baseline()


@pytest.mark.parametrize("scenario", (
    "valid", "missing_secret", "null_secrets", "replica", "environment", "tag", "scale", "identity", "secret_value",
))
def test_bootstrap_shell_has_no_business_credentials_or_ingress_and_requires_confirmed_stop(
        bootstrap_module, bootstrap_target, scenario):
    bootstrap = bootstrap_module
    az, records, writes = bootstrap_target
    image = bootstrap.release.image_ref(az.registry_host, "keepalive", "sha256:" + "d" * 64)
    az.create_shell(image, "42")
    creation = next(payload for _, method, payload in writes if method == "PUT")
    assert creation["properties"]["configuration"]["secrets"] == []
    assert creation["properties"]["configuration"]["ingress"] is None
    assert bootstrap.release.single(creation["properties"]["template"])["env"] == []
    assert any(path.endswith("/stop") for path, _, _ in writes)
    record = records[az.apps["keepalive"]]
    props = record["properties"]
    props["configuration"]["secrets"] = [{"name": "app-database-url"}]
    if scenario == "missing_secret":
        props["configuration"]["secrets"] = []
    elif scenario == "null_secrets":
        props["configuration"]["secrets"] = None
        az.assert_shell(image, require_secret=False)
    elif scenario == "replica":
        records[az.apps["keepalive"] + "/revisions"]["value"][0]["properties"]["replicas"] = 1
    elif scenario == "environment":
        bootstrap.release.single(props["template"])["env"] = [{"name": "DATABASE_URL", "secretRef": "app-database-url"}]
    elif scenario == "tag":
        record["tags"]["bootstrap-run"] = "43"
    elif scenario == "scale":
        props["template"]["scale"]["maxReplicas"] = 2
    elif scenario == "identity":
        record["identity"]["userAssignedIdentities"] = {}
    elif scenario == "secret_value":
        props["configuration"]["secrets"][0]["value"] = "must-not-be-read"
    if scenario == "valid":
        az.assert_shell(image, require_secret=True)
        with pytest.raises(bootstrap.ReleaseError, match="keepalive_already_exists"):
            az.create_shell(image, "42")
    else:
        with pytest.raises(bootstrap.ReleaseError, match="keepalive_shell_or_secret_not_ready|unexpected_secret_value"):
            az.assert_shell(image, require_secret=True)


@pytest.mark.parametrize("name", ("api", "worker", "keepalive", "web"))
def test_bootstrap_configuration_preserves_secrets_identity_network_and_other_application_settings(
        bootstrap_module, bootstrap_target, name):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    az, records, writes = bootstrap_target
    image = aca.image_ref(az.registry_host, name, "sha256:" + "d" * 64)
    if name == "keepalive":
        az.create_shell(image, "42")
        records[az.apps[name]]["properties"]["configuration"]["secrets"] = [{"name": "app-database-url"}]
    original = json.loads(json.dumps(records[az.apps[name]]))
    az.configure(name, image, "r42-a1", az.target["tenant"])
    path, method, patch = writes[-1]
    assert path == az.apps[name] and method == "PATCH"
    assert set(patch) == {"properties"} and set(patch["properties"]) == {"template"}
    assert records[path]["identity"] == original["identity"]
    assert records[path]["properties"]["configuration"] == original["properties"]["configuration"]
    props = az.app(name)
    container = aca.single(props["template"])
    assert container["image"] == image
    env = {item["name"]: item for item in container["env"]}
    if name == "keepalive":
        assert env["DATABASE_URL"] == {"name": "DATABASE_URL", "secretRef": "app-database-url"}
        assert env["AZURE_MANAGED_IDENTITY_CLIENT_ID"]["value"] == az.target["tenant"]
        assert container["command"] == ["python", "-m", "backend.keepalive"]
        assert "PRESERVE_SETTING" not in env
        assert all(env[setting]["value"] == "original-" + setting for setting in bootstrap.AZURE_SETTINGS)
    else:
        assert env["PRESERVE_SETTING"]["value"] == "original"
        assert env["DATABASE_URL"]["secretRef"] == "existing-database"
    if name != "web":
        assert env["ACA_RELEASE_GATE_REQUIRED"]["value"] == "true"
        assert env["CONDITIONAL_KEEPALIVE_ENABLED"]["value"] == "false"
        assert env["DATABASE_TLS_REQUIRED"]["value"] == "true"


@pytest.mark.parametrize("phase", ("prepare", "seal", "complete", "recovery-prepare", "recovery-complete"))
def test_bootstrap_has_no_azure_access_before_independent_approval(
        bootstrap_module, release_target, monkeypatch, phase):
    bootstrap = bootstrap_module
    target, *_ = release_target
    configure_release_environment(monkeypatch, target)
    from release_gate import cutover

    selected = bootstrap.release.Candidate("v0.1.0", "a" * 40, "21")
    plan = cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    monkeypatch.setattr(bootstrap, "check_candidate", lambda: (selected, plan, "recovery"))
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", selected.sha)
    monkeypatch.setenv("APPROVAL_NOTES_HASH", plan.notes_hash)
    monkeypatch.setattr("sys.argv", ["aca_bootstrap", phase])

    def rejected(*args, **kwargs):
        raise bootstrap.ReleaseError("independent_approval_not_proven")

    monkeypatch.setattr(bootstrap, "approval", rejected)
    monkeypatch.setattr(bootstrap, "BootstrapAzure", lambda *args: pytest.fail("Azure before approval"))
    with pytest.raises(SystemExit, match="independent_approval_not_proven"):
        bootstrap.main()


def test_bootstrap_second_stage_rechecks_first_approval_for_current_attempt(
        bootstrap_module, release_target, monkeypatch):
    bootstrap = bootstrap_module
    target, *_ = release_target
    configure_release_environment(monkeypatch, target)
    from release_gate import cutover

    selected = bootstrap.release.Candidate("v0.1.0", "a" * 40, "21")
    plan = cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    monkeypatch.setattr(bootstrap, "check_candidate", lambda: (selected, plan, "recovery"))
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", selected.sha)
    monkeypatch.setenv("APPROVAL_NOTES_HASH", plan.notes_hash)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setattr("sys.argv", ["aca_bootstrap", "complete"])
    monkeypatch.setattr(bootstrap.release, "github", lambda path: {"id": 31})
    environments = []

    def approval(run, attempt, environment_id, **kwargs):
        assert (run, attempt) == ("42", "2")
        environments.append(kwargs.get("environment", "aca-test"))
        if environment_id == "31":
            raise bootstrap.ReleaseError("independent_approval_not_proven")

    monkeypatch.setattr(bootstrap, "approval", approval)
    monkeypatch.setattr(bootstrap, "BootstrapAzure", lambda *args: pytest.fail("Azure before both approvals"))
    with pytest.raises(SystemExit, match="independent_approval_not_proven"):
        bootstrap.main()
    assert environments == ["aca-test-bootstrap", "aca-test"]


@pytest.mark.parametrize("command", ("candidate", "recovery-prepare", "recovery-complete"))
def test_recovery_rejects_reruns_before_approval_or_azure(bootstrap_module, monkeypatch, command):
    bootstrap = bootstrap_module
    selected = bootstrap.release.Candidate("v0.1.4", "a" * 40, "21")
    plan = bootstrap.cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    monkeypatch.setattr(bootstrap, "check_candidate", lambda: (selected, plan, "recovery"))
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setattr("sys.argv", ["aca_bootstrap", command])
    monkeypatch.setattr(bootstrap, "approval", lambda *args, **kwargs: pytest.fail("approval on rerun"))
    monkeypatch.setattr(bootstrap, "BootstrapAzure", lambda *args: pytest.fail("Azure on rerun"))
    with pytest.raises(SystemExit, match="bootstrap_recovery_rerun_not_allowed"):
        bootstrap.main()


@pytest.mark.parametrize("command", ("recovery-prepare", "recovery-complete"))
def test_recovery_phases_use_the_same_single_environment_approval(
        bootstrap_module, release_target, monkeypatch, command):
    bootstrap = bootstrap_module
    target, *_ = release_target
    selected = bootstrap.release.Candidate("v0.1.4", "a" * 40, "21")
    plan = bootstrap.cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    configure_release_environment(monkeypatch, target)
    monkeypatch.setattr(bootstrap, "check_candidate", lambda: (selected, plan, "recovery"))
    monkeypatch.setenv("APPROVAL_CANDIDATE_SHA", selected.sha)
    monkeypatch.setenv("APPROVAL_NOTES_HASH", plan.notes_hash)
    monkeypatch.setenv("ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID", "identity")
    monkeypatch.setattr("sys.argv", ["aca_bootstrap", command])
    approvals, phases = [], []
    monkeypatch.setattr(bootstrap, "approval", lambda run, attempt, env_id, **kwargs: approvals.append(
        (run, attempt, env_id, kwargs)))
    monkeypatch.setattr(bootstrap, "BootstrapAzure", lambda target, identity, environment: environment)
    monkeypatch.setattr(bootstrap, "recovery_prepare", lambda az, *args: phases.append(az))
    monkeypatch.setattr(bootstrap, "recovery_complete", lambda az, *args: phases.append(az))
    bootstrap.main()
    assert approvals == [("42", "1", str(target["github_environment_id"]),
                          {"maintenance": True, "environment": "aca-test-bootstrap"})]
    assert phases == ["aca-test-bootstrap"]


@pytest.mark.parametrize("changed", ("candidate", "target", "workspace", "notes", "run", "fingerprints", "base"))
def test_bootstrap_manifest_rejects_candidate_target_notes_or_baseline_drift(
        bootstrap_module, bootstrap_target, monkeypatch, changed):
    bootstrap = bootstrap_module
    az, *_ = bootstrap_target
    selected = bootstrap.release.Candidate("v0.1.0", "a" * 40, "21")
    checkpoint = bootstrap.release.Checkpoint("images", selected, "42", "1", "1",
                                             manifest_digest="sha256:" + "d" * 64)
    monkeypatch.setenv("APPROVAL_NOTES_HASH", "e" * 64)
    document = {
        "protocol": 1, "candidate": asdict(selected), "run": "42", "attempt": "1",
        "digests": {"backend": "sha256:" + "b" * 64, "web": "sha256:" + "c" * 64},
        "base": dict.fromkeys(bootstrap.OLD_APPS, "sha256:" + "a" * 64),
        "fingerprints": dict.fromkeys(bootstrap.OLD_APPS, "b" * 64),
        "target": bootstrap.target_fingerprint(az.target, az.identity), "notes": "e" * 64,
    }
    if changed == "candidate":
        document["candidate"]["sha"] = "f" * 40
    elif changed == "workspace":
        az.target["log_workspace"] = "b0000000-0000-0000-0000-000000000003"
    elif changed == "fingerprints":
        document["fingerprints"]["api"] = "unknown"
    elif changed == "base":
        document["base"].pop("worker")
    else:
        document[changed] = "changed"
    monkeypatch.setattr(bootstrap.release, "download_document", lambda *args, **kwargs: document)
    with pytest.raises(bootstrap.ReleaseError, match="bootstrap_manifest_mismatch"):
        bootstrap.read_manifest(az, checkpoint)


@pytest.mark.parametrize(("environment", "other_workflow", "ok"), (
    ("aca-test", False, True), ("aca-test-bootstrap", False, True),
    ("aca-test", True, False), ("other-environment", False, False),
))
def test_bootstrap_oidc_binds_both_environments_to_its_own_fixed_workflow(
        bootstrap_module, monkeypatch, environment, other_workflow, ok):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    sha = "a" * 40
    ref = f"{aca.WORKFLOW if other_workflow else bootstrap.WORKFLOW}@{sha}"
    subject = f"repo:{bootstrap.REPO}:environment:{environment}:event_name:release:job_workflow_ref:{ref}"
    claims = {"sub": subject, "iss": "https://token.actions.githubusercontent.com",
              "aud": "api://AzureADTokenExchange", "event_name": "release", "run_id": "42", "run_attempt": "1",
              "ref": "refs/tags/v0.1.0", "job_workflow_sha": sha, "job_workflow_ref": ref,
              "repository": bootstrap.REPO, "environment": environment}
    token = "test." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".test"
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", "https://pipelines.actions.githubusercontent.com/test")
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "test-only")
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v0.1.0")
    monkeypatch.setattr(aca, "exchange", lambda *args, **kwargs: (200, {}, json.dumps({"value": token}).encode()))
    commands = []
    monkeypatch.setattr(aca, "executable", commands.append)
    expected_environment = environment if ok else "aca-test"
    target = {"oidc_subject": subject, "client": "client", "tenant": "tenant"}
    if ok:
        aca.login(target, sha, workflow=bootstrap.WORKFLOW, environment=expected_environment)
        assert len(commands) == 1
    else:
        with pytest.raises(bootstrap.ReleaseError, match="oidc_claim_mismatch"):
            aca.login(target, sha, workflow=bootstrap.WORKFLOW, environment=expected_environment)
        assert not commands


@pytest.mark.parametrize("scenario", ("success", "busy", "unknown_migration", "unknown_stop"))
def test_bootstrap_stops_old_processes_before_database_work_and_never_replays_unknown_results(
        bootstrap_module, monkeypatch, scenario):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    from release_gate import cutover

    selected = aca.Candidate("v0.1.0", "a" * 40, "21")
    checkpoint = aca.Checkpoint("images", selected, "42", "1", "1", manifest_digest="sha256:" + "d" * 64)
    document = {"digests": {"backend": "sha256:" + "b" * 64, "web": "sha256:" + "c" * 64}}
    events = []
    monkeypatch.setattr(bootstrap, "check_original_apps", lambda *args: events.append("baseline"))

    class FakeAzure:
        registry_host = "test.azurecr.io"

        def __init__(self):
            self.running = dict.fromkeys(aca.APPS, True)
            self.running["keepalive"] = False
            self.checkpoint = checkpoint
            self.deployed = {}

        def assert_shell(self, *args, **kwargs):
            events.append("shell")

        def keepalive_identity(self):
            return "client"

        def job_template(self):
            pass

        def assert_job_idle(self):
            pass

        def record_bootstrap(self, previous, current):
            assert previous == self.checkpoint
            self.checkpoint = current
            return current

        def stop_legacy(self, name):
            events.append("stop-" + name)
            if scenario == "unknown_stop" and name == "api":
                raise bootstrap.ReleaseError("api_stop_outcome_unknown")
            self.running[name] = False

        def stopped_legacy(self, name):
            return not self.running[name]

        def migration(self, image, action, correlation, sha, source=""):
            events.append(action)
            if action in ("preflight", "bootstrap", "upgrade"):
                assert not any(self.running.values())
            if scenario == "busy" and action == "preflight":
                raise bootstrap.ReleaseError("migration_job_failed")
            if scenario == "unknown_migration" and action == "upgrade":
                raise bootstrap.ReleaseError("migration_outcome_unknown")
            result = {"action": action, "correlation": correlation, "source": bootstrap.SOURCE,
                      "target": bootstrap.TARGET, "result": {
                          "preflight": "legacy_snapshot_unfenced", "bootstrap": "bootstrap_fenced",
                          "upgrade": "migrated", "reopen": "opened",
                      }[action]}
            if action != "preflight":
                result["gate"] = "open" if action == "reopen" else "fenced"
            if action == "reopen":
                result["source"] = bootstrap.TARGET
            return result

        def configure(self, name, image, suffix, client):
            events.append("configure-" + name)
            self.deployed[name] = image

        def app_state(self, name):
            return "Running" if self.running[name] else "Stopped"

        def lifecycle(self, name, action):
            assert action == "start"
            self.running[name] = True

        def ready(self, name, image, **kwargs):
            assert self.running[name]
            return self.deployed[name], "app--r42-a1"

        def assert_keepalive_config(self):
            pass

        def probes(self):
            events.append("probes")

        def finish_checkpoints(self, previous, current):
            assert previous == self.checkpoint and current.selected == selected
            assert current.digests == (document["digests"]["backend"], document["digests"]["web"])
            events.append("verified")

    az = FakeAzure()
    plan = cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    if scenario == "success":
        bootstrap.complete(az, checkpoint, document, plan, "1")
        assert events.index("stop-worker") < events.index("preflight") < events.index("bootstrap")
        assert events.index("bootstrap") < events.index("upgrade") < events.index("configure-api")
        assert events.index("configure-web") < events.index("reopen") < events.index("verified")
    else:
        with pytest.raises(bootstrap.ReleaseError):
            bootstrap.complete(az, checkpoint, document, plan, "1")
        assert not any(event.startswith("configure-") for event in events)
        assert "verified" not in events and "reopen" not in events
        if scenario == "unknown_stop":
            assert "preflight" not in events
        if scenario == "busy":
            assert "bootstrap" not in events and "upgrade" not in events


@pytest.mark.parametrize("scenario", ("receipt", "pending_ingestion", "denied", "duplicate", "wrong_execution"))
def test_job_result_uses_only_the_configured_workspace_and_requires_matching_evidence(
        release_modules, release_target, monkeypatch, scenario):
    aca, _ = release_modules
    target, *_ = release_target
    az = aca.Azure(target)
    result = {"action": "preflight", "correlation": "42-1-preflight",
              "source": "0004_pat_credential", "target": "0009_keepalive_rules",
              "result": "legacy_snapshot_unfenced"}
    audiences = []
    az.token = lambda audience: audiences.append(audience) or "test-token"

    def exchange(url, **kwargs):
        assert url == f"https://api.loganalytics.azure.com/v1/workspaces/{target['log_workspace']}/query"
        assert kwargs["token"] == "test-token"
        assert kwargs["method"] == "POST"
        query = kwargs["payload"]["query"]
        assert "TimeGenerated between (datetime(2026-12-17T10:00:00Z) .. datetime(2026-12-17T11:00:00Z))" in query
        assert all(clause in query for clause in (
            f"_ResourceId =~ '{target['environment']}'", "JobName == 'migration'", "ContainerName == 'migration'",
            "ContainerGroupName startswith 'execution-'",
        ))
        if scenario == "denied":
            return 403, {}, b'{"error":{"code":"InsufficientAccessError"}}'
        returned = result | {"correlation": "41-1-preflight"} if scenario == "wrong_execution" else result
        row = ["ACA_RELEASE " + json.dumps(returned)]
        rows = [] if scenario == "pending_ingestion" else [row, row] if scenario == "duplicate" else [row]
        return 200, {}, json.dumps({"tables": [{"rows": rows}]}).encode()

    monkeypatch.setattr(aca, "exchange", exchange)
    errors = {"denied": "migration_log_workspace_access_denied", "duplicate": "migration_evidence_conflict",
              "wrong_execution": "migration_evidence_invalid"}
    if scenario in errors:
        with pytest.raises(aca.ReleaseError, match=f"^{errors[scenario]}$"):
            az.job_result("execution", result["correlation"], "preflight",
                          interval=("2026-12-17T10:00:00Z", "2026-12-17T11:00:00Z"))
    else:
        assert az.job_result("execution", result["correlation"], "preflight",
                             interval=("2026-12-17T10:00:00Z", "2026-12-17T11:00:00Z")) == (
            None if scenario == "pending_ingestion" else result)
    assert audiences == ["https://api.loganalytics.io"]


def test_bootstrap_writes_real_first_release_watermark_and_preserves_unrelated_tags(
        bootstrap_module, release_target):
    bootstrap = bootstrap_module
    aca = bootstrap.release
    target, _, tags, _, _ = release_target
    scope = target["apps"]["worker"].split("/providers/")[0]
    az = bootstrap.BootstrapAzure(target, scope + "/providers/Microsoft.ManagedIdentity/userAssignedIdentities/keepalive",
                                  "aca-test-bootstrap")
    selected = aca.Candidate("v0.1.0", "a" * 40, "21")
    previous = aca.Checkpoint("verify", selected, "42", "1", "1", manifest_digest="sha256:" + "d" * 64)
    final = replace(previous, stage="verified", manifest_digest=None,
                    digests=("sha256:" + "b" * 64, "sha256:" + "c" * 64))
    tags[bootstrap.KEY] = previous.encode()
    tags["existing-tag"] = "retain"
    az.finish_checkpoints(previous, final)
    closed = aca.Checkpoint.parse(tags[aca.KEY])
    assert closed.stage == "closed" and closed.selected == selected and closed.run == "42"
    assert aca.Checkpoint.parse(tags[bootstrap.KEY]) == final
    assert tags["existing-tag"] == "retain"
    with pytest.raises(bootstrap.ReleaseError, match="stale_release"):
        closed.decision(aca.Candidate("v0.0.9", "b" * 40, "22"), "43", "1")


def test_release_image_context_contains_the_bootstrap_gate_ddl(release_modules, tmp_path):
    aca, _ = release_modules
    sha = aca.executable(["git", "-C", str(ROOT), "rev-parse", "HEAD"]).decode().strip()
    context = tmp_path / "context"
    aca.archive_context(str(ROOT), sha, context)
    assert (context / "infra" / "aca-release-gate.sql").read_bytes() == (
        ROOT / "infra" / "aca-release-gate.sql").read_bytes()


@pytest.mark.parametrize("scenario", ("ready", "locked", "busy", "partial", "fence_busy"))
def test_bootstrap_gate_uses_mysql_lock_and_refuses_busy_or_partial_schema_before_ddl(monkeypatch, scenario):
    calls = []

    class Connection:
        class Dialect:
            name = "mysql"
        dialect = Dialect()

        def scalar(self, statement, params):
            calls.append("lock")
            return 0 if scenario == "locked" else 1

        def commit(self):
            pass

        def execute(self, statement):
            calls.append(str(statement).strip().split()[0])

    def preflight(*args):
        if scenario in ("busy", "partial"):
            raise cloud_release.ReleaseMigrationError("legacy_work_busy" if scenario == "busy" else "legacy_gate_already_present")
        return {"source": cloud_release.LEGACY_SOURCE, "target": cloud_release.LEGACY_TARGET}

    def transition(_connection, _config, action, _expected, _owner):
        calls.append(action)
        return {"result": "busy" if scenario == "fence_busy" else "fenced"}

    monkeypatch.setattr(cloud_release, "legacy_preflight", preflight)
    monkeypatch.setattr(cloud_release, "migrate", transition)
    if scenario == "ready":
        result = cloud_release.bootstrap_gate(Connection(), None, "42:" + "a" * 40)
        assert result["gate"] == "fenced" and result["result"] == "bootstrap_fenced"
        assert calls == ["lock", "CREATE", "CREATE", "INSERT", "drain", "fence"]
    else:
        with pytest.raises(cloud_release.ReleaseMigrationError):
            cloud_release.bootstrap_gate(Connection(), None, "42:" + "a" * 40)
        if scenario in ("locked", "busy", "partial"):
            assert calls == ["lock"]


def test_published_manifest_binds_digests_to_exact_run_and_refuses_modified_archive(release_modules, monkeypatch):
    aca, gate = release_modules
    selected = gate.Candidate("v1.0.0", "a" * 40, "21")
    checkpoint = aca.Checkpoint("reserved", selected, "42", "1", "1")
    digest = "sha256:" + "b" * 64
    data = {"candidate": asdict(selected), "run": "42", "attempt": "1",
            "protocol": 2, "digests": {"web": digest, "backend": digest}, "base": dict.fromkeys(aca.APPS, digest)}
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as file:
        file.writestr("aca-release-images.json", json.dumps(data))
    archive = stream.getvalue()
    monkeypatch.setenv("GH_TOKEN", "synthetic")
    artifact = {"id": 3, "name": "aca-release-images-1", "expired": False,
                "digest": "sha256:" + hashlib.sha256(archive).hexdigest()}
    monkeypatch.setattr(aca, "github", lambda _: {"artifacts": [artifact]})
    monkeypatch.setattr(aca, "exchange", lambda url, **kw: (302, {"Location": "https://test.blob.core.windows.net/a"}, b"")
                        if url.startswith(gate.API) else (200, {}, archive))
    assert aca.download_manifest(checkpoint, expected_digest=artifact["digest"], expected_id="3") == data
    with pytest.raises(gate.ReleaseError, match="image_manifest_not_produced_by_trusted_job"):
        aca.download_manifest(checkpoint, expected_digest=artifact["digest"], expected_id="4")
    archive = archive + b"tampered"
    with pytest.raises(gate.ReleaseError, match="image_manifest_archive_mismatch"):
        aca.download_manifest(checkpoint, expected_digest=artifact["digest"])


@pytest.mark.parametrize("scenario", ("ready", "busy", "locked", "unknown", "partial_ddl"))
def test_existing_schema_migration_uses_same_locked_connection(tmp_path, monkeypatch, scenario):
    url = f"sqlite:///{tmp_path / 'release.db'}"
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(config, "0004_pat_credential")
    engine = create_engine(url)
    locks = []
    owner = "42:" + "a" * 40
    monkeypatch.setattr(cloud_release, "read_gate", lambda connection, **kwargs: ("fenced", owner))
    monkeypatch.setattr(cloud_release, "validate_tables", lambda connection: None)
    monkeypatch.setattr(cloud_release, "inflight", lambda connection: False)

    @event.listens_for(engine, "connect")
    def configure(database, _):
        def lock(name, wait):
            locks.append((name, wait))
            return 0 if scenario == "locked" else 1
        database.create_function("GET_LOCK", 2, lock)

    with engine.connect() as connection:
        connection.execute(text("CREATE TABLE aca_release_inflight (id VARCHAR(36), kind VARCHAR(32), component VARCHAR(16))"))
        connection.commit()
        if scenario in {"unknown", "partial_ddl"}:
            connection.execute(text("UPDATE alembic_version SET version_num='unknown'") if scenario == "unknown"
                               else text("CREATE TABLE wechat_login_attempts (id INT)"))
            connection.commit()
            with pytest.raises(cloud_release.ReleaseMigrationError, match=(
                    "unrecognized_schema" if scenario == "unknown" else "schema_tables_do_not_match_revision")):
                cloud_release.migrate(connection, config, "inspect", "", owner)
            assert not locks
        else:
            expected = "0004_pat_credential"
            if scenario == "busy":
                connection.execute(text(
                    "INSERT INTO users (id, github_id, login, session_version, copilot_auth_status, created_at, updated_at) "
                    "VALUES (1, 42, 'test-user', 1, 'not_connected', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
                connection.execute(text(
                    "INSERT INTO sandbox_requests (id, user_id, sandbox_type, purpose, status, created_at, updated_at) "
                    "VALUES (1, 1, 'copilot', 'release validation', 'approved', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
                connection.execute(text(
                    "INSERT INTO sandbox_resources "
                    "(id, request_id, owner_user_id, environment_name, provisioning_status, lifecycle_status, "
                    "readiness_status, operation_type, operation_id, attempt_count, created_at, updated_at) "
                    "VALUES ('resource', 1, 1, 'test', 'completed', 'running', 'ready', 'stop', 'op', 1, "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
                connection.commit()
            with monkeypatch.context() as patch:
                result = cloud_release.migrate(connection, config, "inspect", "", owner)
                assert result["result"] == "migration_pending" and result["source"] == expected and not locks
                if scenario == "ready":
                    original = command.upgrade

                    def upgrade(conf, head):
                        assert conf.attributes["connection"] is connection
                        original(conf, head)

                    patch.setattr(command, "upgrade", upgrade)
                    applied = cloud_release.migrate(connection, config, "upgrade", expected, owner)
                    assert applied["result"] == "migrated" and inspect(connection).has_table("wechat_login_attempts")
                    assert cloud_release.migrate(connection, config, "inspect", "", owner)["result"] == "schema_current"
                    connection.execute(text("DROP TABLE sandbox_keepalive_rules"))
                    connection.commit()
                    with pytest.raises(cloud_release.ReleaseMigrationError, match="keepalive_schema_mismatch"):
                        cloud_release.migrate(connection, config, "inspect", "", owner)
                else:
                    with pytest.raises(cloud_release.ReleaseMigrationError, match=(
                            "schema_lock_unavailable" if scenario == "locked" else "migration_precondition_changed")):
                        cloud_release.migrate(connection, config, "upgrade", expected, owner)
                    assert cloud_release.migrate(connection, config, "inspect", "", owner)["source"] == expected
            assert len(locks) == 1
    engine.dispose()


@pytest.mark.parametrize(("tag", "body_marker", "allowed"), (
    ("v0.1.11", "Closeout: v0.1.10/51009766448/1", True),
    ("v0.1.10", "Closeout: v0.1.10/51009766448/1", False),
    ("v0.1.11", "Closeout: v0.1.10/51009766448/2", False),
    ("v0.1.11", "Closeout: v0.1.10/51009766448/1\nContinuation: v0.1.7/50244236678/1", False),
    ("v0.1.11", "Closeout: v0.1.10/51009766448/1\nCloseout: v0.1.10/51009766448/1", False),
))
def test_bootstrap_closeout_release_is_bound_to_the_exact_failed_continuation(
        bootstrap_module, monkeypatch, tmp_path, tag, body_marker, allowed):
    bootstrap = bootstrap_module
    from release_gate import cutover
    body = notes(bootstrap.SOURCE, bootstrap.TARGET) + body_marker + "\n"
    plan = cutover(body)
    selected = bootstrap.release.Candidate(tag, "a" * 40, "41")
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"release": {"body": body}}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setattr(bootstrap, "candidate", lambda: (selected, plan))
    if allowed:
        assert bootstrap.check_candidate() == (selected, plan, "closeout")
    else:
        with pytest.raises(bootstrap.ReleaseError,
                           match="not_the_approved_bootstrap_release|bootstrap_continuation_attestation_missing"):
            bootstrap.check_candidate()


@pytest.mark.parametrize(("scenario", "error"), (
    ("web_scaled_to_zero", None),
    ("stage_reopen", "bootstrap_closeout_state_mismatch"),
    ("watermark_exists", "bootstrap_closeout_state_mismatch"),
    ("api_never_ready", "bootstrap_continuation_api_verification_failed"),
    ("state_changed_before_write", "bootstrap_closeout_state_changed"),
))
def test_closeout_verifies_exact_state_waits_for_scale_to_zero_and_writes_once(
        bootstrap_module, release_modules, monkeypatch, scenario, error):
    bootstrap = bootstrap_module
    aca, _ = release_modules
    monkeypatch.setattr(aca.time, "sleep", lambda _: None)
    clock = iter(range(0, 100_000, 60))
    monkeypatch.setattr(aca.time, "monotonic", lambda: next(clock))
    selected = aca.Candidate("v0.1.11", "a" * 40, "51")
    plan = bootstrap.cutover(notes(bootstrap.SOURCE, bootstrap.TARGET))
    original = aca.Checkpoint(
        "inspect", aca.Candidate(bootstrap.FIRST_TAG, bootstrap.ORIGINAL_SHA, "10"),
        bootstrap.ORIGINAL_RUN, "1", "1", manifest_digest="sha256:" + "b" * 64)
    old_selected = aca.Candidate("v0.1.7", bootstrap.FAILED_CANDIDATE_SHA, "21")
    recovery = aca.Checkpoint("update-api", old_selected, bootstrap.FAILED_RUN, "1", "1",
                              manifest_digest=bootstrap.FAILED_ARTIFACT_DIGEST)
    expected = bootstrap.ContinuationCheckpoint(
        "verify", bootstrap.closeout_candidate(), bootstrap.CLOSEOUT_RUN, "1",
        bootstrap.CLOSEOUT_ARTIFACT_DIGEST.removeprefix("sha256:"),
        hashlib.sha256(recovery.encode().encode()).hexdigest())
    current = bootstrap.replace(expected, stage="reopen") if scenario == "stage_reopen" else expected
    backend_digest, web_digest = "sha256:" + "c" * 64, "sha256:" + "d" * 64
    document = {"digests": {"backend": backend_digest, "web": web_digest}}
    monkeypatch.setattr(bootstrap, "original_release_evidence", lambda az, cp: ({"id": 1}, plan))
    monkeypatch.setattr(bootstrap, "original_artifact", lambda az, cp, p: ({"id": 2}, document))
    monkeypatch.setattr(bootstrap, "failed_recovery_release", lambda: (old_selected, {}, {}, plan))
    monkeypatch.setattr(bootstrap, "closeout_release_evidence", lambda: plan)
    monkeypatch.setattr(bootstrap, "closeout_manifest", lambda az, p, d: {})
    monkeypatch.setattr(bootstrap, "verify_original_preflight",
                        lambda *args, **kwargs: ("/jobs/migration/executions/original", "2026-12-01T00:00:00Z"))
    histories = []
    monkeypatch.setattr(bootstrap, "assert_continuation_history",
                        lambda az, ids, cutoff, **kwargs: histories.append((ids, kwargs)))
    monkeypatch.setattr(bootstrap, "verify_closeout_reopen", lambda az, backend: None)
    authorizations = []
    monkeypatch.setattr(bootstrap, "check_recovery_authorization",
                        lambda s, p, budget: authorizations.append(budget))
    events = []

    class FakeAzure:
        job = "/jobs/migration"
        registry_host = "test.azurecr.io"

        def __init__(self):
            self.web_calls = 0
            self.continuation_reads = 0

        def bootstrap_checkpoint(self):
            return original

        def recovery_checkpoint(self):
            return recovery

        def continuation_checkpoint(self):
            self.continuation_reads += 1
            if scenario == "state_changed_before_write" and self.continuation_reads > 1:
                return bootstrap.replace(expected, stage="verified")
            return current

        def tags(self):
            tags = {bootstrap.KEY: original.encode()}
            if scenario == "watermark_exists":
                tags[aca.KEY] = "existing"
            return tags

        def ready(self, name, image, *, run=None, revision_name=None):
            events.append(("ready", name))
            if name == "api":
                assert revision_name == bootstrap.FAILED_API_REVISION
                return None if scenario == "api_never_ready" else (image, revision_name)
            assert run == bootstrap.CLOSEOUT_RUN
            if name == "web":
                self.web_calls += 1
                if self.web_calls < 3:
                    return None
            return image, f"{name}--r{run}-a1"

        def assert_keepalive_config(self):
            events.append(("config", "keepalive"))

        def probes(self):
            events.append(("probes", "all"))

        def finish_continuation(self, old, prior, previous, final, daily):
            events.append(("finish", (old, prior, previous, final, daily)))

    az = FakeAzure()
    if error:
        with pytest.raises(aca.ReleaseError, match=error):
            bootstrap.closeout(az, selected, plan, "61", "1")
        assert not any(kind == "finish" for kind, _ in events)
        return
    bootstrap.closeout(az, selected, plan, "61", "1")
    assert az.web_calls == 3
    finishes = [value for kind, value in events if kind == "finish"]
    assert finishes == [(original, recovery, expected, bootstrap.replace(expected, stage="verified"),
                         aca.Checkpoint("closed", bootstrap.closeout_candidate(), bootstrap.CLOSEOUT_RUN, "1", "1"))]
    assert events[-1][0] == "finish" and authorizations == [0]
    assert len(histories) == 2
    ids, kwargs = histories[0]
    assert ids[-2:] == (f"/jobs/migration/executions/{bootstrap.CONTINUATION_INSPECT_EXECUTION}",
                        f"/jobs/migration/executions/{bootstrap.CLOSEOUT_REOPEN_EXECUTION}")
    assert kwargs["reopen_execution"] == ids[-1]


@pytest.mark.parametrize(("mutation", "error"), (
    (None, None),
    ("rerun", "bootstrap_closeout_attempt_history_changed"),
    ("success", "bootstrap_closeout_run_mismatch"),
    ("trusted", "bootstrap_closeout_workflow_mismatch"),
    ("job", "bootstrap_closeout_jobs_mismatch"),
    ("step", "bootstrap_closeout_steps_mismatch"),
    ("mutable", "bootstrap_closeout_release_mismatch"),
    ("tag", "bootstrap_closeout_tag_mismatch"),
    ("notes", "bootstrap_closeout_release_notes_mismatch"),
))
def test_closeout_release_evidence_binds_the_failed_v0110_run(bootstrap_module, monkeypatch, mutation, error):
    bootstrap = bootstrap_module
    body = (notes(bootstrap.SOURCE, bootstrap.TARGET)
            + ("Continuation: v0.1.6/1/1\n" if mutation == "notes" else "Continuation: v0.1.7/50244236678/1\n"))
    run = {"id": int(bootstrap.CLOSEOUT_RUN), "run_attempt": 2 if mutation == "rerun" else 1,
           "event": "release", "status": "completed",
           "conclusion": "success" if mutation == "success" else "failure", "head_sha": bootstrap.CLOSEOUT_SHA,
           "referenced_workflows": [{"path": bootstrap.WORKFLOW + "@" + bootstrap.CLOSEOUT_TRUSTED_SHA,
                                     "sha": ("f" * 40) if mutation == "trusted" else bootstrap.CLOSEOUT_TRUSTED_SHA}]}
    jobs = [{"name": name, "conclusion": "success" if mutation == "job" and value == "skipped" else value,
             "status": "completed", "run_attempt": 1,
             "steps": [{"name": step, "conclusion": "success" if mutation == "step" else result}
                       for step, result in bootstrap.CLOSEOUT_STEPS.items()]}
            for name, value in bootstrap.CLOSEOUT_JOBS.items()]
    responses = {
        f"/actions/runs/{bootstrap.CLOSEOUT_RUN}": run,
        f"/actions/runs/{bootstrap.CLOSEOUT_RUN}/attempts/1": run,
        f"/actions/runs/{bootstrap.CLOSEOUT_RUN}/attempts/1/jobs?per_page=100": {"total_count": 3, "jobs": jobs},
        "/releases/tags/v0.1.10": {"id": int(bootstrap.CLOSEOUT_RELEASE_ID), "tag_name": "v0.1.10",
                                   "draft": False, "prerelease": False, "immutable": mutation != "mutable",
                                   "published_at": "2026-12-22T08:22:24Z", "body": body},
        "/git/ref/tags/v0.1.10": {"object": {"type": "commit",
                                             "sha": "b" * 40 if mutation == "tag" else bootstrap.CLOSEOUT_SHA}},
    }
    monkeypatch.setattr(bootstrap.release, "github", lambda path: responses[path])
    if error:
        with pytest.raises(bootstrap.ReleaseError, match=f"^{error}$"):
            bootstrap.closeout_release_evidence()
    else:
        assert bootstrap.closeout_release_evidence().mode == "maintenance"
