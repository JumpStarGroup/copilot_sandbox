"""One-time, approved stop-first adoption of the existing ACA test environment."""

import argparse
import copy
import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

import aca_release as release
from release_gate import NUMBER, REPO, ReleaseError, approval, candidate, cutover, output, run_identity, summary


WORKFLOW = f"{REPO}/.github/workflows/aca-bootstrap-trusted.yml"
COMPLETE_ENVIRONMENT = "aca-test-bootstrap"
KEY = "bootstrap-checkpoint"
RECOVERY_KEY = "bootstrap-recovery-checkpoint"
CONTINUATION_KEY = "bootstrap-continuation-checkpoint"
MANIFEST = "aca-bootstrap-images.json"
RECOVERY_MANIFEST = "aca-bootstrap-recovery.json"
CONTINUATION_MANIFEST = "aca-bootstrap-continuation.json"
OLD_APPS = ("api", "worker", "web")
FIRST_TAG = "v0.1.3"
PREPARE_BUDGET_SECONDS = 135 * 60
COMPLETE_BUDGET_SECONDS = 85 * 60
CONTINUATION_PREPARE_BUDGET_SECONDS = 60 * 60
CONTINUATION_COMPLETE_BUDGET_SECONDS = 25 * 60
SOURCE = "0004_pat_credential"
TARGET = "0009_keepalive_rules"
ORIGINAL_RUN = "49961704500"
ORIGINAL_ATTEMPT = "1"
ORIGINAL_SHA = "d25acbad8e5725cf33b1c6820a4c4d691e19abb3"
ORIGINAL_TRUSTED_SHA = "b2cb0e73c30c0362acd56450114e497209f2c62f"
FAILED_RUN = "50244236678"
FAILED_ATTEMPT = "1"
FAILED_CANDIDATE_SHA = "213b5986b6fa598911130dfea4b29b642e903db8"
FAILED_TRUSTED_SHA = "f5b1a3429a5a9d4049471d213d351283f378a577"
CONTINUATION_INSPECT_EXECUTION = "job-sandbox-first-migration-h21ig94"
FAILED_CANDIDATE_JOB = "aca-test / Verify first Release candidate"
FAILED_RECOVERY_JOB = "aca-test / Verify evidence and recover the ACA deployment"
FAILED_ARTIFACT_ID = "17204141839"
FAILED_ARTIFACT_DIGEST = "sha256:8abba6aca132fc1c510bbd644ef5b0194c84f9543ddf5473c329ce5f179a7652"
FAILED_EXECUTIONS = {
    "preflight": "job-sandbox-first-migration-si4fhsr",
    "bootstrap": "job-sandbox-first-migration-lqbrerq",
    "upgrade": "job-sandbox-first-migration-6mlivhs",
}
FAILED_API_REVISION = "ca-sandbox-api--r50244236678-a1"
# One-time closeout of v0.1.10: reopen succeeded but final app verification failed at stage "verify".
CLOSEOUT_TAG = "v0.1.10"
CLOSEOUT_SHA = "ef41861eee487f4ef274535cf5e8d46cf6626f96"
CLOSEOUT_RELEASE_ID = "492470586"
CLOSEOUT_RUN = "51009766448"
CLOSEOUT_ATTEMPT = "1"
CLOSEOUT_TRUSTED_SHA = "d921d53040e90f503c9307888eff099fcb3d427e"
CLOSEOUT_ARTIFACT_ID = "17526901717"
CLOSEOUT_ARTIFACT_DIGEST = "sha256:357a14573e00b92897237105e563795f49c59de49a6629880e2b2c78b4c9d46d"
CLOSEOUT_REOPEN_EXECUTION = "job-sandbox-first-migration-rp1dmvj"
CLOSEOUT_JOBS = {
    "aca-test / Verify first Release candidate": "success",
    "aca-test / Verify the failed recovery and continue the ACA deployment": "failure",
    "aca-test / Verify evidence and recover the ACA deployment": "skipped",
}
CLOSEOUT_STEPS = {
    "Validate incident evidence and inspect with the failed run owner": "success",
    "Save one-time continuation evidence": "success",
    "Revalidate evidence and continue recovery": "failure",
}
CLOSEOUT_BUDGET_SECONDS = 45 * 60
APP_READY_SECONDS = 480
SHELL_COMMAND = ["python", "-c", "import time; time.sleep(3600)"]
AZURE_SETTINGS = (
    "AZURE_AUTH_MODE", "AZURE_SUBSCRIPTION_ID", "AZURE_RESOURCE_GROUP", "AZURE_SANDBOX_GROUP",
    "AZURE_REGION", "AZURE_SANDBOX_API_VERSION",
)
RECOVERY_TRANSITIONS = {
    "inspect": {"preflight"},
    "preflight": {"fence"},
    "fence": {"upgrade"},
    "upgrade": {"update-api"},
    "update-api": {"start-api", "update-worker"},
    "start-api": {"update-worker"},
    "update-worker": {"start-worker", "update-keepalive"},
    "start-worker": {"update-keepalive"},
    "update-keepalive": {"start-keepalive", "update-web"},
    "start-keepalive": {"update-web"},
    "update-web": {"start-web", "reopen"},
    "start-web": {"reopen"},
    "reopen": {"verify"},
}
CONTINUATION_TRANSITIONS = {
    "start-api": {"update-worker"},
    "update-worker": {"start-worker", "update-keepalive"},
    "start-worker": {"update-keepalive"},
    "update-keepalive": {"start-keepalive", "update-web"},
    "start-keepalive": {"update-web"},
    "update-web": {"start-web", "reopen"},
    "start-web": {"reopen"},
    "reopen": {"verify"},
    "verify": {"verified"},
}


@dataclass(frozen=True)
class ContinuationCheckpoint:
    stage: str
    selected: release.Candidate
    run: str
    attempt: str
    manifest_digest: str
    original_checkpoint_digest: str

    @classmethod
    def parse(cls, value):
        if not isinstance(value, str) or len(value) > 256:
            raise ReleaseError("bootstrap_continuation_checkpoint_invalid")
        parts = value.split("|")
        if len(parts) != 9:
            raise ReleaseError("bootstrap_continuation_checkpoint_invalid")
        protocol, stage, tag, release_id, sha, run, attempt, manifest_digest, original_digest = parts
        if (protocol != "1" or stage not in set(CONTINUATION_TRANSITIONS) | {"verified"}
                or not release.VERSION.fullmatch(tag) or not release.NUMBER.fullmatch(release_id)
                or not release.SHA.fullmatch(sha) or not release.NUMBER.fullmatch(run)
                or not release.ATTEMPT.fullmatch(attempt) or attempt != "1"
                or not re.fullmatch(r"[a-f0-9]{64}", manifest_digest)
                or not re.fullmatch(r"[a-f0-9]{64}", original_digest)):
            raise ReleaseError("bootstrap_continuation_checkpoint_invalid")
        checkpoint = cls(stage, release.Candidate(tag, sha, release_id), run, attempt,
                         manifest_digest, original_digest)
        if checkpoint.encode() != value:
            raise ReleaseError("bootstrap_continuation_checkpoint_invalid")
        return checkpoint

    def encode(self):
        return "|".join(("1", self.stage, self.selected.tag, self.selected.release_id, self.selected.sha,
                         self.run, self.attempt, self.manifest_digest, self.original_checkpoint_digest))


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def target_fingerprint(target, identity, *, legacy=False):
    excluded = {"github_environment_id", "oidc_subject"}
    if legacy:
        excluded.add("log_workspace")
    return fingerprint({key: value for key, value in target.items() if key not in excluded}
                       | {"keepalive_identity": identity})


def assert_tag_capacity(tags, additional):
    keys = {key.casefold() for key in tags}
    if len(keys) != len(tags) or any(key.casefold() in keys for key in additional):
        raise ReleaseError("bootstrap_tag_collision")
    if len(tags) + len(additional) > 50:
        raise ReleaseError("bootstrap_tag_capacity_exceeded")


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

    def recovery_checkpoint(self):
        value = self.tags().get(RECOVERY_KEY)
        return release.Checkpoint.parse(value) if value is not None else None

    def continuation_checkpoint(self):
        value = self.tags().get(CONTINUATION_KEY)
        return ContinuationCheckpoint.parse(value) if value is not None else None

    def record_continuation(self, original, recovery, previous, current):
        tags = self.tags()
        if (tags.get(KEY) != original.encode()
                or tags.get(RECOVERY_KEY) != recovery.encode()
                or release.KEY in tags or tags.get(CONTINUATION_KEY) != (previous.encode() if previous else None)):
            raise ReleaseError("bootstrap_continuation_checkpoint_conflict")
        run, attempt = run_identity()
        if (current.selected.version <= release.Candidate("v0.1.7", FAILED_CANDIDATE_SHA, "1").version
                or current.run != run or current.attempt != attempt or attempt != "1"
                or current.selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
                or current.manifest_digest != os.environ["TRUSTED_ARTIFACT_DIGEST"].removeprefix("sha256:")
                or current.original_checkpoint_digest != hashlib.sha256(recovery.encode().encode()).hexdigest()):
            raise ReleaseError("bootstrap_continuation_checkpoint_identity_mismatch")
        if previous is None:
            if current.stage != "start-api":
                raise ReleaseError("bootstrap_continuation_transition_rejected")
        elif (current.stage not in CONTINUATION_TRANSITIONS.get(previous.stage, set())
              or (current.selected, current.run, current.attempt, current.manifest_digest,
                  current.original_checkpoint_digest)
              != (previous.selected, previous.run, previous.attempt, previous.manifest_digest,
                  previous.original_checkpoint_digest)):
            raise ReleaseError("bootstrap_continuation_transition_rejected")
        if previous is None:
            assert_tag_capacity(tags, (CONTINUATION_KEY, release.KEY))
        preserved = {key: value for key, value in tags.items() if key != CONTINUATION_KEY}
        self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01",
                 method="PATCH", payload={"operation": "Merge",
                                          "properties": {"tags": {CONTINUATION_KEY: current.encode()}}})
        actual = self.tags()
        if (actual.get(KEY) != original.encode() or actual.get(RECOVERY_KEY) != recovery.encode()
                or actual.get(release.KEY) is not None or actual.get(CONTINUATION_KEY) != current.encode()
                or {key: value for key, value in actual.items() if key != CONTINUATION_KEY} != preserved):
            raise ReleaseError("bootstrap_continuation_checkpoint_unknown")
        return current

    def finish_continuation(self, original, recovery, previous, current, daily):
        tags = self.tags()
        if (tags.get(KEY) != original.encode() or tags.get(RECOVERY_KEY) != recovery.encode()
                or tags.get(CONTINUATION_KEY) != previous.encode() or release.KEY in tags):
            raise ReleaseError("bootstrap_continuation_final_checkpoint_conflict")
        if (previous.stage != "verify" or current.stage != "verified"
                or (current.selected, current.run, current.attempt, current.manifest_digest,
                    current.original_checkpoint_digest)
                != (previous.selected, previous.run, previous.attempt, previous.manifest_digest,
                    previous.original_checkpoint_digest)
                or daily.stage != "closed"
                or (daily.selected, daily.run, daily.manifest_attempt, daily.attempt)
                != (current.selected, current.run, current.attempt, current.attempt)
                or daily.manifest_digest is not None or daily.digests is not None):
            raise ReleaseError("bootstrap_continuation_final_state_invalid")
        assert_tag_capacity(tags, (release.KEY,))
        preserved = {key: value for key, value in tags.items()
                     if key not in {CONTINUATION_KEY, release.KEY}}
        self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01",
                 method="PATCH", payload={"operation": "Merge", "properties": {
                     "tags": {CONTINUATION_KEY: current.encode(), release.KEY: daily.encode()}}})
        actual = self.tags()
        if (actual.get(KEY) != original.encode() or actual.get(RECOVERY_KEY) != recovery.encode()
                or actual.get(CONTINUATION_KEY) != current.encode() or actual.get(release.KEY) != daily.encode()
                or {key: value for key, value in actual.items()
                    if key not in {CONTINUATION_KEY, release.KEY}} != preserved):
            raise ReleaseError("bootstrap_continuation_final_checkpoint_unknown")

    def record_recovery(self, original, previous, current):
        tags = self.tags()
        if (tags.get(KEY) != original.encode()
                or tags.get(RECOVERY_KEY) != (previous.encode() if previous else None)
                or release.KEY in {key.casefold() for key in tags}):
            raise ReleaseError("bootstrap_recovery_checkpoint_conflict")
        run, attempt = run_identity()
        if (current.selected.version <= release.Candidate(FIRST_TAG, ORIGINAL_SHA, "1").version
                or current.run != run or current.attempt != attempt
                or attempt != "1"
                or current.manifest_attempt != attempt
                or current.selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
                or not current.manifest_digest or not release.DIGEST.fullmatch(current.manifest_digest)):
            raise ReleaseError("bootstrap_recovery_checkpoint_identity_mismatch")
        if previous is None:
            if current.stage != "inspect":
                raise ReleaseError("bootstrap_recovery_transition_rejected")
        elif (current.stage not in RECOVERY_TRANSITIONS.get(previous.stage, set())
              or (current.selected, current.run, current.manifest_attempt, current.manifest_digest)
              != (previous.selected, previous.run, previous.manifest_attempt, previous.manifest_digest)):
            raise ReleaseError("bootstrap_recovery_transition_rejected")
        if previous is None:
            assert_tag_capacity(tags, (RECOVERY_KEY,))
        preserved = {key: value for key, value in tags.items() if key != RECOVERY_KEY}
        self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01",
                 method="PATCH", payload={"operation": "Merge",
                                          "properties": {"tags": {RECOVERY_KEY: current.encode()}}})
        actual = self.tags()
        if (actual.get(KEY) != original.encode() or actual.get(RECOVERY_KEY) != current.encode()
                or release.KEY in {key.casefold() for key in actual}
                or {key: value for key, value in actual.items() if key != RECOVERY_KEY} != preserved):
            raise ReleaseError("bootstrap_recovery_checkpoint_unknown")
        return current

    def finish_recovery(self, original, previous, recovered, daily):
        tags = self.tags()
        if (tags.get(KEY) != original.encode() or tags.get(RECOVERY_KEY) != previous.encode()
                or release.KEY in {key.casefold() for key in tags}):
            raise ReleaseError("bootstrap_recovery_final_checkpoint_conflict")
        if (previous.stage != "verify" or recovered.stage != "verified" or daily.stage != "closed"
                or (recovered.selected, recovered.run, recovered.manifest_attempt)
                != (previous.selected, previous.run, previous.manifest_attempt)
                or (daily.selected, daily.run, daily.manifest_attempt, daily.attempt)
                != (recovered.selected, recovered.run, recovered.manifest_attempt, recovered.attempt)
                or recovered.manifest_digest is not None or recovered.digests is None or len(recovered.digests) != 2
                or daily.manifest_digest is not None or daily.digests is not None):
            raise ReleaseError("bootstrap_recovery_final_state_invalid")
        assert_tag_capacity(tags, (release.KEY,))
        preserved = {key: value for key, value in tags.items() if key not in {RECOVERY_KEY, release.KEY}}
        self.arm(self.apps["web"] + "/providers/Microsoft.Resources/tags/default", "2021-04-01",
                 method="PATCH", payload={"operation": "Merge", "properties": {"tags": {
                     RECOVERY_KEY: recovered.encode(), release.KEY: daily.encode()}}})
        actual = self.tags()
        if (actual.get(KEY) != original.encode() or actual.get(RECOVERY_KEY) != recovered.encode()
                or actual.get(release.KEY) != daily.encode()
                or {key: value for key, value in actual.items() if key not in {RECOVERY_KEY, release.KEY}}
                != preserved):
            raise ReleaseError("bootstrap_recovery_final_checkpoint_unknown")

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

    def assert_shell(self, image, *, require_secret, expected_run=None):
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
                or template["scale"].get("rules")
                or record.get("tags", {}).get("bootstrap-run") != (expected_run or run_identity()[0])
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

    def configured_template(self, name, template, image, suffix, client_id):
        template = copy.deepcopy(template)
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
                if not isinstance(client_id, str) or not client_id:
                    raise ReleaseError("keepalive_azure_configuration_missing")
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
        return template

    def configure(self, name, image, suffix, client_id):
        props = (self.checked(name, self.apps[name]) if name == "keepalive"
                 else self.legacy_app(name))["properties"]
        template = self.configured_template(name, props["template"], image, suffix, client_id)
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
        check_original_app(az, document, name)


def check_original_apps_except_api(az, document):
    for name in ("worker", "web"):
        check_original_app(az, document, name)


def check_original_app(az, document, name):
    record = az.legacy_app(name)
    if (configuration(record) != document["fingerprints"][name]
            or release.checked_digest(release.single(record["properties"]["template"])["image"])
            != document["base"][name]):
        raise ReleaseError(f"{name}_legacy_configuration_changed")


def original_release_evidence(az, checkpoint):
    expected = release.Checkpoint("inspect", release.Candidate(FIRST_TAG, ORIGINAL_SHA, checkpoint.selected.release_id),
                                  ORIGINAL_RUN, ORIGINAL_ATTEMPT, ORIGINAL_ATTEMPT,
                                  manifest_digest=checkpoint.manifest_digest)
    if (checkpoint != expected or not checkpoint.manifest_digest
            or not release.DIGEST.fullmatch(checkpoint.manifest_digest)):
        raise ReleaseError("bootstrap_original_checkpoint_mismatch")

    run_path = f"/actions/runs/{ORIGINAL_RUN}"
    run = release.github(f"{run_path}/attempts/{ORIGINAL_ATTEMPT}")
    current_run = release.github(run_path)
    if str(current_run.get("run_attempt")) != ORIGINAL_ATTEMPT:
        raise ReleaseError("bootstrap_original_attempt_history_changed")
    for record in (run, current_run):
        if (str(record.get("id")) != ORIGINAL_RUN or str(record.get("run_attempt")) != ORIGINAL_ATTEMPT
                or record.get("event") != "release" or record.get("status") != "completed"
                or record.get("conclusion") != "failure" or record.get("head_sha") != ORIGINAL_SHA):
            raise ReleaseError("bootstrap_original_run_mismatch")
        workflows = record.get("referenced_workflows", [])
        if len(workflows) != 1:
            raise ReleaseError("bootstrap_original_workflow_mismatch")
        path, _, ref = workflows[0].get("path", "").partition("@")
        if (path.casefold() != WORKFLOW.casefold() or workflows[0].get("sha") != ORIGINAL_TRUSTED_SHA
                or (ref or workflows[0].get("ref")) != ORIGINAL_TRUSTED_SHA):
            raise ReleaseError("bootstrap_original_workflow_mismatch")

    record = release.github(f"/releases/tags/{quote(FIRST_TAG, safe='')}")
    if (str(record.get("id")) != checkpoint.selected.release_id or record.get("tag_name") != FIRST_TAG
            or record.get("draft") is not False or record.get("prerelease") is not False
            or record.get("immutable") is not True or not record.get("published_at")):
        raise ReleaseError("bootstrap_original_release_mismatch")
    ref = release.github(f"/git/ref/tags/{quote(FIRST_TAG, safe='')}")["object"]
    for _ in range(8):
        if ref["type"] != "tag":
            break
        if not release.SHA.fullmatch(ref["sha"]):
            raise ReleaseError("bootstrap_original_tag_invalid")
        ref = release.github(f"/git/tags/{ref['sha']}")["object"]
    if ref.get("type") != "commit" or ref.get("sha") != ORIGINAL_SHA:
        raise ReleaseError("bootstrap_original_tag_mismatch")

    plan = cutover(record.get("body") or "")
    if (plan.mode, plan.source, plan.target) != ("maintenance", SOURCE, TARGET):
        raise ReleaseError("bootstrap_original_release_notes_mismatch")
    return run, plan


def original_artifact(az, checkpoint, old_plan):
    name = f"aca-bootstrap-images-{ORIGINAL_ATTEMPT}"
    listing = release.github(f"/actions/runs/{ORIGINAL_RUN}/artifacts?name={name}")["artifacts"]
    if len(listing) != 1 or listing[0].get("expired") is not False or listing[0].get("name") != name:
        raise ReleaseError("bootstrap_original_artifact_missing")
    artifact = listing[0]
    if (not NUMBER.fullmatch(str(artifact.get("id")))
            or artifact.get("digest") != checkpoint.manifest_digest):
        raise ReleaseError("bootstrap_original_artifact_mismatch")
    document = release.download_document(
        ORIGINAL_RUN, name, MANIFEST, expected_digest=checkpoint.manifest_digest,
        expected_id=str(artifact["id"]),
    )
    if (set(document) != {"protocol", "candidate", "run", "attempt", "digests", "base", "fingerprints",
                          "target", "notes"}
            or document.get("protocol") != 1
            or document.get("candidate") != asdict(checkpoint.selected)
            or (document.get("run"), document.get("attempt")) != (ORIGINAL_RUN, ORIGINAL_ATTEMPT)
            or document.get("target") != target_fingerprint(az.target, az.identity, legacy=True)
            or document.get("notes") != old_plan.notes_hash
            or set(document.get("base", {})) != set(OLD_APPS)
            or set(document.get("fingerprints", {})) != set(OLD_APPS)
            or set(document.get("digests", {})) != {"backend", "web"}
            or not all(release.DIGEST.fullmatch(value) for value in
                       [*document["base"].values(), *document["digests"].values()])
            or not all(re.fullmatch(r"[a-f0-9]{64}", value) for value in document["fingerprints"].values())):
        raise ReleaseError("bootstrap_original_manifest_mismatch")
    return artifact, document


def verify_original_preflight(az, original_run, document, *, additional_expected=()):
    az.job_template()
    executions = az.arm(az.job + "/executions")
    items = executions.get("value")
    if executions.get("nextLink") or not isinstance(items, list):
        raise ReleaseError("bootstrap_original_execution_history_incomplete")
    correlation = f"{ORIGINAL_RUN}-{ORIGINAL_ATTEMPT}-preflight"
    matches = [
        item for item in items
        if isinstance(item, dict)
        and isinstance(item.get("properties"), dict)
        and isinstance(item["properties"].get("template"), dict)
        and isinstance(item["properties"]["template"].get("containers"), list)
        and any(isinstance(container, dict) and isinstance(container.get("args"), list)
                and len(container["args"]) > 1 and container["args"][1] == correlation
                for container in item["properties"]["template"]["containers"])
    ]
    if len(matches) != 1:
        raise ReleaseError("bootstrap_original_execution_history_incomplete")
    execution = matches[0]
    execution_id = execution.get("id")
    if not isinstance(execution_id, str):
        raise ReleaseError("bootstrap_original_preflight_not_successful")
    name = execution_id.rsplit("/", 1)[-1]
    if (not re.fullmatch(r"[a-z0-9-]{1,95}", name)
            or execution_id.lower() != f"{az.job}/executions/{name}".lower()
            or execution.get("properties", {}).get("status") != "Succeeded"):
        raise ReleaseError("bootstrap_original_preflight_not_successful")
    props = execution["properties"]
    container = release.single(props["template"])
    started_at = props.get("startTime")
    expected_image = release.image_ref(az.registry_host, "api", document["digests"]["backend"])
    if (not isinstance(started_at, str) or container.get("name") != "migration"
            or container.get("image") != expected_image
            or container.get("command") != ["python", "-m", "backend.cloud_release"]
            or container.get("args") != ["preflight", correlation, ORIGINAL_SHA]
            or container.get("env") != [
                {"name": "DATABASE_URL", "secretRef": release.MIGRATION_SECRET},
                {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
                {"name": "MYSQL_HOST", "value": az.target["mysql_host"]},
            ]):
        raise ReleaseError("bootstrap_original_preflight_execution_mismatch")
    az.assert_execution_history((execution_id, *additional_expected), allow_terminal_before=started_at)

    def instant(value, delta):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc) + delta
        return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")

    interval = (instant(original_run["created_at"], timedelta(minutes=-10)),
                instant(original_run["updated_at"], timedelta(minutes=10)))
    result = az.job_result(name, correlation, "preflight", interval=interval)
    if result != {"action": "preflight", "correlation": correlation, "source": SOURCE,
                  "target": TARGET, "result": "legacy_snapshot_unfenced"}:
        raise ReleaseError("bootstrap_original_preflight_evidence_mismatch")
    return execution_id, started_at


def recovery_prepare(az, selected, plan, run, attempt, candidate_dir, original_dir):
    plan.check_window(PREPARE_BUDGET_SECONDS)
    original = az.bootstrap_checkpoint()
    if original is None:
        raise ReleaseError("bootstrap_original_checkpoint_missing")
    original_run, old_plan = original_release_evidence(az, original)
    artifact, document = original_artifact(az, original, old_plan)
    if selected.sha == ORIGINAL_SHA:
        raise ReleaseError("bootstrap_recovery_candidate_is_original")
    if (az.recovery_checkpoint() is not None
            or release.KEY in {key.casefold() for key in az.tags()}):
        raise ReleaseError("bootstrap_recovery_state_already_exists")
    assert_tag_capacity(az.tags(), (RECOVERY_KEY, release.KEY))

    check_original_apps(az, document)
    for name in (*OLD_APPS, "keepalive"):
        if not az.stopped_legacy(name):
            raise ReleaseError("bootstrap_application_not_stopped")
    az.assert_shell(release.image_ref(
        az.registry_host, "keepalive", document["digests"]["backend"]),
        require_secret=True, expected_run=ORIGINAL_RUN)
    verify_original_preflight(az, original_run, document)

    old_context = release.archive_manifest(original_dir, ORIGINAL_SHA)
    new_context = release.archive_manifest(candidate_dir, selected.sha)
    if old_context != new_context:
        raise ReleaseError("bootstrap_recovery_build_context_changed")
    _, host = release.registry(az)
    verified_digests = release.images(
        az, host, selected, run, attempt, candidate_dir, prior=document["digests"])
    if verified_digests != document["digests"]:
        raise ReleaseError("bootstrap_recovery_image_digest_mismatch")

    recovery = {
        "protocol": 1,
        "candidate": asdict(selected),
        "run": run,
        "attempt": attempt,
        "notes": plan.notes_hash,
        "target": target_fingerprint(az.target, az.identity),
        "original": {
            "checkpoint": original.encode(),
            "candidate": asdict(original.selected),
            "run": original.run,
            "attempt": original.attempt,
            "release_id": original.selected.release_id,
            "trusted_sha": ORIGINAL_TRUSTED_SHA,
            "artifact_id": str(artifact["id"]),
            "artifact_digest": original.manifest_digest,
            "notes": document["notes"],
        },
        "digests": document["digests"],
        "base": document["base"],
        "fingerprints": document["fingerprints"],
        "build_context": hashlib.sha256(json.dumps(
            old_context, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
    }
    Path(RECOVERY_MANIFEST).write_text(
        json.dumps(recovery, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    summary(f"- Recovery evidence is read-only and bound to original run `{ORIGINAL_RUN}/{ORIGINAL_ATTEMPT}`. "
            "Original immutable digests retained; candidate source context matched.")


def read_recovery_manifest(az, original, selected, *, run, attempt, notes_hash, expected_id, expected_digest):
    document = release.download_document(
        run, f"aca-bootstrap-recovery-{attempt}", RECOVERY_MANIFEST,
        expected_digest=expected_digest, expected_id=expected_id,
    )
    expected_fields = {"protocol", "candidate", "run", "attempt", "notes", "target", "original",
                       "digests", "base", "fingerprints", "build_context"}
    original_fields = {"checkpoint", "candidate", "run", "attempt", "release_id", "trusted_sha",
                       "artifact_id", "artifact_digest", "notes"}
    if (set(document) != expected_fields or document.get("protocol") != 1
            or document.get("run") != run or document.get("attempt") != attempt
            or document.get("candidate") != asdict(selected)
            or document.get("notes") != notes_hash or document.get("target") != target_fingerprint(az.target, az.identity)
            or not isinstance(document.get("original"), dict)
            or set(document["original"]) != original_fields
            or document["original"].get("checkpoint") != original.encode()
            or document["original"].get("candidate") != asdict(original.selected)
            or (document["original"].get("run"), document["original"].get("attempt"))
            != (ORIGINAL_RUN, ORIGINAL_ATTEMPT)
            or document["original"].get("trusted_sha") != ORIGINAL_TRUSTED_SHA
            or document["original"].get("artifact_digest") != original.manifest_digest
            or not NUMBER.fullmatch(document["original"].get("artifact_id", ""))
            or not re.fullmatch(r"[a-f0-9]{64}", document["original"].get("notes", ""))
            or set(document.get("digests", {})) != {"backend", "web"}
            or not all(release.DIGEST.fullmatch(value) for value in
                       [*document["digests"].values(), *document.get("base", {}).values()])
            or set(document.get("base", {})) != set(OLD_APPS)
            or set(document.get("fingerprints", {})) != set(OLD_APPS)
            or not all(re.fullmatch(r"[a-f0-9]{64}", value) for value in document["fingerprints"].values())
            or not re.fullmatch(r"[a-f0-9]{64}", document.get("build_context", ""))):
        raise ReleaseError("bootstrap_recovery_manifest_mismatch")
    return document


def failed_recovery_release():
    run_path = f"/actions/runs/{FAILED_RUN}"
    run = release.github(f"{run_path}/attempts/{FAILED_ATTEMPT}")
    current_run = release.github(run_path)
    if str(current_run.get("run_attempt")) != FAILED_ATTEMPT:
        raise ReleaseError("bootstrap_continuation_original_attempt_changed")
    for record in (run, current_run):
        workflows = record.get("referenced_workflows", [])
        if (str(record.get("id")) != FAILED_RUN or str(record.get("run_attempt")) != FAILED_ATTEMPT
                or record.get("event") != "release" or record.get("status") != "completed"
                or record.get("conclusion") != "failure" or record.get("head_sha") != FAILED_CANDIDATE_SHA
                or len(workflows) != 1):
            raise ReleaseError("bootstrap_continuation_original_run_mismatch")
        path, _, ref = workflows[0].get("path", "").partition("@")
        if (path.casefold() != WORKFLOW.casefold() or workflows[0].get("sha") != FAILED_TRUSTED_SHA
                or (ref or workflows[0].get("ref")) != FAILED_TRUSTED_SHA):
            raise ReleaseError("bootstrap_continuation_original_workflow_mismatch")
    jobs_response = release.github(f"{run_path}/attempts/{FAILED_ATTEMPT}/jobs?per_page=100")
    jobs = jobs_response.get("jobs")
    if jobs_response.get("total_count") != 2 or not isinstance(jobs, list) or len(jobs) != 2:
        raise ReleaseError("bootstrap_continuation_original_jobs_incomplete")
    candidate_job, recovery_job = verify_failed_recovery_jobs(jobs)
    if (any(str(item.get("run_attempt")) != FAILED_ATTEMPT
            for item in (candidate_job, recovery_job))
            or candidate_job.get("conclusion") != "success"
            or recovery_job.get("conclusion") != "failure"):
        raise ReleaseError("bootstrap_continuation_original_jobs_mismatch")
    steps = recovery_job.get("steps")
    if not isinstance(steps, list):
        raise ReleaseError("bootstrap_continuation_original_steps_missing")
    step_results = {item.get("name"): item.get("conclusion") for item in steps if isinstance(item, dict)}
    if (step_results.get("Verify original evidence and reused images") != "success"
            or step_results.get("Save inspect recovery evidence") != "success"
            or step_results.get("Revalidate approval and evidence, preflight and recover") != "failure"):
        raise ReleaseError("bootstrap_continuation_original_steps_mismatch")

    record = release.github(f"/releases/tags/{quote('v0.1.7', safe='')}")
    if (record.get("tag_name") != "v0.1.7" or record.get("draft") is not False
            or record.get("prerelease") is not False or record.get("immutable") is not True
            or not record.get("published_at") or record.get("target_commitish") not in {"main", FAILED_CANDIDATE_SHA}):
        raise ReleaseError("bootstrap_continuation_original_release_mismatch")
    release_id = str(record.get("id"))
    if not NUMBER.fullmatch(release_id):
        raise ReleaseError("bootstrap_continuation_original_release_mismatch")
    ref = release.github("/git/ref/tags/v0.1.7")["object"]
    for _ in range(8):
        if ref["type"] != "tag":
            break
        if not release.SHA.fullmatch(ref["sha"]):
            raise ReleaseError("bootstrap_continuation_original_tag_invalid")
        ref = release.github(f"/git/tags/{ref['sha']}")["object"]
    if ref.get("type") != "commit" or ref.get("sha") != FAILED_CANDIDATE_SHA:
        raise ReleaseError("bootstrap_continuation_original_tag_mismatch")
    plan = cutover(record.get("body") or "")
    section = re.search(r"^## Migration and downtime[ \t]*\r?$\n(.*?)(?=^## |\Z)",
                        record.get("body") or "", re.M | re.S)
    if (section is None or (plan.mode, plan.source, plan.target) != ("maintenance", SOURCE, TARGET)
            or plan.window is None
            or re.findall(r"^Recovery: ([^\r\n]*)\r?$", section[1], re.M) != [FIRST_TAG]):
        raise ReleaseError("bootstrap_continuation_original_release_notes_mismatch")
    return release.Candidate("v0.1.7", FAILED_CANDIDATE_SHA, release_id), record, run, plan


def verify_failed_recovery_jobs(jobs):
    if not isinstance(jobs, list) or len(jobs) != 2:
        raise ReleaseError("bootstrap_continuation_original_jobs_incomplete")
    by_name = {item.get("name"): item for item in jobs if isinstance(item, dict)}
    candidate_job = by_name.get(FAILED_CANDIDATE_JOB)
    recovery_job = by_name.get(FAILED_RECOVERY_JOB)
    if len(by_name) != 2 or not candidate_job or not recovery_job:
        raise ReleaseError("bootstrap_continuation_original_jobs_mismatch")
    return candidate_job, recovery_job


def _utc_datetime(value):
    if not isinstance(value, str):
        raise ValueError
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError
    return result.astimezone(timezone.utc)


def _job_interval(started, ended):
    start = _utc_datetime(started)
    end = _utc_datetime(ended)
    if end < start:
        raise ReleaseError("bootstrap_continuation_execution_time_invalid")
    return ((start - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            (end + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ"))


def assert_continuation_history(az, expected_ids, cutoff, *, inspect_execution=None, reopen_execution=None):
    az.assert_execution_history(expected_ids, allow_terminal_before=cutoff)
    history = az.arm(az.job + "/executions")
    items = history.get("value")
    if history.get("nextLink") or not isinstance(items, list):
        raise ReleaseError("bootstrap_continuation_history_incomplete")
    allowed = {
        f"{FAILED_RUN}-{FAILED_ATTEMPT}-inspect": inspect_execution,
        f"{FAILED_RUN}-{FAILED_ATTEMPT}-reopen": reopen_execution,
    }
    observed = set()
    for item in items:
        execution_id = item.get("id") if isinstance(item, dict) else None
        if (not isinstance(execution_id, str)
                or execution_id.rsplit("/", 1)[0].lower() != f"{az.job}/executions".lower()
                or not re.fullmatch(r"[a-z0-9-]{1,95}", execution_id.rsplit("/", 1)[-1])
                or execution_id.lower() in observed):
            raise ReleaseError("bootstrap_continuation_history_incomplete")
        observed.add(execution_id.lower())
        execution = az.arm(execution_id)
        if not isinstance(execution, dict) or execution.get("id", "").lower() != execution_id.lower():
            raise ReleaseError("bootstrap_continuation_history_incomplete")
        props = execution.get("properties")
        template = props.get("template") if isinstance(props, dict) else None
        containers = template.get("containers") if isinstance(template, dict) else None
        if not isinstance(containers, list) or not containers:
            raise ReleaseError("bootstrap_continuation_history_incomplete")
        for container in containers:
            if not isinstance(container, dict):
                raise ReleaseError("bootstrap_continuation_history_incomplete")
            command, args = container.get("command"), container.get("args")
            if (not isinstance(command, list) or not command or not isinstance(args, list) or not args
                    or not all(isinstance(value, str) for value in (*command, *args))):
                raise ReleaseError("bootstrap_continuation_history_incomplete")
            for correlation, permitted_id in allowed.items():
                if any(correlation in value for value in (*command, *args)) and (
                        permitted_id is None or execution_id.lower() != permitted_id.lower()):
                    raise ReleaseError("bootstrap_continuation_correlation_already_used")
    if not {value.lower() for value in expected_ids}.issubset(observed):
        raise ReleaseError("bootstrap_continuation_history_incomplete")
    az.assert_execution_history(expected_ids, allow_terminal_before=cutoff)


def execution_resources(resources):
    # ARM execution GETs report an unset ephemeralStorage as "" while the Job template omits it.
    if isinstance(resources, dict) and resources.get("ephemeralStorage") == "":
        return {key: value for key, value in resources.items() if key != "ephemeralStorage"}
    return resources


def verify_failed_recovery_executions(
        az, original_execution, cutoff, old_document, old_plan, *, additional_expected=()):
    expected_ids = tuple(f"{az.job}/executions/{name}" for name in FAILED_EXECUTIONS.values())
    az.assert_execution_history(
        (original_execution, *expected_ids, *additional_expected), allow_terminal_before=cutoff)
    container_template = az.job_template()
    expected_image = release.image_ref(az.registry_host, "api", old_document["digests"]["backend"])
    job_expectations = {
        "preflight": ("legacy_snapshot_unfenced", ""),
        "bootstrap": ("bootstrap_fenced", ""),
        "upgrade": ("migrated", SOURCE),
    }
    for action, name in FAILED_EXECUTIONS.items():
        execution_id = f"{az.job}/executions/{name}"
        response = az.arm(execution_id)
        if response.get("id", "").lower() != execution_id.lower():
            raise ReleaseError("bootstrap_continuation_execution_identity_mismatch")
        props = response["properties"]
        container = release.single(props["template"])
        correlation = f"{FAILED_RUN}-{FAILED_ATTEMPT}-{action}"
        source = job_expectations[action][1]
        if (props.get("status") != "Succeeded" or container.get("name") != "migration"
                or container.get("image") != expected_image
                or container.get("command") != ["python", "-m", "backend.cloud_release"]
                or container.get("args") != [action, correlation, FAILED_CANDIDATE_SHA] + ([source] if source else [])
                or container.get("env") != [
                    {"name": "DATABASE_URL", "secretRef": release.MIGRATION_SECRET},
                    {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
                    {"name": "MYSQL_HOST", "value": az.target["mysql_host"]},
                ] or execution_resources(container.get("resources")) != container_template.get("resources")):
            raise ReleaseError("bootstrap_continuation_execution_mismatch")
        interval = _job_interval(props.get("startTime"), props.get("endTime"))
        receipt = az.job_result(name, correlation, action, interval=interval)
        expected = {"action": action, "correlation": correlation, "source": SOURCE,
                    "target": TARGET, "result": job_expectations[action][0]}
        if action != "preflight":
            expected["gate"] = "fenced"
        if receipt != expected:
            raise ReleaseError("bootstrap_continuation_execution_receipt_mismatch")
    return expected_ids


def project_api_revision_template(template, app_template, suffix):
    # ARM revision GETs leave these App template fields null or omit them.
    projected = copy.deepcopy(template)
    if projected.get("revisionSuffix", "") is None:
        projected["revisionSuffix"] = suffix
    scale, app_scale = projected.get("scale"), app_template.get("scale")
    if isinstance(scale, dict) and isinstance(app_scale, dict):
        for key in ("cooldownPeriod", "pollingInterval"):
            if key in scale and scale[key] is None and key in app_scale:
                scale[key] = app_scale[key]
    resources = release.single(projected).get("resources")
    app_resources = release.single(app_template).get("resources")
    if isinstance(resources, dict) and isinstance(app_resources, dict) and "ephemeralStorage" in app_resources:
        resources.setdefault("ephemeralStorage", app_resources["ephemeralStorage"])
    return projected


def verify_failed_api_revision(az, document, client_id):
    record = az.legacy_app("api")
    props = record["properties"]
    if (props.get("runningStatus") != "Stopped"
            or props.get("latestRevisionName") != FAILED_API_REVISION
            or props.get("latestReadyRevisionName") != FAILED_API_REVISION
            or not az.stopped_legacy("api")):
        raise ReleaseError("bootstrap_continuation_api_revision_state_mismatch")
    revisions = az.revisions("api")
    target_revisions = [item for item in revisions if item.get("name") == FAILED_API_REVISION]
    if len(target_revisions) != 1:
        raise ReleaseError("bootstrap_continuation_api_revision_missing")
    target = target_revisions[0]["properties"]
    old_image = release.image_ref(az.registry_host, "api", document["base"]["api"])
    baseline = []
    for item in revisions:
        template = item.get("properties", {}).get("template")
        if isinstance(template, dict) and release.single(template).get("image") == old_image:
            baseline.append(item)
    if len(baseline) != 1:
        raise ReleaseError("bootstrap_continuation_api_baseline_revision_ambiguous")
    app_template = props["template"]
    baseline_template = project_api_revision_template(baseline[0]["properties"]["template"], app_template, "")
    baseline_record = copy.deepcopy(record)
    baseline_record["properties"]["template"] = baseline_template
    if (configuration(baseline_record) != document["fingerprints"]["api"]
            or release.checked_digest(release.single(baseline_template)["image"]) != document["base"]["api"]):
        raise ReleaseError("bootstrap_continuation_api_baseline_mismatch")
    expected_image = release.image_ref(az.registry_host, "api", document["digests"]["backend"])
    suffix = f"r{FAILED_RUN}-a{FAILED_ATTEMPT}"
    expected_template = az.configured_template("api", baseline_template, expected_image, suffix, client_id)
    active = [item for item in revisions if item.get("properties", {}).get("active") is True]
    target_template = target.get("template")
    if (len(active) != 1 or active[0].get("name") != FAILED_API_REVISION
            or target.get("provisioningState") != "Provisioned" or target.get("healthState") != "Healthy"
            or target.get("replicas") != 0 or app_template != expected_template
            or not isinstance(target_template, dict)
            or project_api_revision_template(target_template, expected_template, suffix) != expected_template):
        raise ReleaseError("bootstrap_continuation_api_configuration_mismatch")
    return expected_image, FAILED_API_REVISION


def continuation_source_evidence(az, selected, plan, run, attempt, candidate_dir, original_dir,
                                 *, expected_inspect_execution=None):
    original = az.bootstrap_checkpoint()
    if original is None:
        raise ReleaseError("bootstrap_original_checkpoint_missing")
    original_run, original_plan = original_release_evidence(az, original)
    old_artifact, old_document = original_artifact(az, original, original_plan)
    old_selected, old_release, failed_run, failed_plan = failed_recovery_release()
    if az.recovery_checkpoint() != release.Checkpoint(
            "update-api", old_selected, FAILED_RUN, FAILED_ATTEMPT, FAILED_ATTEMPT,
            manifest_digest=FAILED_ARTIFACT_DIGEST):
        raise ReleaseError("bootstrap_continuation_recovery_checkpoint_mismatch")
    artifact_listing = release.github(
        f"/actions/runs/{FAILED_RUN}/artifacts?name=aca-bootstrap-recovery-{FAILED_ATTEMPT}")["artifacts"]
    if (len(artifact_listing) != 1 or str(artifact_listing[0].get("id")) != FAILED_ARTIFACT_ID
            or artifact_listing[0].get("expired") is not False
            or artifact_listing[0].get("digest") != FAILED_ARTIFACT_DIGEST):
        raise ReleaseError("bootstrap_continuation_recovery_artifact_mismatch")
    old_manifest = read_recovery_manifest(
        az, original, old_selected, run=FAILED_RUN, attempt=FAILED_ATTEMPT,
        notes_hash=failed_plan.notes_hash, expected_id=FAILED_ARTIFACT_ID,
        expected_digest=FAILED_ARTIFACT_DIGEST)
    if (old_manifest["original"]["artifact_digest"] != original.manifest_digest
            or old_manifest["original"]["artifact_id"] != str(old_artifact["id"])
            or old_manifest["digests"] != old_document["digests"]
            or old_manifest["base"] != old_document["base"]
            or old_manifest["fingerprints"] != old_document["fingerprints"]):
        raise ReleaseError("bootstrap_continuation_original_binding_mismatch")
    if (az.continuation_checkpoint() is not None
            or release.KEY in az.tags()):
        raise ReleaseError("bootstrap_continuation_state_already_exists")
    assert_tag_capacity(az.tags(), (CONTINUATION_KEY, release.KEY))

    failed_ids = tuple(f"{az.job}/executions/{name}" for name in FAILED_EXECUTIONS.values())
    additional_expected = (expected_inspect_execution,) if expected_inspect_execution else ()
    original_execution, history_cutoff = verify_original_preflight(
        az, original_run, old_document, additional_expected=(*failed_ids, *additional_expected))
    verified_ids = verify_failed_recovery_executions(
        az, original_execution, history_cutoff, old_document, failed_plan,
        additional_expected=additional_expected)
    check_original_apps_except_api(az, old_document)
    for name in (*OLD_APPS, "keepalive"):
        if not az.stopped_legacy(name):
            raise ReleaseError("bootstrap_application_not_stopped")
    backend = release.image_ref(az.registry_host, "api", old_document["digests"]["backend"])
    az.assert_shell(backend, require_secret=True, expected_run=ORIGINAL_RUN)
    client_id = az.keepalive_identity()
    api_image, api_revision = verify_failed_api_revision(az, old_document, client_id)
    old_context = release.archive_manifest(original_dir, ORIGINAL_SHA)
    candidate_context = release.archive_manifest(candidate_dir, selected.sha)
    context_digest = hashlib.sha256(json.dumps(
        old_context, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if (old_context != candidate_context or old_manifest["build_context"] != context_digest):
        raise ReleaseError("bootstrap_continuation_build_context_changed")
    if (selected.version <= old_selected.version or attempt != "1"
            or run != run_identity()[0] or selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
            or plan.notes_hash != os.environ["APPROVAL_NOTES_HASH"]):
        raise ReleaseError("bootstrap_continuation_candidate_mismatch")
    return {
        "original": original,
        "original_run": original_run,
        "original_document": old_document,
        "old_selected": old_selected,
        "old_release": old_release,
        "failed_run": failed_run,
        "failed_plan": failed_plan,
        "recovery_artifact": artifact_listing[0],
        "recovery_manifest": old_manifest,
        "original_execution": original_execution,
        "history_cutoff": history_cutoff,
        "failed_executions": verified_ids,
        "inspect_execution": expected_inspect_execution,
        "backend": backend,
        "api_image": api_image,
        "api_revision": api_revision,
        "client_id": client_id,
        "build_context": context_digest,
    }


def continuation_manifest(az, selected, plan, run, attempt, evidence, inspect_execution):
    recovery = az.recovery_checkpoint()
    if recovery is None:
        raise ReleaseError("bootstrap_continuation_recovery_checkpoint_mismatch")
    return {
        "protocol": 1,
        "candidate": asdict(selected),
        "run": run,
        "attempt": attempt,
        "notes": plan.notes_hash,
        "target": target_fingerprint(az.target, az.identity),
        "original": {
            "checkpoint_digest": hashlib.sha256(recovery.encode().encode()).hexdigest(),
            "candidate": asdict(evidence["old_selected"]),
            "run": FAILED_RUN,
            "attempt": FAILED_ATTEMPT,
            "trusted_sha": FAILED_TRUSTED_SHA,
            "artifact_id": FAILED_ARTIFACT_ID,
            "artifact_digest": FAILED_ARTIFACT_DIGEST,
            "executions": FAILED_EXECUTIONS,
            "api_revision": evidence["api_revision"],
            "inspect_execution": inspect_execution,
            "inspect_correlation": f"{FAILED_RUN}-{FAILED_ATTEMPT}-inspect",
        },
        "digests": evidence["original_document"]["digests"],
        "base": evidence["original_document"]["base"],
        "fingerprints": evidence["original_document"]["fingerprints"],
        "build_context": evidence["build_context"],
    }


def read_continuation_manifest(az, original, selected, *, run, attempt, notes_hash,
                               expected_id, expected_digest, evidence):
    document = release.download_document(
        run, f"aca-bootstrap-continuation-{attempt}", CONTINUATION_MANIFEST,
        expected_digest=expected_digest, expected_id=expected_id)
    expected_fields = {"protocol", "candidate", "run", "attempt", "notes", "target", "original",
                       "digests", "base", "fingerprints", "build_context"}
    original_fields = {"checkpoint_digest", "candidate", "run", "attempt", "trusted_sha",
                       "artifact_id", "artifact_digest", "executions", "api_revision",
                       "inspect_execution", "inspect_correlation"}
    expected_original = {
        "checkpoint_digest": hashlib.sha256(az.recovery_checkpoint().encode().encode()).hexdigest(),
        "candidate": asdict(evidence["old_selected"]),
        "run": FAILED_RUN,
        "attempt": FAILED_ATTEMPT,
        "trusted_sha": FAILED_TRUSTED_SHA,
        "artifact_id": FAILED_ARTIFACT_ID,
        "artifact_digest": FAILED_ARTIFACT_DIGEST,
        "executions": FAILED_EXECUTIONS,
        "api_revision": evidence["api_revision"],
        "inspect_correlation": f"{FAILED_RUN}-{FAILED_ATTEMPT}-inspect",
    }
    inspect_execution = (document.get("original", {}).get("inspect_execution")
                         if isinstance(document.get("original"), dict) else None)
    if (not isinstance(inspect_execution, str)
            or not re.fullmatch(r"[a-z0-9-]{1,95}", inspect_execution.rsplit("/", 1)[-1])
            or inspect_execution.lower()
            != f"{az.job}/executions/{inspect_execution.rsplit('/', 1)[-1]}".lower()):
        raise ReleaseError("bootstrap_continuation_manifest_mismatch")
    if inspect_execution != evidence.get("inspect_execution"):
        raise ReleaseError("bootstrap_continuation_manifest_mismatch")
    expected_original["inspect_execution"] = inspect_execution
    if (set(document) != expected_fields or document.get("protocol") != 1
            or document.get("candidate") != asdict(selected) or document.get("run") != run
            or document.get("attempt") != attempt or document.get("notes") != notes_hash
            or document.get("target") != target_fingerprint(az.target, az.identity)
            or not isinstance(document.get("original"), dict)
            or set(document["original"]) != original_fields
            or any(document["original"].get(key) != value for key, value in expected_original.items())
            or document["original"].get("inspect_execution") != evidence.get("inspect_execution")
            or document.get("digests") != evidence["original_document"]["digests"]
            or document.get("base") != evidence["original_document"]["base"]
            or document.get("fingerprints") != evidence["original_document"]["fingerprints"]
            or document.get("build_context") != evidence["build_context"]):
        raise ReleaseError("bootstrap_continuation_manifest_mismatch")
    return document


def verify_continuation_inspect(az, document, evidence):
    execution_id = document["original"]["inspect_execution"]
    expected_id = f"{az.job}/executions/{CONTINUATION_INSPECT_EXECUTION}"
    if not isinstance(execution_id, str) or execution_id.lower() != expected_id.lower():
        raise ReleaseError("bootstrap_continuation_inspect_identity_mismatch")
    az.assert_execution_history(
        (evidence["original_execution"], *evidence["failed_executions"], execution_id),
        allow_terminal_before=evidence["history_cutoff"])
    response = az.arm(execution_id)
    if response.get("id", "").lower() != execution_id.lower():
        raise ReleaseError("bootstrap_continuation_inspect_identity_mismatch")
    props = response["properties"]
    container = release.single(props["template"])
    correlation = f"{FAILED_RUN}-{FAILED_ATTEMPT}-inspect"
    if (props.get("status") != "Succeeded" or container.get("name") != "migration"
            or container.get("image") != evidence["backend"]
            or container.get("command") != ["python", "-m", "backend.cloud_release"]
            or container.get("args") != ["inspect", correlation, FAILED_CANDIDATE_SHA]
            or container.get("env") != [
                {"name": "DATABASE_URL", "secretRef": release.MIGRATION_SECRET},
                {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
                {"name": "MYSQL_HOST", "value": az.target["mysql_host"]},
            ] or execution_resources(container.get("resources")) != az.job_template().get("resources")):
        raise ReleaseError("bootstrap_continuation_inspect_mismatch")
    interval = _job_interval(props.get("startTime"), props.get("endTime"))
    receipt = az.job_result(execution_id.rsplit("/", 1)[-1], correlation, "inspect", interval=interval)
    expected = {"action": "inspect", "correlation": correlation,
                "source": TARGET, "target": TARGET, "result": "schema_current", "gate": "fenced"}
    if receipt != expected:
        raise ReleaseError("bootstrap_continuation_inspect_not_safe")


def continuation_prepare(az, selected, plan, run, attempt, candidate_dir, original_dir):
    plan.check_window(CONTINUATION_PREPARE_BUDGET_SECONDS)
    inspect_execution = f"{az.job}/executions/{CONTINUATION_INSPECT_EXECUTION}"
    evidence = continuation_source_evidence(
        az, selected, plan, run, attempt, candidate_dir, original_dir,
        expected_inspect_execution=inspect_execution)
    original = evidence["original"]
    recovery = az.recovery_checkpoint()
    check_recovery_authorization(selected, plan, CONTINUATION_COMPLETE_BUDGET_SECONDS)
    if (az.bootstrap_checkpoint() != original or az.recovery_checkpoint() != recovery
            or az.continuation_checkpoint() is not None or release.KEY in az.tags()):
        raise ReleaseError("bootstrap_continuation_checkpoint_changed")
    assert_continuation_history(
        az, (evidence["original_execution"], *evidence["failed_executions"], inspect_execution),
        evidence["history_cutoff"], inspect_execution=inspect_execution)
    evidence["inspect_execution"] = inspect_execution
    document = continuation_manifest(az, selected, plan, run, attempt, evidence, inspect_execution)
    verify_continuation_inspect(az, document, evidence)
    Path(CONTINUATION_MANIFEST).write_text(
        json.dumps(document, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    output("GITHUB_OUTPUT", f"inspect_execution={inspect_execution}\n")
    summary("- Reused the previously completed, verified read-only inspect for the fixed v0.1.7 owner. "
            "No migration, Job start, or application write was started.")


def continuation_complete(az, selected, plan, run, attempt, candidate_dir, original_dir):
    plan.check_window(CONTINUATION_COMPLETE_BUDGET_SECONDS)
    original = az.bootstrap_checkpoint()
    recovery = az.recovery_checkpoint()
    if original is None or recovery is None or az.continuation_checkpoint() is not None:
        raise ReleaseError("bootstrap_continuation_state_already_exists")
    if release.KEY in az.tags():
        raise ReleaseError("bootstrap_continuation_state_already_exists")
    artifact_id = os.environ["TRUSTED_ARTIFACT_ID"]
    artifact_digest = "sha256:" + os.environ["TRUSTED_ARTIFACT_DIGEST"].removeprefix("sha256:")
    if (not NUMBER.fullmatch(artifact_id) or not release.DIGEST.fullmatch(artifact_digest)
            or attempt != "1"):
        raise ReleaseError("bootstrap_continuation_artifact_identity_missing")
    expected_inspect_execution = os.environ.get("TRUSTED_INSPECT_EXECUTION")
    if (not isinstance(expected_inspect_execution, str)
            or not re.fullmatch(r"[a-z0-9-]{1,95}", expected_inspect_execution.rsplit("/", 1)[-1])
            or expected_inspect_execution.lower()
            != f"{az.job}/executions/{expected_inspect_execution.rsplit('/', 1)[-1]}".lower()):
        raise ReleaseError("bootstrap_continuation_inspect_identity_mismatch")
    evidence = continuation_source_evidence(
        az, selected, plan, run, attempt, candidate_dir, original_dir,
        expected_inspect_execution=expected_inspect_execution)
    document = read_continuation_manifest(
        az, original, selected, run=run, attempt=attempt, notes_hash=plan.notes_hash,
        expected_id=artifact_id, expected_digest=artifact_digest, evidence=evidence)
    verify_continuation_inspect(az, document, evidence)
    if not all(az.stopped_legacy(name) for name in (*OLD_APPS, "keepalive")):
        raise ReleaseError("legacy_processes_restarted")
    api_image = evidence["api_image"]
    desired = {name: release.image_ref(
        az.registry_host, name, document["digests"]["web" if name == "web" else "backend"])
        for name in release.APPS}
    if verify_failed_api_revision(az, document, evidence["client_id"]) != (
            api_image, evidence["api_revision"]):
        raise ReleaseError("bootstrap_continuation_api_revision_changed")
    check_recovery_authorization(selected, plan, CONTINUATION_COMPLETE_BUDGET_SECONDS)
    assert_continuation_history(
        az, (evidence["original_execution"], *evidence["failed_executions"], expected_inspect_execution),
        evidence["history_cutoff"], inspect_execution=expected_inspect_execution)
    checkpoint = ContinuationCheckpoint(
        "start-api", selected, run, attempt, artifact_digest.removeprefix("sha256:"),
        hashlib.sha256(recovery.encode().encode()).hexdigest())
    az.record_continuation(original, recovery, None, checkpoint)
    execution_ids = (evidence["original_execution"], *evidence["failed_executions"],
                     expected_inspect_execution)
    reopen_execution = None

    def boundary(minimum_seconds=720):
        check_recovery_authorization(selected, plan, minimum_seconds)
        if (az.bootstrap_checkpoint() != original or az.recovery_checkpoint() != recovery
                or az.continuation_checkpoint() != checkpoint or release.KEY in az.tags()):
            raise ReleaseError("bootstrap_continuation_checkpoint_changed")
        assert_continuation_history(
            az, execution_ids, evidence["history_cutoff"],
            inspect_execution=expected_inspect_execution, reopen_execution=reopen_execution)

    def record(stage, budget=720):
        nonlocal checkpoint
        boundary(budget)
        checkpoint = az.record_continuation(
            original, recovery, checkpoint, replace(checkpoint, stage=stage))

    boundary()
    if verify_failed_api_revision(az, document, evidence["client_id"]) != (
            api_image, evidence["api_revision"]):
        raise ReleaseError("bootstrap_continuation_api_revision_changed")
    if az.app_state("api") != "Stopped":
        raise ReleaseError("bootstrap_continuation_api_not_stopped")
    check_recovery_authorization(selected, plan, 720)
    az.lifecycle("api", "start")
    release.poll(lambda: az.ready("api", api_image, revision_name=evidence["api_revision"]),
                 480, "api_continuation_not_ready")

    for name in ("worker", "keepalive", "web"):
        if name in {"worker", "web"}:
            check_original_app(az, document, name)
        else:
            az.assert_shell(evidence["backend"], require_secret=True, expected_run=ORIGINAL_RUN)
        if not az.stopped_legacy(name):
            raise ReleaseError(f"{name}_continuation_not_stopped")
        record(f"update-{name}")
        boundary()
        az.configure(name, desired[name], f"r{run}-a{attempt}", evidence["client_id"])
        if az.app_state(name) == "Stopped":
            record(f"start-{name}")
            boundary()
            az.lifecycle(name, "start")
        release.poll(lambda name=name: az.ready(name, desired[name], run=run),
                     480, f"{name}_continuation_not_ready")

    az.assert_keepalive_config()
    az.probes()
    record("reopen")
    boundary()
    reopen_execution, receipt = az.migration_execution(
        evidence["backend"], "reopen", f"{FAILED_RUN}-{FAILED_ATTEMPT}-reopen",
        FAILED_CANDIDATE_SHA, TARGET, expected_executions=execution_ids,
        allow_terminal_before=evidence["history_cutoff"])
    expected = {"action": "reopen", "correlation": f"{FAILED_RUN}-{FAILED_ATTEMPT}-reopen",
                "source": TARGET, "target": TARGET, "result": "opened", "gate": "open"}
    if receipt != expected:
        raise ReleaseError("bootstrap_continuation_reopen_not_confirmed")
    execution_ids = (*execution_ids, reopen_execution)
    record("verify")
    boundary()
    verify_continuation_apps(az, desired, run, api_image, evidence["api_revision"])
    az.assert_keepalive_config()
    az.probes()
    boundary(0)
    daily = release.Checkpoint("closed", selected, run, attempt, attempt)
    az.finish_continuation(original, recovery, checkpoint, replace(checkpoint, stage="verified"), daily)
    summary("- One-time continuation verified. The original bootstrap and v0.1.7 recovery checkpoints remain unchanged; "
            "the new release watermark was written only after gate reopen and application verification.")


def verify_continuation_apps(az, desired, run, api_image, api_revision):
    # Web scales to zero; ready() probes /healthz to wake it, so poll instead of a single check.
    for name in ("worker", "keepalive", "web"):
        release.poll(lambda name=name: az.ready(name, desired[name], run=run),
                     APP_READY_SECONDS, "bootstrap_continuation_application_verification_failed")
    release.poll(lambda: az.ready("api", api_image, revision_name=api_revision),
                 APP_READY_SECONDS, "bootstrap_continuation_api_verification_failed")


def closeout_candidate():
    return release.Candidate(CLOSEOUT_TAG, CLOSEOUT_SHA, CLOSEOUT_RELEASE_ID)


def closeout_release_evidence():
    run_path = f"/actions/runs/{CLOSEOUT_RUN}"
    current_run = release.github(run_path)
    if str(current_run.get("run_attempt")) != CLOSEOUT_ATTEMPT:
        raise ReleaseError("bootstrap_closeout_attempt_history_changed")
    for record in (release.github(f"{run_path}/attempts/{CLOSEOUT_ATTEMPT}"), current_run):
        workflows = record.get("referenced_workflows", [])
        if (str(record.get("id")) != CLOSEOUT_RUN or str(record.get("run_attempt")) != CLOSEOUT_ATTEMPT
                or record.get("event") != "release" or record.get("status") != "completed"
                or record.get("conclusion") != "failure" or record.get("head_sha") != CLOSEOUT_SHA
                or len(workflows) != 1):
            raise ReleaseError("bootstrap_closeout_run_mismatch")
        path, _, ref = workflows[0].get("path", "").partition("@")
        if (path.casefold() != WORKFLOW.casefold() or workflows[0].get("sha") != CLOSEOUT_TRUSTED_SHA
                or (ref or workflows[0].get("ref")) != CLOSEOUT_TRUSTED_SHA):
            raise ReleaseError("bootstrap_closeout_workflow_mismatch")
    jobs_response = release.github(f"{run_path}/attempts/{CLOSEOUT_ATTEMPT}/jobs?per_page=100")
    jobs = jobs_response.get("jobs")
    if (jobs_response.get("total_count") != len(CLOSEOUT_JOBS) or not isinstance(jobs, list)
            or {item.get("name"): item.get("conclusion") for item in jobs if isinstance(item, dict)}
            != CLOSEOUT_JOBS
            or any(item.get("status") != "completed" or str(item.get("run_attempt")) != CLOSEOUT_ATTEMPT
                   for item in jobs)):
        raise ReleaseError("bootstrap_closeout_jobs_mismatch")
    failed_job = next(item for item in jobs if item.get("conclusion") == "failure")
    steps = failed_job.get("steps")
    results = {item.get("name"): item.get("conclusion") for item in steps if isinstance(item, dict)} \
        if isinstance(steps, list) else {}
    if any(results.get(name) != value for name, value in CLOSEOUT_STEPS.items()):
        raise ReleaseError("bootstrap_closeout_steps_mismatch")

    record = release.github(f"/releases/tags/{quote(CLOSEOUT_TAG, safe='')}")
    if (str(record.get("id")) != CLOSEOUT_RELEASE_ID or record.get("tag_name") != CLOSEOUT_TAG
            or record.get("draft") is not False or record.get("prerelease") is not False
            or record.get("immutable") is not True or not record.get("published_at")):
        raise ReleaseError("bootstrap_closeout_release_mismatch")
    ref = release.github(f"/git/ref/tags/{quote(CLOSEOUT_TAG, safe='')}")["object"]
    for _ in range(8):
        if ref["type"] != "tag":
            break
        if not release.SHA.fullmatch(ref["sha"]):
            raise ReleaseError("bootstrap_closeout_tag_invalid")
        ref = release.github(f"/git/tags/{ref['sha']}")["object"]
    if ref.get("type") != "commit" or ref.get("sha") != CLOSEOUT_SHA:
        raise ReleaseError("bootstrap_closeout_tag_mismatch")
    body = record.get("body") or ""
    plan = cutover(body)
    section = re.search(r"^## Migration and downtime[ \t]*\r?$\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    if (section is None or (plan.mode, plan.source, plan.target) != ("maintenance", SOURCE, TARGET)
            or re.findall(r"^Continuation: ([^\r\n]*)\r?$", body, re.M)
            != [f"v0.1.7/{FAILED_RUN}/{FAILED_ATTEMPT}"]):
        raise ReleaseError("bootstrap_closeout_release_notes_mismatch")
    return plan


def closeout_manifest(az, deployed_plan, old_document):
    listing = release.github(
        f"/actions/runs/{CLOSEOUT_RUN}/artifacts?name=aca-bootstrap-continuation-{CLOSEOUT_ATTEMPT}")["artifacts"]
    if (len(listing) != 1 or str(listing[0].get("id")) != CLOSEOUT_ARTIFACT_ID
            or listing[0].get("expired") is not False or listing[0].get("digest") != CLOSEOUT_ARTIFACT_DIGEST):
        raise ReleaseError("bootstrap_closeout_artifact_mismatch")
    document = release.download_document(
        CLOSEOUT_RUN, f"aca-bootstrap-continuation-{CLOSEOUT_ATTEMPT}", CONTINUATION_MANIFEST,
        expected_digest=CLOSEOUT_ARTIFACT_DIGEST, expected_id=CLOSEOUT_ARTIFACT_ID)
    original = document.get("original") if isinstance(document, dict) else None
    if (not isinstance(original, dict) or document.get("protocol") != 1
            or document.get("candidate") != asdict(closeout_candidate())
            or document.get("run") != CLOSEOUT_RUN or document.get("attempt") != CLOSEOUT_ATTEMPT
            or document.get("notes") != deployed_plan.notes_hash
            or document.get("target") != target_fingerprint(az.target, az.identity)
            or document.get("digests") != old_document["digests"]
            or original.get("run") != FAILED_RUN or original.get("attempt") != FAILED_ATTEMPT
            or original.get("api_revision") != FAILED_API_REVISION
            or original.get("inspect_execution", "").lower()
            != f"{az.job}/executions/{CONTINUATION_INSPECT_EXECUTION}".lower()):
        raise ReleaseError("bootstrap_closeout_manifest_mismatch")
    return document


def verify_closeout_reopen(az, backend):
    execution_id = f"{az.job}/executions/{CLOSEOUT_REOPEN_EXECUTION}"
    response = az.arm(execution_id)
    if response.get("id", "").lower() != execution_id.lower():
        raise ReleaseError("bootstrap_closeout_reopen_identity_mismatch")
    props = response["properties"]
    container = release.single(props["template"])
    correlation = f"{FAILED_RUN}-{FAILED_ATTEMPT}-reopen"
    if (props.get("status") != "Succeeded" or container.get("name") != "migration"
            or container.get("image") != backend
            or container.get("command") != ["python", "-m", "backend.cloud_release"]
            or container.get("args") != ["reopen", correlation, FAILED_CANDIDATE_SHA, TARGET]
            or container.get("env") != [
                {"name": "DATABASE_URL", "secretRef": release.MIGRATION_SECRET},
                {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
                {"name": "MYSQL_HOST", "value": az.target["mysql_host"]},
            ] or execution_resources(container.get("resources")) != az.job_template().get("resources")):
        raise ReleaseError("bootstrap_closeout_reopen_mismatch")
    interval = _job_interval(props.get("startTime"), props.get("endTime"))
    receipt = az.job_result(CLOSEOUT_REOPEN_EXECUTION, correlation, "reopen", interval=interval)
    if receipt != {"action": "reopen", "correlation": correlation, "source": TARGET,
                   "target": TARGET, "result": "opened", "gate": "open"}:
        raise ReleaseError("bootstrap_closeout_reopen_not_confirmed")
    return execution_id


def closeout(az, selected, plan, run, attempt):
    """Finish v0.1.10 without replaying writes: verify the exact failed state, then record success once."""
    plan.check_window(CLOSEOUT_BUDGET_SECONDS)
    if selected.version <= closeout_candidate().version or attempt != "1":
        raise ReleaseError("bootstrap_closeout_candidate_mismatch")
    original = az.bootstrap_checkpoint()
    if original is None:
        raise ReleaseError("bootstrap_original_checkpoint_missing")
    original_run, original_plan = original_release_evidence(az, original)
    _, old_document = original_artifact(az, original, original_plan)
    old_selected, _, _, _ = failed_recovery_release()
    recovery = az.recovery_checkpoint()
    if recovery != release.Checkpoint("update-api", old_selected, FAILED_RUN, FAILED_ATTEMPT, FAILED_ATTEMPT,
                                      manifest_digest=FAILED_ARTIFACT_DIGEST):
        raise ReleaseError("bootstrap_closeout_recovery_checkpoint_mismatch")
    deployed_plan = closeout_release_evidence()
    closeout_manifest(az, deployed_plan, old_document)
    expected = ContinuationCheckpoint(
        "verify", closeout_candidate(), CLOSEOUT_RUN, CLOSEOUT_ATTEMPT,
        CLOSEOUT_ARTIFACT_DIGEST.removeprefix("sha256:"),
        hashlib.sha256(recovery.encode().encode()).hexdigest())
    if az.continuation_checkpoint() != expected or release.KEY in az.tags():
        raise ReleaseError("bootstrap_closeout_state_mismatch")

    backend = release.image_ref(az.registry_host, "api", old_document["digests"]["backend"])
    failed_ids = tuple(f"{az.job}/executions/{name}" for name in FAILED_EXECUTIONS.values())
    inspect_id = f"{az.job}/executions/{CONTINUATION_INSPECT_EXECUTION}"
    reopen_id = f"{az.job}/executions/{CLOSEOUT_REOPEN_EXECUTION}"
    original_execution, cutoff = verify_original_preflight(
        az, original_run, old_document, additional_expected=(*failed_ids, inspect_id, reopen_id))
    execution_ids = (original_execution, *failed_ids, inspect_id, reopen_id)

    def history():
        assert_continuation_history(az, execution_ids, cutoff,
                                    inspect_execution=inspect_id, reopen_execution=reopen_id)

    history()
    verify_closeout_reopen(az, backend)
    desired = {name: release.image_ref(az.registry_host, name, old_document["digests"][
        "web" if name == "web" else "backend"]) for name in release.APPS}
    verify_continuation_apps(az, desired, CLOSEOUT_RUN, backend, FAILED_API_REVISION)
    az.assert_keepalive_config()
    az.probes()

    check_recovery_authorization(selected, plan, 0)
    if (az.bootstrap_checkpoint() != original or az.recovery_checkpoint() != recovery
            or az.continuation_checkpoint() != expected or release.KEY in az.tags()):
        raise ReleaseError("bootstrap_closeout_state_changed")
    history()
    daily = release.Checkpoint("closed", closeout_candidate(), CLOSEOUT_RUN, CLOSEOUT_ATTEMPT, CLOSEOUT_ATTEMPT)
    az.finish_continuation(original, recovery, expected, replace(expected, stage="verified"), daily)
    summary(f"- v0.1.10 closeout verified by run `{run}`. No Job, App or schema write was made; only the "
            "continuation checkpoint and release watermark that run 51009766448 would have written were recorded.")


def recovery_complete(az, selected, plan, run, attempt, candidate_dir, original_dir):
    plan.check_window(COMPLETE_BUDGET_SECONDS)
    original = az.bootstrap_checkpoint()
    if original is None:
        raise ReleaseError("bootstrap_original_checkpoint_missing")
    original_run, old_plan = original_release_evidence(az, original)
    old_artifact, old_document = original_artifact(az, original, old_plan)

    artifact_id = os.environ["TRUSTED_ARTIFACT_ID"]
    artifact_digest = "sha256:" + os.environ["TRUSTED_ARTIFACT_DIGEST"].removeprefix("sha256:")
    if not NUMBER.fullmatch(artifact_id) or not release.DIGEST.fullmatch(artifact_digest):
        raise ReleaseError("bootstrap_recovery_artifact_identity_missing")
    recovery_document = read_recovery_manifest(
        az, original, selected, run=run, attempt=attempt, notes_hash=plan.notes_hash,
        expected_id=artifact_id, expected_digest=artifact_digest)
    original_summary = recovery_document["original"]
    if (original_summary["release_id"] != original.selected.release_id
            or original_summary["artifact_id"] != str(old_artifact["id"])
            or original_summary["artifact_digest"] != original.manifest_digest
            or original_summary["notes"] != old_document["notes"]
            or recovery_document["digests"] != old_document["digests"]
            or recovery_document["base"] != old_document["base"]
            or recovery_document["fingerprints"] != old_document["fingerprints"]):
        raise ReleaseError("bootstrap_recovery_original_binding_mismatch")

    tags = az.tags()
    if (az.recovery_checkpoint() is not None or release.KEY in {key.casefold() for key in tags}):
        raise ReleaseError("bootstrap_recovery_state_already_exists")
    assert_tag_capacity(tags, (RECOVERY_KEY, release.KEY))
    check_original_apps(az, old_document)
    for name in (*OLD_APPS, "keepalive"):
        if not az.stopped_legacy(name):
            raise ReleaseError("bootstrap_application_not_stopped")
    backend = release.image_ref(az.registry_host, "api", old_document["digests"]["backend"])
    az.assert_shell(backend, require_secret=True, expected_run=ORIGINAL_RUN)
    original_execution, history_cutoff = verify_original_preflight(az, original_run, old_document)

    original_context = release.archive_manifest(original_dir, ORIGINAL_SHA)
    candidate_context = release.archive_manifest(candidate_dir, selected.sha)
    context_digest = hashlib.sha256(json.dumps(
        original_context, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if candidate_context != original_context or recovery_document["build_context"] != context_digest:
        raise ReleaseError("bootstrap_recovery_build_context_changed")
    _, host = release.registry(az)
    digests = release.images(az, host, selected, run, attempt, candidate_dir, prior=old_document["digests"])
    if digests != old_document["digests"]:
        raise ReleaseError("bootstrap_recovery_image_digest_mismatch")

    if not all(az.stopped_legacy(name) for name in (*OLD_APPS, "keepalive")):
        raise ReleaseError("legacy_processes_restarted")
    az.assert_execution_history(
        (original_execution,), allow_terminal_before=history_cutoff)
    check_recovery_authorization(selected, plan, COMPLETE_BUDGET_SECONDS)
    checkpoint = release.Checkpoint(
        "inspect", selected, run, attempt, attempt, manifest_digest=artifact_digest)
    az.record_recovery(original, None, checkpoint)

    def record(stage, budget=720):
        nonlocal checkpoint
        check_recovery_authorization(selected, plan, budget)
        checkpoint = az.record_recovery(
            original, checkpoint, replace(checkpoint, stage=stage, attempt=attempt))

    def job(stage, action, expected_result, source="", *, expected_executions=None):
        record(stage)
        check_recovery_authorization(selected, plan, 720)
        correlation = f"{run}-{attempt}-{action}"
        execution_id, result = az.migration_execution(
            backend, action, correlation, selected.sha, source, expected_executions=expected_executions,
            allow_terminal_before=history_cutoff if expected_executions is not None else None)
        expected = {"action": action, "correlation": correlation, "source": SOURCE,
                    "target": TARGET, "result": expected_result}
        if action != "preflight":
            expected["gate"] = "fenced"
        if result != expected:
            raise ReleaseError(f"bootstrap_{action}_result_mismatch")
        return execution_id

    new_execution = job("preflight", "preflight", "legacy_snapshot_unfenced",
                        expected_executions=(original_execution,))
    if not all(az.stopped_legacy(name) for name in (*OLD_APPS, "keepalive")):
        raise ReleaseError("legacy_processes_restarted")
    preflights = (original_execution, new_execution)
    az.assert_execution_history(preflights, allow_terminal_before=history_cutoff)
    job("fence", "bootstrap", "bootstrap_fenced", expected_executions=preflights)
    job("upgrade", "upgrade", "migrated", SOURCE)

    client_id = az.keepalive_identity()
    desired = {name: release.image_ref(az.registry_host, name, old_document["digests"][
        "web" if name == "web" else "backend"]) for name in release.APPS}
    for name in release.APPS:
        record(f"update-{name}")
        check_recovery_authorization(selected, plan, 720)
        az.configure(name, desired[name], f"r{run}-a{attempt}", client_id)
        if az.app_state(name) == "Stopped":
            record(f"start-{name}")
            check_recovery_authorization(selected, plan, 720)
            az.lifecycle(name, "start")
        release.poll(lambda: az.ready(name, desired[name], run=run), 480, f"{name}_bootstrap_not_ready")

    az.assert_keepalive_config()
    az.probes()
    record("reopen")
    check_recovery_authorization(selected, plan, 720)
    result = az.migration(backend, "reopen", f"{run}-{attempt}-reopen", selected.sha, TARGET)
    if (result["result"], result["source"], result["target"], result["gate"]) != (
            "opened", TARGET, TARGET, "open"):
        raise ReleaseError("bootstrap_reopen_not_confirmed")
    record("verify")
    verify(az, checkpoint, desired, plan, attempt, inspect_schema=False)

    recovered = replace(checkpoint, stage="verified", manifest_digest=None,
                        digests=(old_document["digests"]["backend"], old_document["digests"]["web"]))
    daily = release.Checkpoint("closed", selected, run, attempt, attempt)
    check_recovery_authorization(selected, plan)
    az.finish_recovery(original, checkpoint, recovered, daily)
    summary("- One-time inspect recovery **verified**. Original v0.1.3 Release, run, manifest and checkpoint "
            "remain unchanged; the new daily watermark reflects this recovery Release.")


def check_candidate():
    selected, plan = candidate()
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    notes = event["release"]["body"]
    if not isinstance(notes, str) or hashlib.sha256(notes.encode()).hexdigest() != plan.notes_hash:
        raise ReleaseError("bootstrap_release_notes_changed")
    section = re.search(r"^## Migration and downtime[ \t]*\r?$\n(.*?)(?=^## |\Z)", notes, re.M | re.S)
    recovery_markers = re.findall(r"^Recovery: ([^\r\n]*)\r?$", notes, re.M)
    continuation_markers = re.findall(r"^Continuation: ([^\r\n]*)\r?$", notes, re.M)
    closeout_markers = re.findall(r"^Closeout: ([^\r\n]*)\r?$", notes, re.M)
    if (section is None or (plan.mode, plan.source, plan.target) != ("maintenance", SOURCE, TARGET)
            or plan.window is None):
        raise ReleaseError("not_the_approved_bootstrap_release")
    body = section[1]
    recovery_section = re.findall(r"^Recovery: ([^\r\n]*)\r?$", body, re.M)
    continuation_section = re.findall(r"^Continuation: ([^\r\n]*)\r?$", body, re.M)
    closeout_section = re.findall(r"^Closeout: ([^\r\n]*)\r?$", body, re.M)
    expected_closeout = f"{CLOSEOUT_TAG}/{CLOSEOUT_RUN}/{CLOSEOUT_ATTEMPT}"
    if (closeout_markers == [expected_closeout] and closeout_section == [expected_closeout]
            and not recovery_markers and not continuation_markers
            and selected.version > closeout_candidate().version):
        return selected, plan, "closeout"
    if closeout_markers:
        raise ReleaseError("not_the_approved_bootstrap_release")
    if (recovery_markers == [FIRST_TAG] and recovery_section == [FIRST_TAG]
            and not continuation_markers
            and selected.version > release.Candidate(FIRST_TAG, ORIGINAL_SHA, "1").version):
        return selected, plan, "recovery"
    expected_continuation = f"{'v0.1.7'}/{FAILED_RUN}/{FAILED_ATTEMPT}"
    if (continuation_markers == [expected_continuation] and continuation_section == [expected_continuation]
            and not recovery_markers
            and selected.version > release.Candidate("v0.1.7", FAILED_CANDIDATE_SHA, "1").version):
        required_attestations = (
            re.search(r"^DBA verification: (?!REQUIRED|TBD)[^\r\n]{1,200}$", body, re.M),
            re.search(r"^External writer isolation: (?!REQUIRED|TBD)[^\r\n]{1,200}$", body, re.M),
        )
        if not all(required_attestations):
            raise ReleaseError("bootstrap_continuation_attestation_missing")
        return selected, plan, "continuation"
    raise ReleaseError("not_the_approved_bootstrap_release")


def check_recovery_authorization(selected, plan, minimum_seconds=0):
    current, current_plan, mode = check_candidate()
    run, attempt = run_identity()
    if attempt != "1":
        raise ReleaseError("bootstrap_recovery_rerun_not_allowed")
    if (mode not in {"recovery", "continuation", "closeout"} or current != selected or current_plan != plan
            or selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
            or plan.notes_hash != os.environ["APPROVAL_NOTES_HASH"]):
        raise ReleaseError("approved_candidate_mismatch")
    approval(run, attempt, os.environ["ACA_RELEASE_GITHUB_ENVIRONMENT_ID"],
             maintenance=True, environment=COMPLETE_ENVIRONMENT)
    plan.check_window(minimum_seconds)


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
    parser.add_argument("command", choices=("candidate", "prepare", "seal", "complete",
                                            "recovery-prepare", "recovery-complete",
                                            "continuation-prepare", "continuation-complete", "closeout"))
    parser.add_argument("--candidate-dir", default="candidate")
    parser.add_argument("--original-dir", default="original-candidate")
    args = parser.parse_args()
    phase = "candidate"
    try:
        if args.command == "candidate":
            release.assert_no_caller_release_secrets(extra=("ACA_BOOTSTRAP_KEEPALIVE_IDENTITY_ID",))
        selected, plan, mode = check_candidate()
        run, attempt = run_identity()
        if args.command in {"candidate", "recovery-prepare", "recovery-complete",
                            "continuation-prepare", "continuation-complete", "closeout"} and attempt != "1":
            raise ReleaseError("bootstrap_recovery_rerun_not_allowed")
        if args.command == "candidate":
            start, end = plan.window
            summary(f"### One-time ACA recovery control ({mode})\n- Version `{selected.tag}`, commit `{selected.sha}`.\n"
                    f"- Release ID `{selected.release_id}`; trusted workflow `{os.environ['TRUSTED_WORKFLOW_SHA']}`.\n"
                    f"- Window `{start.isoformat()}` to `{end.isoformat()}`; schema `{SOURCE}` → `{TARGET}`.\n"
                    f"- Verify `approve {run}/{attempt}` in `aca-test-bootstrap` after reviewing the exact "
                    "incident evidence and environment attestations.")
            output("GITHUB_OUTPUT", f"sha={selected.sha}\nnotes={plan.notes_hash}\nmode={mode}\n")
            return
        if (selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
                or plan.notes_hash != os.environ["APPROVAL_NOTES_HASH"]):
            raise ReleaseError("approved_candidate_mismatch")
        if (args.command in {"recovery-prepare", "recovery-complete"} and mode != "recovery"
                or args.command in {"continuation-prepare", "continuation-complete"} and mode != "continuation"
                or (args.command == "closeout") != (mode == "closeout")):
            raise ReleaseError("bootstrap_recovery_mode_mismatch")
        environment = (COMPLETE_ENVIRONMENT if args.command in {
            "complete", "recovery-prepare", "recovery-complete", "continuation-prepare", "continuation-complete",
            "closeout"}
                       else release.ENVIRONMENT)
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
        if args.command == "recovery-prepare":
            phase = "recovery_prepare"
            recovery_prepare(az, selected, plan, run, attempt, args.candidate_dir, args.original_dir)
            return
        if args.command == "recovery-complete":
            phase = "recovery_complete"
            recovery_complete(az, selected, plan, run, attempt, args.candidate_dir, args.original_dir)
            return
        if args.command == "continuation-prepare":
            phase = "continuation_prepare"
            continuation_prepare(az, selected, plan, run, attempt, args.candidate_dir, args.original_dir)
            return
        if args.command == "continuation-complete":
            phase = "continuation_complete"
            continuation_complete(az, selected, plan, run, attempt, args.candidate_dir, args.original_dir)
            return
        if args.command == "closeout":
            phase = "closeout"
            closeout(az, selected, plan, run, attempt)
            return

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
        summary(f"- **Bootstrap deployment blocked or unconfirmed:** `{error}`. No automatic replay or rollback; "
                "reconcile the checkpoint, Job and schema before retrying.")
        raise SystemExit(f"Bootstrap deployment blocked: {error}") from None
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError) as error:
        diagnostic = f"{phase}/{type(error).__name__}"
        summary(f"- **Bootstrap deployment blocked or unconfirmed:** `{diagnostic}`. "
                "Reconcile the checkpoint, Job and schema before retrying.")
        raise SystemExit(f"Bootstrap deployment evidence is missing or malformed ({diagnostic}); "
                         "reconcile before retrying.") from None


if __name__ == "__main__":
    main()
