"""One-time, approved stop-first adoption of the existing ACA test environment."""

import argparse
import hashlib
import json
import os
import re
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import urlencode

import aca_release as release
from release_gate import NUMBER, REPO, ReleaseError, approval, candidate, output, run_identity, summary


WORKFLOW = f"{REPO}/.github/workflows/aca-bootstrap-trusted.yml"
COMPLETE_ENVIRONMENT = "aca-test-bootstrap"
KEY = "bootstrap-checkpoint"
MANIFEST = "aca-bootstrap-images.json"
OLD_APPS = ("api", "worker", "web")
FIRST_TAG = "v0.1.3"
SOURCE = "0004_pat_credential"
TARGET = "0009_keepalive_rules"
SHELL_COMMAND = ["python", "-c", "import time; time.sleep(3600)"]
AZURE_SETTINGS = (
    "AZURE_AUTH_MODE", "AZURE_SUBSCRIPTION_ID", "AZURE_RESOURCE_GROUP", "AZURE_SANDBOX_GROUP",
    "AZURE_REGION", "AZURE_SANDBOX_API_VERSION",
)


def assert_no_caller_release_secrets(source=None):
    source = os.environ if source is None else source
    names = (name for name in release.RELEASE_CONFIG_KEYS.values()
             if name != "ACA_RELEASE_GITHUB_ENVIRONMENT_ID")
    for name in (*names, "ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID"):
        if source.get(name):
            raise ReleaseError(f"caller_secret_not_environment_scoped_{name}")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def target_fingerprint(target, identity):
    return fingerprint({key: value for key, value in target.items()
                        if key not in {"github_environment_id", "oidc_subject"}} | {"keepalive_identity": identity})


def configuration(record):
    props = record["properties"]
    return fingerprint({key: props[key] for key in ("configuration", "template")}
                       | {"identity": record["identity"]})


def set_environment(container, values):
    entries = container.get("env", [])
    if len({item["name"] for item in entries}) != len(entries):
        raise ReleaseError("duplicate_application_environment")
    container["env"] = [item for item in entries if item["name"] not in values]
    container["env"].extend({"name": name, **value} for name, value in values.items())


def background_probes():
    return [{"type": kind, "httpGet": {"path": "/readyz", "port": 8081, "scheme": "HTTP"},
             "periodSeconds": 10, "timeoutSeconds": 5, "failureThreshold": 30}
            for kind in ("Startup", "Readiness")]


class BootstrapAzure(release.Azure):
    def __init__(self, target, identity, environment):
        super().__init__(target)
        if (release.resource(identity, "Microsoft.ManagedIdentity", "userAssignedIdentities")[1].lower()
                != self.subscription.lower()
                or self.apps["keepalive"].split("/providers/")[0].lower()
                != self.apps["worker"].split("/providers/")[0].lower()):
            raise ReleaseError("invalid_bootstrap_identity_or_scope")
        self.identity = identity
        self.environment = environment

    def login(self):
        release.login(self.target, os.environ["TRUSTED_WORKFLOW_SHA"],
                      workflow=WORKFLOW, environment=self.environment)

    def optional_app(self, name):
        path = self.apps[name]
        status, _, body = release.exchange(
            release.ARM + path + "?" + urlencode({"api-version": release.APP_API}),
            token=self.token(release.ARM + "/"), codes=(200, 404),
        )
        if status == 404:
            return None
        record = json.loads(body)
        if record["id"].lower() != path.lower():
            raise ReleaseError("bootstrap_application_identity_mismatch")
        return record

    def tags(self):
        result = self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01")
        tags = result["properties"]["tags"]
        if not isinstance(tags, dict) or len({key.lower() for key in tags}) != len(tags):
            raise ReleaseError("bootstrap_tags_invalid")
        return {key.lower(): value for key, value in tags.items()}

    def bootstrap_checkpoint(self):
        value = self.tags().get(KEY)
        return release.Checkpoint.parse(value) if value is not None else None

    def record_bootstrap(self, previous, current):
        if self.bootstrap_checkpoint() != previous:
            raise ReleaseError("bootstrap_checkpoint_changed")
        self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01",
                 method="PATCH", payload={"operation": "Merge", "properties": {"tags": {KEY: current.encode()}}})
        if self.bootstrap_checkpoint() != current:
            raise ReleaseError("bootstrap_checkpoint_readback_failed")
        return current

    def legacy_app(self, name):
        record = self.checked(name, self.apps[name])
        props = record["properties"]
        config = props["configuration"]
        container = release.single(props["template"])
        ingress = config.get("ingress")
        if (config["activeRevisionsMode"] != "Single" or container["name"] != name
                or name == "worker" and ingress is not None
                or name != "worker" and (
                    not ingress or ingress["external"] is not (name == "web")
                    or ingress.get("allowInsecure", False) is not False
                    or ingress["targetPort"] != (8080 if name == "web" else 5000)
                    or ingress.get("additionalPortMappings"))
                or props["template"].get("volumes") or container.get("volumeMounts")):
            raise ReleaseError(f"{name}_legacy_topology_invalid")
        digest = release.checked_digest(container["image"])
        if container["image"] != release.image_ref(self.registry_host, name, digest):
            raise ReleaseError(f"{name}_legacy_image_invalid")
        return record

    def legacy_baseline(self):
        base, fingerprints = {}, {}
        for name in OLD_APPS:
            record = self.legacy_app(name)
            props = record["properties"]
            active = self.active_revisions(name)
            if (props["runningStatus"] != "Running" or not props.get("latestReadyRevisionName")
                    or props["latestReadyRevisionName"] != props["latestRevisionName"]
                    or len(active) != 1 or active[0]["name"] != props["latestReadyRevisionName"]):
                raise ReleaseError(f"{name}_legacy_not_ready")
            state = active[0]["properties"]
            image = release.single(props["template"])["image"]
            if (state["provisioningState"] != "Provisioned" or state["healthState"] != "Healthy"
                    or type(state["replicas"]) is not int or state["replicas"] < 1
                    or release.single(state["template"])["image"] != image
                    or name != "worker" and state.get("trafficWeight") != 100):
                raise ReleaseError(f"{name}_legacy_not_ready")
            base[name] = release.checked_digest(image)
            fingerprints[name] = configuration(record)
        return base, fingerprints

    def keepalive_identity(self):
        result = self.arm(self.identity, "2023-01-31")
        props = result["properties"]
        if (result["id"].lower() != self.identity.lower()
                or props["tenantId"].lower() != self.target["tenant"].lower()
                or any(not re.fullmatch(release.GUID, props[field], re.I) for field in ("clientId", "principalId"))):
            raise ReleaseError("keepalive_identity_mismatch")
        for name in OLD_APPS:
            assigned = self.legacy_app(name)["identity"].get("userAssignedIdentities", {})
            if self.identity.lower() in {key.lower() for key in assigned}:
                raise ReleaseError("keepalive_identity_not_dedicated")
        return props["clientId"]

    def stopped_legacy(self, name):
        record = self.checked(name, self.apps[name])
        revisions = self.revisions(name)
        if (record["properties"]["runningStatus"] == "Stopped" and revisions
                and all(type(item["properties"]["replicas"]) is int and item["properties"]["replicas"] == 0
                        for item in revisions)):
            return True
        return None

    def stop_legacy(self, name):
        if self.stopped_legacy(name):
            return
        self.arm(self.apps[name] + "/stop", method="POST")
        release.poll(lambda: self.stopped_legacy(name), 480, f"{name}_stop_outcome_unknown")

    def create_shell(self, image, run):
        if self.optional_app("keepalive") is not None:
            raise ReleaseError("keepalive_already_exists")
        worker = self.legacy_app("worker")
        self.keepalive_identity()
        self.arm(self.apps["keepalive"], method="PUT", payload={
            "location": worker["location"],
            "identity": {"type": "UserAssigned", "userAssignedIdentities": {self.identity: {}}},
            "tags": {"bootstrap-run": run},
            "properties": {
                "environmentId": self.env, "workloadProfileName": "Consumption",
                "configuration": {"activeRevisionsMode": "Single", "ingress": None, "secrets": [],
                                  "registries": [{"server": self.registry_host, "identity": self.identity}]},
                "template": {"containers": [{"name": "keepalive", "image": image, "command": SHELL_COMMAND,
                                             "resources": {"cpu": 0.5, "memory": "1Gi"}, "env": []}],
                             "scale": {"minReplicas": 0, "maxReplicas": 1, "rules": []}},
            },
        })
        self.stop_legacy("keepalive")
        self.assert_shell(image, require_secret=False)

    def assert_shell(self, image, *, require_secret):
        record = self.checked("keepalive", self.apps["keepalive"])
        props = record["properties"]
        config, template = props["configuration"], props["template"]
        container = release.single(template)
        secrets = release.secret_metadata(config)
        names = [item["name"] for item in secrets]
        registries = config["registries"]
        if (container["name"] != "keepalive" or container["image"] != image
                or container["command"] != SHELL_COMMAND or container.get("args") or container.get("env")
                or container.get("volumeMounts") or template.get("volumes")
                or config.get("ingress") is not None or config["activeRevisionsMode"] != "Single"
                or template["scale"].get("minReplicas") != 0 or template["scale"].get("maxReplicas") != 1
                or template["scale"].get("rules") or record.get("tags", {}).get("bootstrap-run") != run_identity()[0]
                or len(registries) != 1 or registries[0]["server"] != self.registry_host
                or registries[0].get("identity", "").lower() != self.identity.lower()
                or registries[0].get("username") or registries[0].get("passwordSecretRef")
                or record["identity"]["type"] != "UserAssigned"
                or {key.lower() for key in record["identity"]["userAssignedIdentities"]} != {self.identity.lower()}
                or names not in ([], ["app-database-url"]) or require_secret and names != ["app-database-url"]
                or any(item.get("keyVaultUrl") for item in secrets)
                or not self.stopped_legacy("keepalive")):
            raise ReleaseError("keepalive_shell_or_secret_not_ready")
        return props

    def configure(self, name, image, suffix, client_id):
        props = (self.checked(name, self.apps[name]) if name == "keepalive"
                 else self.legacy_app(name))["properties"]
        template = props["template"]
        container = release.single(template)
        container["image"] = image
        if name != "web":
            values = {
                "ACA_RELEASE_GATE_REQUIRED": {"value": "true"},
                "CONDITIONAL_KEEPALIVE_ENABLED": {"value": "false"},
                "DATABASE_TLS_REQUIRED": {"value": "true"},
                "MYSQL_HOST": {"value": self.target["mysql_host"]},
            }
            if name == "keepalive":
                worker = release.single(self.legacy_app("worker")["properties"]["template"])
                settings = {item["name"]: item for item in worker["env"] if item["name"] in AZURE_SETTINGS}
                if (set(settings) != set(AZURE_SETTINGS)
                        or any(not isinstance(item.get("value"), str) or not item["value"] or item.get("secretRef")
                               for item in settings.values())):
                    raise ReleaseError("keepalive_azure_configuration_missing")
                container["env"] = list(settings.values())
                values |= {"DATABASE_URL": {"secretRef": "app-database-url"},
                           "AZURE_MANAGED_IDENTITY_CLIENT_ID": {"value": client_id},
                           "ACA_BACKGROUND_READINESS": {"value": "true"}}
                container["command"] = ["python", "-m", "backend.keepalive"]
                container.pop("args", None)
            set_environment(container, values)
            if name in release.BACKGROUND:
                container["probes"] = background_probes()
                scale = template.setdefault("scale", {})
                scale["minReplicas"] = max(1, scale.get("minReplicas", 0))
                scale["maxReplicas"] = max(scale["minReplicas"], scale.get("maxReplicas", 1))
        else:
            scale = template.setdefault("scale", {})
            scale.update(minReplicas=0, maxReplicas=max(3, scale.get("maxReplicas", 0)))
        template["revisionSuffix"] = suffix
        self.arm(self.apps[name], method="PATCH", payload={"properties": {"template": template}})

    def finish_checkpoints(self, previous, daily):
        if self.bootstrap_checkpoint() != previous or release.KEY in self.tags():
            raise ReleaseError("bootstrap_final_checkpoint_conflict")
        verified = replace(previous, stage="verified", manifest_digest=None, digests=daily.digests)
        closed = replace(daily, stage="closed", digests=None)
        self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01", method="PATCH",
                 payload={"operation": "Merge", "properties": {
                     "tags": {KEY: verified.encode(), release.KEY: closed.encode()}}})
        tags = self.tags()
        if tags.get(KEY) != verified.encode() or tags.get(release.KEY) != closed.encode():
            raise ReleaseError("bootstrap_final_checkpoint_unknown")


def read_manifest(az, checkpoint, *, expected_id=None, expected_digest=None):
    digest = expected_digest or checkpoint.manifest_digest
    if not digest or not release.DIGEST.fullmatch(digest):
        raise ReleaseError("bootstrap_manifest_identity_missing")
    document = release.download_document(
        checkpoint.run, f"aca-bootstrap-images-{checkpoint.manifest_attempt}", MANIFEST,
        expected_digest=digest, expected_id=expected_id,
    )
    if (set(document) != {"protocol", "candidate", "run", "attempt", "digests", "base", "fingerprints",
                          "target", "notes"}
            or document["protocol"] != 1 or document["candidate"] != asdict(checkpoint.selected)
            or (document["run"], document["attempt"]) != (checkpoint.run, checkpoint.manifest_attempt)
            or document["target"] != target_fingerprint(az.target, az.identity)
            or document["notes"] != os.environ["APPROVAL_NOTES_HASH"]
            or set(document["base"]) != set(OLD_APPS) or set(document["fingerprints"]) != set(OLD_APPS)
            or set(document["digests"]) != {"backend", "web"}
            or not all(release.DIGEST.fullmatch(value) for value in
                       [*document["base"].values(), *document["digests"].values()])
            or not all(re.fullmatch(r"[a-f0-9]{64}", value) for value in document["fingerprints"].values())):
        raise ReleaseError("bootstrap_manifest_mismatch")
    return document


def check_original_apps(az, document):
    for name in OLD_APPS:
        if configuration(az.legacy_app(name)) != document["fingerprints"][name]:
            raise ReleaseError(f"{name}_legacy_configuration_changed")


def check_candidate():
    selected, plan = candidate()
    if selected.tag != FIRST_TAG or (plan.mode, plan.source, plan.target) != ("maintenance", SOURCE, TARGET):
        raise ReleaseError("not_the_approved_bootstrap_release")
    return selected, plan


def prepared_summary():
    summary("- Keepalive shell is stopped. In Azure, add only its `app-database-url` Secret using the application "
            "account; never send the value to GitHub. Then approve `aca-test-bootstrap`.\n"
            "- The next job stops the old web, API and worker; active operations may be interrupted. "
            "Unfinished or unknown database work blocks migration.")


def complete(az, checkpoint, document, plan, attempt):
    backend = release.image_ref(az.registry_host, "api", document["digests"]["backend"])
    desired = {name: release.image_ref(az.registry_host, name, document["digests"][
        "web" if name == "web" else "backend"]) for name in release.APPS}
    check_original_apps(az, document)
    az.assert_shell(backend, require_secret=True)
    client_id = az.keepalive_identity()
    az.job_template()
    az.assert_job_idle()

    def record(stage, budget=480):
        nonlocal checkpoint
        plan.check_window(budget)
        checkpoint = az.record_bootstrap(checkpoint, replace(checkpoint, stage=stage, attempt=attempt))

    def job(stage, action, expected_result, source=""):
        record(stage, 720)
        result = az.migration(backend, action, f"{checkpoint.run}-{attempt}-{action}", checkpoint.selected.sha, source)
        expected = {"action": action, "correlation": f"{checkpoint.run}-{attempt}-{action}",
                    "source": SOURCE, "target": TARGET, "result": expected_result}
        if action != "preflight":
            expected["gate"] = "fenced"
        if result != expected:
            raise ReleaseError(f"bootstrap_{action}_result_mismatch")

    for name in ("web", "api", "worker"):
        record(f"stop-{name}")
        az.stop_legacy(name)
    if not all(az.stopped_legacy(name) for name in release.APPS):
        raise ReleaseError("legacy_processes_not_stopped")
    job("inspect", "preflight", "legacy_snapshot_unfenced")
    if not all(az.stopped_legacy(name) for name in release.APPS):
        raise ReleaseError("legacy_processes_restarted")
    job("fence", "bootstrap", "bootstrap_fenced")
    job("upgrade", "upgrade", "migrated", SOURCE)
    for name in release.APPS:
        record(f"update-{name}")
        az.configure(name, desired[name], f"r{checkpoint.run}-a{attempt}", client_id)
        if az.app_state(name) == "Stopped":
            record(f"start-{name}")
            az.lifecycle(name, "start")
        release.poll(lambda: az.ready(name, desired[name], run=checkpoint.run), 480, f"{name}_bootstrap_not_ready")
    az.assert_keepalive_config()
    az.probes()
    record("reopen", 720)
    result = az.migration(backend, "reopen", f"{checkpoint.run}-{attempt}-reopen", checkpoint.selected.sha, TARGET)
    if (result["result"], result["source"], result["target"], result["gate"]) != ("opened", TARGET, TARGET, "open"):
        raise ReleaseError("bootstrap_reopen_not_confirmed")
    record("verify")
    verify(az, checkpoint, desired, plan, attempt, inspect_schema=False)
    final = replace(checkpoint, stage="verified", manifest_digest=None,
                    digests=(document["digests"]["backend"], document["digests"]["web"]))
    az.finish_checkpoints(checkpoint, final)
    summary("- First deployment **verified**. Keepalive dispatch remains disabled pending its separate permission "
            "and environment checks. Switch the caller and OIDC trust to the daily workflow before the next Release.")


def verify(az, checkpoint, desired, plan, attempt, *, inspect_schema=True):
    plan.check_window()
    if inspect_schema:
        result = az.migration(desired["api"], "inspect", f"{checkpoint.run}-{attempt}-inspect", checkpoint.selected.sha)
        if (result["result"], result["source"], result["target"], result["gate"]) != (
                "schema_current", TARGET, TARGET, "open"):
            raise ReleaseError("bootstrap_verified_schema_changed")
    az.assert_keepalive_config()
    az.probes()
    for name in release.APPS:
        result = az.ready(name, desired[name], run=checkpoint.run)
        if result is None:
            raise ReleaseError(f"{name}_bootstrap_verification_failed")
        summary(f"- `{name}`: `{release.checked_digest(result[0])}`, ready.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("candidate", "prepare", "seal", "complete"))
    parser.add_argument("--candidate-dir", default="candidate")
    args = parser.parse_args()
    phase = "candidate"
    try:
        if args.command == "candidate":
            assert_no_caller_release_secrets()
        selected, plan = check_candidate()
        run, attempt = run_identity()
        if args.command == "candidate":
            summary(f"### First ACA deployment\n- Version `{selected.tag}`, commit `{selected.sha}`.\n"
                    f"- Stop-first maintenance: `{SOURCE}` → `{TARGET}`. Existing operations may be interrupted.\n"
                    f"- For each Environment review use `approve {run}/{attempt}`.")
            output("GITHUB_OUTPUT", f"sha={selected.sha}\nnotes={plan.notes_hash}")
            return
        if (selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
                or plan.notes_hash != os.environ["APPROVAL_NOTES_HASH"]):
            raise ReleaseError("approved_candidate_mismatch")
        environment = COMPLETE_ENVIRONMENT if args.command == "complete" else release.ENVIRONMENT
        phase = "target_config"
        target = release.release_target_from_environment()
        phase = "approval"
        approval(run, attempt, str(target["github_environment_id"]), maintenance=True, environment=environment)
        if args.command == "complete":
            first_environment = release.github(f"/environments/{release.ENVIRONMENT}")
            approval(run, attempt, str(first_environment["id"]), maintenance=True)
        plan.check_window()
        phase = "checkpoint"
        identity = os.environ["ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID"]
        az = BootstrapAzure(target, identity, environment)
        checkpoint = az.bootstrap_checkpoint()
        if checkpoint is not None and (checkpoint.selected != selected or checkpoint.run != run):
            raise ReleaseError("bootstrap_already_owned_or_completed")
        if checkpoint is not None and checkpoint.stage not in {"images", "verified", "reserved"}:
            raise ReleaseError("bootstrap_reconciliation_required")
        if args.command == "prepare":
            phase = "prepare_preflight"
            if checkpoint is not None:
                if checkpoint.stage not in {"images", "verified"}:
                    raise ReleaseError("bootstrap_reconciliation_required")
                if checkpoint.stage == "images":
                    document = read_manifest(az, checkpoint)
                    check_original_apps(az, document)
                    az.assert_shell(release.image_ref(
                        az.registry_host, "keepalive", document["digests"]["backend"]), require_secret=False)
                return
            if release.KEY in az.tags() or az.optional_app("keepalive") is not None:
                raise ReleaseError("bootstrap_existing_state_requires_reconciliation")
            az.job_template()
            az.assert_job_idle()
            az.keepalive_identity()
            base, fingerprints = az.legacy_baseline()
            _, host = release.registry(az)
            phase = "reserve_and_build"
            az.record_bootstrap(None, release.Checkpoint("reserved", selected, run, attempt, attempt))
            digests = release.images(az, host, selected, run, attempt, args.candidate_dir)
            Path(MANIFEST).write_text(json.dumps({
                "protocol": 1, "candidate": asdict(selected), "run": run, "attempt": attempt, "digests": digests,
                "base": base, "fingerprints": fingerprints, "target": target_fingerprint(target, identity),
                "notes": plan.notes_hash,
            }), encoding="utf-8")
        elif checkpoint is None:
            raise ReleaseError("bootstrap_checkpoint_missing")
        elif args.command == "seal":
            phase = "seal"
            if checkpoint.stage == "verified":
                summary("- This candidate is already deployed; the final job will only verify it.")
                return
            if checkpoint.stage == "images":
                check_original_apps(az, read_manifest(az, checkpoint))
                prepared_summary()
                return
            artifact_id = os.environ["TRUSTED_ARTIFACT_ID"]
            digest = "sha256:" + os.environ["TRUSTED_ARTIFACT_DIGEST"].removeprefix("sha256:")
            if checkpoint.attempt != attempt or not NUMBER.fullmatch(artifact_id) or not release.DIGEST.fullmatch(digest):
                raise ReleaseError("bootstrap_manifest_identity_missing")
            document = read_manifest(az, checkpoint, expected_id=artifact_id, expected_digest=digest)
            check_original_apps(az, document)
            checkpoint = az.record_bootstrap(checkpoint, replace(
                checkpoint, stage="update-keepalive", manifest_digest=digest))
            az.create_shell(release.image_ref(az.registry_host, "keepalive", document["digests"]["backend"]), run)
            az.record_bootstrap(checkpoint, replace(checkpoint, stage="images"))
            prepared_summary()
        elif checkpoint.stage == "verified":
            phase = "verify"
            daily = release.Checkpoint.parse(az.tags().get(release.KEY))
            if (daily.selected, daily.run, daily.manifest_attempt, daily.attempt, daily.stage) != (
                    selected, run, checkpoint.manifest_attempt, checkpoint.attempt, "closed"):
                raise ReleaseError("bootstrap_daily_watermark_changed")
            desired = {name: release.image_ref(az.registry_host, name, checkpoint.digests[
                1 if name == "web" else 0]) for name in release.APPS}
            verify(az, checkpoint, desired, plan, attempt)
            summary("- Previously completed first deployment verified; no deployment writes performed.")
        elif checkpoint.stage == "images":
            phase = "complete"
            complete(az, checkpoint, read_manifest(az, checkpoint), plan, attempt)
        else:
            raise ReleaseError("bootstrap_reconciliation_required")
    except ReleaseError as error:
        summary(f"- **First deployment blocked or unconfirmed:** `{error}`. No automatic replay or rollback; "
                "reconcile the checkpoint, Job and schema before retrying.")
        raise SystemExit(f"First deployment blocked: {error}") from None
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as error:
        diagnostic = f"{phase}/{type(error).__name__}"
        summary(f"- **First deployment blocked or unconfirmed:** `{diagnostic}`. "
                "Reconcile the checkpoint, Job and schema before retrying.")
        raise SystemExit(f"First deployment evidence is missing or malformed ({diagnostic}); "
                         "reconcile before retrying.") from None


if __name__ == "__main__":
    main()
