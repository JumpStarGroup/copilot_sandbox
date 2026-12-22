"""Publish an approved Release to the three existing ACA test applications."""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from release_gate import (
    API, ATTEMPT, ENVIRONMENT, HEAD, NUMBER, REPO, SHA, VERSION, WORKFLOW,
    Candidate, ReleaseError, ancestor, approval, candidate, exchange, github, run_identity, summary,
    main as verify_candidate,
)


ARM = "https://management.azure.com"
LOGS = "https://api.loganalytics.azure.com"
LOGS_AUDIENCE = "https://api.loganalytics.io"
APP_API = "2025-01-01"
APPS = ("api", "worker", "keepalive", "web")
BACKGROUND = {"worker", "keepalive"}
KEY = "release-checkpoint"
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
TARGET_FIELDS = {"github_environment_id", "client", "tenant", "oidc_subject", "environment",
                 "registry", "job", "log_workspace", "apps", "mysql_host"}
RELEASE_CONFIG_KEYS = {
    "github_environment_id": "ACA_RELEASE_GITHUB_ENVIRONMENT_ID",
    "client": "ACA_RELEASE_AZURE_CLIENT_ID",
    "tenant": "ACA_RELEASE_AZURE_TENANT_ID",
    "oidc_subject": "ACA_RELEASE_OIDC_SUBJECT",
    "environment": "ACA_RELEASE_ACA_ENVIRONMENT_ID",
    "registry": "ACA_RELEASE_REGISTRY_ID",
    "job": "ACA_RELEASE_MIGRATION_JOB_ID",
    "log_workspace": "ACA_RELEASE_LOG_WORKSPACE_ID",
    "api": "ACA_RELEASE_API_ID",
    "worker": "ACA_RELEASE_WORKER_ID",
    "keepalive": "ACA_RELEASE_KEEPALIVE_ID",
    "web": "ACA_RELEASE_WEB_ID",
    "mysql_host": "ACA_RELEASE_MYSQL_HOST",
}
MIGRATION_SECRET = "migration-database-url"
GUID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
RESOURCE = re.compile(
    rf"/subscriptions/({GUID})/resourceGroups/[a-zA-Z0-9_.()-]{{1,90}}"
    r"/providers/([a-zA-Z.]+)/([a-zA-Z]+)/([a-z0-9-]{2,63})", re.I,
)
PHASES = {"closed", "verified", "retryable", "reserved", "images", "inspect", "preflight", "upgrade", "drain", "fence",
          "reopen", "verify"} | {
    f"{op}-{app}" for op in ("stop", "update", "start") for app in APPS
}


@dataclass(frozen=True)
class Checkpoint:
    stage: str
    selected: Candidate
    run: str
    manifest_attempt: str
    attempt: str
    digests: tuple[str, str] | None = None
    manifest_digest: str | None = None

    @classmethod
    def parse(cls, value):
        if not isinstance(value, str) or len(value) > 256 or len(value.split("|")) not in (8, 9, 10):
            raise ReleaseError("checkpoint_missing_or_invalid")
        protocol, stage, tag, release, sha, run, manifest_attempt, attempt, *encoded = value.split("|")
        initial = stage == "closed" and (tag, release, run, manifest_attempt, attempt) == ("-", "0", "0", "0", "0")
        slots = 2 if stage == "verified" else 0 if stage in {"closed", "reserved"} else 1
        if (protocol != "2" or stage not in PHASES or not SHA.fullmatch(sha) or len(encoded) != slots
                or not initial and not (VERSION.fullmatch(tag) and NUMBER.fullmatch(release) and NUMBER.fullmatch(run)
                                        and ATTEMPT.fullmatch(manifest_attempt) and ATTEMPT.fullmatch(attempt)
                                        and int(manifest_attempt) <= int(attempt))):
            raise ReleaseError("checkpoint_missing_or_invalid")
        decoded = []
        for digest in encoded:
            if not re.fullmatch(r"[A-Za-z0-9_-]{43}", digest):
                raise ReleaseError("checkpoint_digest_invalid")
            decoded.append("sha256:" + base64.urlsafe_b64decode(digest + "=").hex())
        checkpoint = cls(stage, Candidate(tag, sha, release), run, manifest_attempt, attempt,
                         (decoded[0], decoded[1]) if slots == 2 else None, decoded[0] if slots == 1 else None)
        if checkpoint.encode() != value:
            raise ReleaseError("checkpoint_missing_or_invalid")
        return checkpoint

    def encode(self):
        digests = (base64.urlsafe_b64encode(bytes.fromhex(digest[7:])).decode().rstrip("=")
                   for digest in self.digests or ((self.manifest_digest,) if self.manifest_digest else ()))
        return "|".join(("2", self.stage, self.selected.tag, self.selected.release_id, self.selected.sha,
                         self.run, self.manifest_attempt, self.attempt, *digests))

    def decision(self, selected, run, attempt):
        if self.selected.tag != "-" and selected.version < self.selected.version:
            raise ReleaseError("stale_release")
        if selected.tag == self.selected.tag:
            if selected != self.selected or run != self.run:
                raise ReleaseError("release_identity_conflict")
            if self.stage == "verified":
                return "verify"
            if self.stage == "retryable" and int(attempt) > int(self.attempt):
                return "resume"
            raise ReleaseError("reconciliation_required")
        if self.stage not in {"verified", "closed"}:
            raise ReleaseError("reconciliation_required")
        if not ancestor(self.selected.sha, selected.sha):
            raise ReleaseError("stale_release_commit")
        return "new"

    def verified_baseline(self):
        if self.stage != "verified" or self.digests is None:
            raise ReleaseError("verified_baseline_missing")
        backend, web = self.digests
        return {name: web if name == "web" else backend for name in APPS}


def resource(value, provider, kind):
    match = RESOURCE.fullmatch(value)
    if not match or match[2].lower() != provider.lower() or match[3].lower() != kind.lower():
        raise ReleaseError("invalid_target_resource")
    return match


def assert_no_caller_release_secrets(source=None, *, extra=()):
    source = os.environ if source is None else source
    names = (name for field, name in RELEASE_CONFIG_KEYS.items() if field != "github_environment_id")
    for name in (*names, *extra):
        if source.get(name):
            raise ReleaseError(f"caller_secret_not_environment_scoped_{name}")


def release_target_from_environment(source=None):
    source = os.environ if source is None else source
    values = {}
    for field, key in RELEASE_CONFIG_KEYS.items():
        value = source.get(key)
        if value is None or not value.strip():
            raise ReleaseError(f"release_config_missing_{key}")
        if value != value.strip():
            raise ReleaseError(f"release_config_invalid_{key}")
        values[field] = value
    if not NUMBER.fullmatch(values["github_environment_id"]):
        raise ReleaseError(f"release_config_invalid_{RELEASE_CONFIG_KEYS['github_environment_id']}")
    for field in ("client", "tenant", "log_workspace"):
        if not re.fullmatch(GUID, values[field], re.I):
            raise ReleaseError(f"release_config_invalid_{RELEASE_CONFIG_KEYS[field]}")
    if (len(values["oidc_subject"]) > 2048 or any(ord(char) < 32 for char in values["oidc_subject"])):
        raise ReleaseError(f"release_config_invalid_{RELEASE_CONFIG_KEYS['oidc_subject']}")
    resource_fields = {
        "environment": ("Microsoft.App", "managedEnvironments"),
        "registry": ("Microsoft.ContainerRegistry", "registries"),
        "job": ("Microsoft.App", "jobs"),
        "api": ("Microsoft.App", "containerApps"),
        "worker": ("Microsoft.App", "containerApps"),
        "web": ("Microsoft.App", "containerApps"),
    }
    for field, (provider, kind) in resource_fields.items():
        try:
            resource(values[field], provider, kind)
        except ReleaseError:
            raise ReleaseError(f"release_config_invalid_{RELEASE_CONFIG_KEYS[field]}") from None
    if not re.fullmatch(r"[a-z0-9-]+\.mysql\.database\.azure\.com", values["mysql_host"]):
        raise ReleaseError(f"release_config_invalid_{RELEASE_CONFIG_KEYS['mysql_host']}")
    return {
        "github_environment_id": int(values["github_environment_id"]),
        "client": values["client"],
        "tenant": values["tenant"],
        "oidc_subject": values["oidc_subject"],
        "environment": values["environment"],
        "registry": values["registry"],
        "job": values["job"],
        "log_workspace": values["log_workspace"].lower(),
        "apps": {name: values[name] for name in APPS},
        "mysql_host": values["mysql_host"],
    }


def single(template):
    containers = template["containers"]
    if len(containers) != 1 or template.get("initContainers"):
        raise ReleaseError("unexpected_container_template")
    return containers[0]


def secret_metadata(configuration):
    secrets = configuration.get("secrets")
    if secrets is None:
        return []
    if not isinstance(secrets, list) or any(
            not isinstance(secret, dict) or not isinstance(secret.get("name"), str) or not secret["name"]
            for secret in secrets):
        raise ReleaseError("invalid_secret_metadata")
    if any(secret.get("value") is not None for secret in secrets):
        raise ReleaseError("unexpected_secret_value")
    return secrets


def executable(args, *, stdin=None, env=None, timeout=90):
    try:
        result = subprocess.run(args, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=env, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise ReleaseError(f"{args[0]}_outcome_unknown") from None
    if result.returncode:
        raise ReleaseError(f"{args[0]}_failed_{result.returncode}")
    return result.stdout


def login(target, expected_sha, *, workflow=WORKFLOW, environment=ENVIRONMENT):
    url = urlsplit(os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"])
    if (url.scheme != "https" or not url.hostname or not url.hostname.endswith(".actions.githubusercontent.com")
            or url.username or url.password or url.port is not None or url.fragment):
        raise ReleaseError("invalid_oidc_endpoint")
    audience = "api://AzureADTokenExchange"
    endpoint = url.geturl() + ("&" if url.query else "?") + urlencode({"audience": audience})
    token = json.loads(exchange(endpoint, token=os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"])[2])["value"]
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "==="))
    subject = claims["sub"]
    binding = f":environment:{environment}:event_name:release:job_workflow_ref:{claims['job_workflow_ref']}"
    repo_scope = r"repo:(?:JumpStarGroup/copilot_sandbox|JumpStarGroup@[0-9]+/copilot_sandbox@[0-9]+)"
    run, attempt = run_identity()
    if (not SHA.fullmatch(expected_sha) or claims["job_workflow_sha"] != expected_sha
            or claims["job_workflow_ref"].casefold() != f"{workflow}@{expected_sha}".casefold()
            or claims["repository"].casefold() != REPO.casefold() or claims["environment"] != environment
            or claims["event_name"] != "release" or claims["aud"] != audience
            or claims["iss"] != "https://token.actions.githubusercontent.com"
            or claims["run_id"] != run or claims["run_attempt"] != attempt or claims["ref"] != os.environ["GITHUB_REF"]
            or subject != target["oidc_subject"]
            or not subject.endswith(binding)
            or not re.fullmatch(repo_scope, subject.removesuffix(binding), re.I)):
        raise ReleaseError("oidc_claim_mismatch")
    executable(["az", "login", "--service-principal", "--username", target["client"], "--tenant", target["tenant"],
                "--federated-token", token, "--allow-no-subscriptions", "--only-show-errors", "--output", "none"])


def poll(check, timeout, code):
    end = time.monotonic() + timeout
    while True:
        value = check()
        if value is not None:
            return value
        if time.monotonic() >= end:
            raise ReleaseError(code)
        time.sleep(5)


def _utc_timestamp(value):
    if not isinstance(value, str):
        raise ValueError
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError
    return parsed.astimezone(timezone.utc)


class Azure:
    def __init__(self, target):
        if not isinstance(target, dict) or set(target) != TARGET_FIELDS:
            raise ReleaseError("invalid_release_target_fields")
        self.target = target
        self.apps = target["apps"]
        self.job = target["job"]
        self.env = target["environment"]
        self.registry = target["registry"]
        self.subscription = resource(self.env, "Microsoft.App", "managedEnvironments")[1]
        self.tokens = {}
        if not isinstance(self.apps, dict) or set(self.apps) != set(APPS):
            raise ReleaseError("invalid_application_allowlist")
        all_resources = [(self.job, "Microsoft.App", "jobs"),
                         (self.registry, "Microsoft.ContainerRegistry", "registries")]
        all_resources.extend((self.apps[name], "Microsoft.App", "containerApps") for name in APPS)
        if (any(resource(value, provider, kind)[1].lower() != self.subscription.lower()
                for value, provider, kind in all_resources)
                or len({value.lower() for value in self.apps.values()}) != len(APPS)
                or not re.fullmatch(r"[a-z0-9-]+\.mysql\.database\.azure\.com", target["mysql_host"])
                or not all(re.fullmatch(GUID, target[k]) for k in ("client", "tenant", "log_workspace"))):
            raise ReleaseError("invalid_target_resource")
        self.registry_host = self.registry.rsplit("/", 1)[-1].lower() + ".azurecr.io"

    def token(self, audience):
        if audience not in self.tokens or float(self.tokens[audience]["expires_on"]) <= time.time() + 120:
            self.login()
            self.tokens[audience] = json.loads(executable([
                "az", "account", "get-access-token", "--tenant", self.target["tenant"],
                "--resource", audience, "--only-show-errors", "--output", "json",
            ]))
        return self.tokens[audience]["accessToken"]

    def login(self):
        login(self.target, os.environ["TRUSTED_WORKFLOW_SHA"])

    def arm(self, path, version=APP_API, *, method="GET", payload=None):
        url = ARM + path + "?" + urlencode({"api-version": version})
        status, headers, body = exchange(url, token=self.token(ARM + "/"), method=method, payload=payload,
                                         codes=(200, 201, 202, 204))
        if method != "GET":
            operation = headers.get("Azure-AsyncOperation")
            location = headers.get("Location")
            if operation or (status == 202 and location):
                terminal = poll(lambda: self.operation(operation or location), 420, "arm_outcome_unknown")
                if location and location != (operation or location):
                    terminal = poll(lambda: self.operation(location), 60, "arm_result_unknown")
                if terminal and "name" in terminal:
                    return terminal
            elif status == 202:
                raise ReleaseError("arm_outcome_unknown")
        return json.loads(body) if body else {}

    def operation(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.netloc != "management.azure.com" or parsed.fragment
                or not parsed.path.lower().startswith(f"/subscriptions/{self.subscription.lower()}/")):
            raise ReleaseError("invalid_arm_operation_link")
        status, _, body = exchange(url, token=self.token(ARM + "/"), codes=(200, 201, 202, 204))
        result = json.loads(body) if body else {}
        state = result.get("status")
        if state in {"Failed", "Canceled"}:
            raise ReleaseError("arm_operation_failed")
        if status in (200, 201, 204) and state in (None, "Succeeded"):
            return result
        return None

    def checked(self, key, location):
        response = self.arm(location)
        props = response["properties"]
        if (response["id"].lower() != location.lower()
                or (props.get("environmentId") or props.get("managedEnvironmentId", "")).lower() != self.env.lower()
                or props["provisioningState"] != "Succeeded"):
            raise ReleaseError(f"{key}_target_or_provisioning_mismatch")
        secret_metadata(props["configuration"])
        return response

    def app(self, name):
        props = self.checked(name, self.apps[name])["properties"]
        config = props["configuration"]
        ingress = config.get("ingress")
        if name in BACKGROUND:
            valid_ingress = ingress is None and props["template"].get("scale", {}).get("minReplicas", 0) >= 1
        else:
            ports = ingress.get("additionalPortMappings") if isinstance(ingress, dict) else None
            valid_ingress = (isinstance(ingress, dict) and ingress["external"] is (name == "web")
                             and (name != "web" or ingress.get("allowInsecure", False) is False)
                             and (ports is None or isinstance(ports, list)
                                  and all(isinstance(port, dict) and port.get("external") is False for port in ports)))
            if name == "web":
                scale = props["template"].get("scale", {})
                valid_ingress = valid_ingress and scale.get("maxReplicas", 10) > scale.get("minReplicas", 0)
        if config["activeRevisionsMode"] != "Single" or single(props["template"])["name"] != name or not valid_ingress:
            raise ReleaseError(f"{name}_topology_changed")
        if name != "web":
            container = single(props["template"])
            flags = {v["name"]: v.get("value") for v in container.get("env", [])}
            if (flags.get("ACA_RELEASE_GATE_REQUIRED") != "true"
                    or flags.get("CONDITIONAL_KEEPALIVE_ENABLED") not in {"true", "false"}):
                raise ReleaseError(f"{name}_release_configuration_missing")
            if name in BACKGROUND:
                probes = container.get("probes", [])
                if (any("exec" in p for p in probes)
                        or not {"Startup", "Readiness"} <= {
                            p["type"] for p in probes if p.get("httpGet", {}).get("path") == "/readyz"
                            and p["httpGet"].get("port") == 8081}):
                    raise ReleaseError(f"{name}_readiness_probe_missing")
        return props

    def assert_keepalive_config(self):
        values = set()
        for name in ("api", "worker", "keepalive"):
            container = single(self.app(name)["template"])
            flags = [entry["value"] for entry in container["env"] if entry["name"] == "CONDITIONAL_KEEPALIVE_ENABLED"]
            if len(flags) != 1:
                raise ReleaseError(f"{name}_keepalive_configuration_invalid")
            values.add(flags[0])
        if len(values) != 1:
            raise ReleaseError("keepalive_configuration_mismatch")

    def app_state(self, name):
        return self.app(name)["runningStatus"]

    def job_template(self):
        record = self.checked("job", self.job)
        job = record["properties"]
        config = job["configuration"]
        secrets = secret_metadata(config)
        if (config["triggerType"] != "Manual" or config["replicaRetryLimit"] != 0
                or not 1 <= config["replicaTimeout"] <= 600
                or config["manualTriggerConfig"]["parallelism"] != 1
                or config["manualTriggerConfig"]["replicaCompletionCount"] != 1
                or [secret["name"] for secret in secrets] != [MIGRATION_SECRET]
                or secrets[0].get("keyVaultUrl")):
            raise ReleaseError("unsafe_migration_job")
        identity = record["identity"]
        assigned = identity.get("userAssignedIdentities", {})
        registries = config["registries"]
        if (identity["type"] != "UserAssigned" or not isinstance(assigned, dict)
                or len(assigned) != 1 or len(registries) != 1):
            raise ReleaseError("unsafe_migration_pull_identity")
        pull_id = next(iter(assigned))
        pull = registries[0]
        if (not pull_id or pull["identity"].lower() != pull_id.lower() or pull["server"] != self.registry_host
                or pull.get("username") or pull.get("passwordSecretRef")):
            raise ReleaseError("unsafe_migration_pull_identity")
        container = single(job["template"])
        env = container.get("env", [])
        database = [item for item in env if item["name"] == "DATABASE_URL"]
        if (container["name"] != "migration" or container.get("volumeMounts") or job["template"].get("volumes")
                or len(database) != 1 or database[0].get("secretRef") != MIGRATION_SECRET
                or database[0].get("value") is not None
                or any(item.get("secretRef") for item in env if item["name"] != "DATABASE_URL")):
            raise ReleaseError("unsafe_migration_container")
        return container

    def assert_job_idle(self):
        executions = self.arm(self.job + "/executions")
        if executions.get("nextLink") or any(
                item["properties"]["status"] not in {"Succeeded", "Failed", "Stopped", "Canceled"}
                for item in executions["value"]):
            raise ReleaseError("migration_job_in_flight_or_unknown")

    def assert_execution_history(self, expected_ids: tuple[str, ...], *, allow_terminal_before: str | None = None):
        executions = self.arm(self.job + "/executions")
        items = executions.get("value")
        expected = {execution_id.lower() for execution_id in expected_ids}
        if (executions.get("nextLink") or not isinstance(items, list)
                or not expected_ids or len(expected) != len(expected_ids)):
            raise ReleaseError("migration_execution_history_changed")
        try:
            cutoff = _utc_timestamp(allow_terminal_before) if allow_terminal_before is not None else None
            observed = set()
            terminal = {"Succeeded", "Failed", "Stopped", "Canceled"}
            for item in items:
                execution_id = item.get("id") if isinstance(item, dict) else None
                if (not isinstance(execution_id, str)
                        or execution_id.rsplit("/", 1)[0].lower() != f"{self.job}/executions".lower()
                        or not re.fullmatch(r"[a-z0-9-]{1,95}", execution_id.rsplit("/", 1)[-1])):
                    raise ValueError
                key = execution_id.lower()
                if key in observed:
                    raise ValueError
                observed.add(key)
                props = item.get("properties")
                if not isinstance(props, dict):
                    raise ValueError
                status = props.get("status")
                if key in expected:
                    if status != "Succeeded":
                        raise ValueError
                else:
                    if cutoff is None or status not in terminal:
                        raise ValueError
                    started = _utc_timestamp(props.get("startTime"))
                    if started >= cutoff:
                        raise ValueError
                    end_time = props.get("endTime")
                    if end_time is not None and not started <= _utc_timestamp(end_time) < cutoff:
                        raise ValueError
            if not expected.issubset(observed):
                raise ValueError
        except (TypeError, ValueError):
            raise ReleaseError("migration_execution_history_changed") from None

    def checkpoint(self):
        path = self.apps["web"] + "/providers/Microsoft.Resources/tags/default"
        tags = self.arm(path, "2021-04-01")["properties"]["tags"]
        return Checkpoint.parse(next((value for name, value in tags.items() if name.lower() == KEY), None))

    def record(self, previous, checkpoint):
        if self.checkpoint() != previous:
            raise ReleaseError("checkpoint_changed")
        path = self.apps["web"] + "/providers/Microsoft.Resources/tags/default"
        self.arm(path, "2021-04-01", method="PATCH", payload={
            "operation": "Merge", "properties": {"tags": {KEY: checkpoint.encode()}},
        })
        if self.checkpoint() != checkpoint:
            raise ReleaseError("checkpoint_readback_failed")
        return checkpoint

    def revisions(self, name):
        result = self.arm(self.apps[name] + "/revisions")
        if result.get("nextLink"):
            raise ReleaseError(f"{name}_revision_list_incomplete")
        return result["value"]

    def active_revisions(self, name):
        return [r for r in self.revisions(name) if r["properties"]["active"]]

    def ready(self, name, image=None, *, run=None, revision_name=None):
        props = self.app(name)
        actual = single(props["template"])["image"]
        if image is not None and image != actual:
            return None
        revision = props.get("latestReadyRevisionName")
        if not revision or props.get("latestRevisionName") != revision:
            return None
        if revision_name is not None and revision != revision_name:
            return None
        if run and not re.search(rf"--r{run}-a[1-9][0-9]{{0,9}}$", revision):
            return None
        active = self.active_revisions(name)
        if len(active) != 1 or active[0]["name"] != revision:
            return None
        state = active[0]["properties"]
        if state["provisioningState"] in ("Failed", "Deprovisioned") or state.get("healthState") == "Unhealthy":
            raise ReleaseError(f"{name}_revision_unhealthy")
        if (name == "web" and props["runningStatus"] == "Running" and state["provisioningState"] == "Provisioned"
                and state.get("replicas") == 0 and state.get("trafficWeight") == 100
                and single(state["template"])["image"] == actual):
            exchange(f"{self.web_url(props)}/healthz", codes=(200, 502, 503, 504), limit=4096)
            return None
        if (props["runningStatus"] != "Running" or state["provisioningState"] != "Provisioned"
                or state.get("runningState") not in ("Running", "RunningAtMaxScale")
                or not isinstance(state["replicas"], int) or state["replicas"] < 1
                or single(state["template"])["image"] != actual):
            return None
        if state.get("healthState") != "Healthy" or name not in BACKGROUND and state.get("trafficWeight") != 100:
            return None
        return actual, revision

    def stopped(self, name):
        if self.app_state(name) != "Stopped":
            return None
        revisions = self.revisions(name)
        return True if revisions and all(type(r["properties"]["replicas"]) is int
                                         and r["properties"]["replicas"] == 0 for r in revisions) else None

    def lifecycle(self, name, action):
        self.app(name)
        self.arm(f"{self.apps[name]}/{action}", method="POST")

    def update(self, name, image, suffix):
        props = self.app(name)
        template = props["template"]
        single(template)["image"] = image
        template.pop("revisionSuffix", None)
        self.arm(self.apps[name], method="PATCH", payload={"properties": {"template": template | {"revisionSuffix": suffix}}})

    def migration(self, image, action, correlation, sha, source=""):
        _, receipt = self.migration_execution(image, action, correlation, sha, source)
        return receipt

    def migration_execution(self, image, action, correlation, sha, source="",
                            *, expected_executions: tuple[str, ...] | None = None,
                            allow_terminal_before: str | None = None):
        if expected_executions is None:
            self.assert_job_idle()
        container = self.job_template()
        args = [action, correlation, sha] + ([source] if source else [])
        command = ["python", "-m", "backend.cloud_release"]
        if expected_executions is not None:
            self.assert_execution_history(
                expected_executions, allow_terminal_before=allow_terminal_before)
        result = self.arm(self.job + "/start", method="POST", payload={"containers": [{
            "name": "migration", "image": image, "resources": container["resources"], "command": command, "args": args,
            "env": [{"name": "DATABASE_URL", "secretRef": MIGRATION_SECRET},
                    {"name": "DATABASE_TLS_REQUIRED", "value": "true"},
                    {"name": "MYSQL_HOST", "value": self.target["mysql_host"]}],
        }]})
        name = result.get("name", "")
        execution_id = f"{self.job}/executions/{name}"
        if (not re.fullmatch(r"[a-z0-9-]{1,95}", name)
                or result.get("id", "").lower() != execution_id.lower()):
            raise ReleaseError("migration_execution_identity_unknown")

        def check():
            response = self.arm(execution_id)
            if response["id"].lower() != execution_id.lower():
                raise ReleaseError("migration_execution_mismatch")
            props = response["properties"]
            execution = single(props["template"])
            if execution["image"] != image or execution["command"] != command or execution["args"] != args:
                raise ReleaseError("migration_execution_mismatch")
            if props["status"] in {"Failed", "Stopped", "Canceled"}:
                raise ReleaseError("migration_job_failed")
            if props["status"] != "Succeeded":
                return None
            return self.job_result(name, correlation, action)

        return execution_id, poll(check, 720, "migration_outcome_unknown")

    def job_result(self, name, correlation, action, *, interval=None):
        job = self.job.rsplit("/", 1)[1]
        time_filter = "TimeGenerated > ago(2h)"
        if interval is not None:
            stamp = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
            if (not isinstance(interval, tuple) or len(interval) != 2
                    or not all(isinstance(value, str) and stamp.fullmatch(value) for value in interval)):
                raise ReleaseError("migration_evidence_interval_invalid")
            time_filter = f"TimeGenerated between (datetime({interval[0]}) .. datetime({interval[1]}))"
        query = (f"ContainerAppConsoleLogs | where {time_filter} "
                 f"| where _ResourceId =~ '{self.env}' "
                 f"| where JobName == '{job}' and ContainerName == 'migration' "
                 f"and ContainerGroupName startswith '{name}-' "
                 "| where Log startswith 'ACA_RELEASE ' | project Message=Log | take 2")
        url = f"{LOGS}/v1/workspaces/{self.target['log_workspace']}/query"
        status, _, data = exchange(url, token=self.token(LOGS_AUDIENCE), method="POST",
                                   codes=(200, 403), payload={"query": query}, retry_safe=True)
        if status == 403:
            raise ReleaseError("migration_log_workspace_access_denied")
        body = json.loads(data)
        if "error" in body or len(body["tables"]) != 1:
            raise ReleaseError("migration_evidence_unknown")
        rows = body["tables"][0]["rows"]
        if not rows:
            return None
        if len(rows) != 1 or len(rows[0]) != 1:
            raise ReleaseError("migration_evidence_conflict")
        message = rows[0][0]
        if not isinstance(message, str) or not message.startswith("ACA_RELEASE "):
            raise ReleaseError("migration_evidence_invalid")
        result = json.loads(message.removeprefix("ACA_RELEASE "))
        fields = {"action", "correlation", "source", "target", "result"}
        if action != "preflight":
            fields.add("gate")
        if (set(result) != fields
                or result["action"] != action or result["correlation"] != correlation
                or action != "preflight" and result["gate"] not in {"open", "draining", "fenced"}
                or not all(HEAD.fullmatch(result[field]) for field in ("source", "target"))):
            raise ReleaseError("migration_evidence_invalid")
        return result

    def web_url(self, props):
        host = props["configuration"]["ingress"]["fqdn"]
        if not re.fullmatch(r"[a-z0-9.-]+\.azurecontainerapps\.io", host):
            raise ReleaseError("invalid_web_probe_target")
        return f"https://{host}"

    def probes(self):
        url = self.web_url(self.app("web"))
        exchange(f"{url}/", limit=1_048_576)
        answer = json.loads(exchange(f"{url}/api/health", limit=4096)[2])
        if answer.get("status") != "ok" or answer.get("database") != "ok":
            raise ReleaseError("api_or_database_unhealthy")


def checked_digest(image):
    ref, _, digest = image.rpartition("@")
    if not ref or not DIGEST.fullmatch(digest):
        raise ReleaseError("image_not_immutable")
    return digest


def archive_context(candidate_dir, sha, target):
    roots = ["backend", "migrations", "alembic.ini", "requirements.txt", "frontend", "infra/aca-release-gate.sql"]
    args = ["git", "-C", candidate_dir]
    if executable(args + ["rev-parse", "HEAD"]).decode().strip() != sha:
        raise ReleaseError("checkout_commit_mismatch")
    archive = executable(args + ["archive", "--format=tar", sha, "--", *roots])
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        for member in tar.getmembers():
            parts = member.name.lower().split("/")
            if (not (member.isfile() or member.isdir())
                    or any(part.startswith(".env") or part in {".git", ".npmrc", "node_modules", "certs"}
                           or part.endswith((".pem", ".key")) for part in parts)):
                raise ReleaseError("invalid_build_context_entry")
        tar.extractall(target, filter="data")


def archive_manifest(candidate_dir, sha):
    roots = ["backend", "migrations", "alembic.ini", "requirements.txt", "frontend", "infra/aca-release-gate.sql"]
    args = ["git", "-C", candidate_dir]
    if executable(args + ["rev-parse", "HEAD"]).decode().strip() != sha:
        raise ReleaseError("checkout_commit_mismatch")
    archive = executable(args + ["archive", "--format=tar", sha, "--", *roots])
    entries = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        for member in tar.getmembers():
            path = member.name
            parts = path.lower().split("/")
            if (not path or path.startswith("/") or "\\" in path or ".." in parts
                    or any(part.startswith(".env") or part in {".git", ".npmrc", "node_modules", "certs"}
                           or part.endswith((".pem", ".key")) for part in parts)
                    or not (member.isfile() or member.isdir()) or path in entries):
                raise ReleaseError("invalid_build_context_entry")
            if member.isdir():
                entries[path] = {"type": "directory", "mode": member.mode & 0o777}
            else:
                stream = tar.extractfile(member)
                if stream is None:
                    raise ReleaseError("invalid_build_context_entry")
                digest = hashlib.sha256(stream.read()).hexdigest()
                entries[path] = {"type": "file", "mode": member.mode & 0o777, "sha256": digest}
    if not entries:
        raise ReleaseError("empty_build_context")
    return entries


def registry(az):
    props = az.arm(az.registry, "2023-07-01")
    host = props["properties"]["loginServer"]
    name = az.registry.rsplit("/", 1)[1]
    if (props["id"].lower() != az.registry.lower() or host != az.registry_host
            or props["properties"].get("adminUserEnabled") is not False):
        raise ReleaseError("registry_target_mismatch")
    return name, host


def images(az, host, selected, run, attempt, candidate_dir, prior=None):
    name = az.registry.rsplit("/", 1)[-1]
    with tempfile.TemporaryDirectory(prefix="aca-release-") as temporary:
        docker_config = Path(temporary, "docker")
        docker_config.mkdir()
        env = os.environ | {"DOCKER_CONFIG": str(docker_config)}
        docker = lambda *args, **kwargs: executable(["docker", *args], env=env, **kwargs)
        refs = {role: f"{host}/sandbox-{role}" for role in ("web", "backend")}
        tag = f"{selected.tag}-{run}-{attempt}"
        if prior is None:
            context = Path(temporary, "source")
            archive_context(candidate_dir, selected.sha, context)
            for role, file in (("web", "frontend/Dockerfile.aca"), ("backend", "backend/Dockerfile")):
                docker("build", "--platform", "linux/amd64", "-f", str(context / file), "-t",
                       f"{refs[role]}:{tag}", str(context), timeout=900)
        az.login()
        access = json.loads(executable(["az", "acr", "login", "-n", name, "--subscription", az.subscription, "--expose-token",
                                        "--only-show-errors", "--output", "json"]))
        if access["loginServer"] != host:
            raise ReleaseError("registry_login_mismatch")
        docker("login", host, "--username", "00000000-0000-0000-0000-000000000000",
               "--password-stdin", stdin=access["accessToken"].encode())
        result = {}
        for role, ref in refs.items():
            if prior is None:
                docker("push", f"{ref}:{tag}", timeout=300)
                digest = json.loads(executable(["az", "acr", "repository", "show", "--name", name,
                                               "--image", f"sandbox-{role}:{tag}", "--only-show-errors",
                                               "--output", "json"]))["digest"]
            else:
                digest = prior[role]
            if not DIGEST.fullmatch(digest):
                raise ReleaseError("invalid_registry_digest")
            config = json.loads(docker("buildx", "imagetools", "inspect", f"{ref}@{digest}", "--format", "{{json .Image}}"))
            if config["architecture"] != "amd64" or config["os"] != "linux":
                raise ReleaseError("invalid_registry_platform")
            result[role] = digest
        return result


def manifest_name(attempt):
    return f"aca-release-images-{attempt}"


def download_document(run, name, filename, *, expected_digest, expected_id=None):
    listings = github(f"/actions/runs/{run}/artifacts?name={name}")
    records = listings["artifacts"]
    if (len(records) != 1 or records[0]["expired"] is not False or not NUMBER.fullmatch(str(records[0]["id"]))
            or records[0]["name"] != name):
        raise ReleaseError("image_manifest_missing")
    artifact = records[0]
    if expected_digest != artifact.get("digest") or (expected_id is not None and str(artifact["id"]) != expected_id):
        raise ReleaseError("image_manifest_not_produced_by_trusted_job")
    _, headers, _ = exchange(API + f"/actions/artifacts/{artifact['id']}/zip", token=os.environ["GH_TOKEN"], codes=(302,))
    url = urlsplit(headers.get("Location", ""))
    if (url.scheme != "https" or not url.hostname or url.username or url.password or url.port is not None
            or url.fragment or not url.hostname.endswith((".blob.core.windows.net", ".actions.githubusercontent.com",
                                                          ".githubusercontent.com"))):
        raise ReleaseError("invalid_artifact_location")
    blob = exchange(url.geturl(), limit=16384)[2]
    if "sha256:" + hashlib.sha256(blob).hexdigest() != expected_digest:
        raise ReleaseError("image_manifest_archive_mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        if archive.namelist() != [filename] or archive.infolist()[0].file_size > 8192:
            raise ReleaseError("invalid_image_manifest")
        return json.loads(archive.read(filename))


def download_manifest(checkpoint, *, expected_digest, expected_id=None):
    document = download_document(
        checkpoint.run, manifest_name(checkpoint.manifest_attempt), "aca-release-images.json",
        expected_digest=expected_digest, expected_id=expected_id,
    )
    if (document.get("protocol") != 2 or document["candidate"] != asdict(checkpoint.selected)
            or (document["run"], document["attempt"]) != (checkpoint.run, checkpoint.manifest_attempt)
            or set(document["digests"]) != {"web", "backend"}
            or not all(DIGEST.fullmatch(digest) for digest in document["digests"].values())):
        raise ReleaseError("image_manifest_identity_mismatch")
    validate_baseline(document["base"])
    return document


def validate_baseline(base):
    if set(base) != set(APPS) or not all(DIGEST.fullmatch(value) for value in base.values()):
        raise ReleaseError("invalid_release_baseline")
    return base


def image_ref(host, app, digest):
    return f"{host}/sandbox-{'web' if app == 'web' else 'backend'}@{digest}"


def ready_baseline(az, host, expected=None):
    az.assert_keepalive_config()
    baseline = {}
    for name in APPS:
        before = poll(lambda: az.ready(name), 480, f"{name}_baseline_not_ready") if name == "web" else az.ready(name)
        if before is None:
            raise ReleaseError(f"{name}_baseline_not_ready")
        image, _ = before
        digest = checked_digest(image)
        if image != image_ref(host, name, digest) or (expected is not None and digest != expected[name]):
            raise ReleaseError(f"{name}_baseline_changed")
        baseline[name] = digest
    az.probes()
    return baseline


class Publish:
    def __init__(self, az, checkpoint):
        self.az = az
        self.checkpoint = checkpoint
        self.stage = checkpoint.stage

    def record(self, stage):
        self.stage = stage
        self.checkpoint = self.az.record(self.checkpoint, replace(self.checkpoint, stage=stage))

    def run_job(self, image, action, source="", index=""):
        self.record(action)
        cp = self.checkpoint
        try:
            return self.az.migration(image, action, f"{cp.run}-{cp.attempt}-{action}{index}", cp.selected.sha, source)
        except ReleaseError:
            summary(f"- `{action}` did not complete with verified evidence; reconcile in Azure.")
            raise

    def stop(self, name):
        if self.az.stopped(name):
            return
        self.record(f"stop-{name}")
        self.az.lifecycle(name, "stop")
        poll(lambda: self.az.stopped(name), 480, f"{name}_stop_outcome_unknown")

    def ready(self, name, desired):
        return self.az.ready(name, desired[name], run=self.checkpoint.run)

    def finish(self, desired, plan, *, verify_attempt=None, resume=False):
        image = desired["api"]
        if verify_attempt is not None:
            # Inspect the database without overwriting the verified checkpoint.
            self.stage = "verify-inspect"
            cp = self.checkpoint
            report = self.az.migration(image, "inspect", f"{cp.run}-{verify_attempt}-inspect", cp.selected.sha)
            if (report["result"], report["source"], report["target"]) != (
                    "schema_current", plan.target, plan.target):
                raise ReleaseError("verified_release_schema_mismatch")
            if report["gate"] != "open":
                raise ReleaseError("verified_release_gate_not_open")
            self.stage = "verify"
        else:
            report = self.run_job(image, "inspect")
            source, target = report["source"], report["target"]
            pending = source != target
            if report["result"] != ("migration_pending" if pending else "schema_current"):
                raise ReleaseError("schema_result_mismatch")
            if target != plan.target or (source != plan.source and not (resume and not pending)):
                raise ReleaseError("schema_baseline_changed")
            if pending and plan.mode != "maintenance":
                raise ReleaseError("migration_window_not_approved")
            already_new = {name for name in APPS if self.ready(name, desired)}
            gate = report["gate"]
            if pending and already_new:
                raise ReleaseError("apps_running_before_migration")
            if pending:
                if gate == "open":
                    plan.check_window(720)
                    drained = self.run_job(image, "drain", source)
                    if (drained["result"], drained["gate"], drained["source"], drained["target"]) != (
                            "draining", "draining", source, target):
                        raise ReleaseError("drain_evidence_invalid")
                    gate = "draining"
                if gate == "draining":
                    for index in range(1, 21):
                        plan.check_window(720)
                        fence = self.run_job(image, "fence", source, str(index))
                        if (fence["source"], fence["target"]) != (source, target):
                            raise ReleaseError("fence_evidence_invalid")
                        if (fence["result"], fence["gate"]) == ("fenced", "fenced"):
                            break
                        if (fence["result"], fence["gate"]) != ("busy", "draining"):
                            raise ReleaseError("fence_evidence_invalid")
                        if index < 20:
                            time.sleep(15)
                    else:
                        raise ReleaseError("maintenance_not_idle")
                    gate = "fenced"
                for name in ("web", "api", "worker", "keepalive"):
                    plan.check_window(480)
                    self.stop(name)
                if not all(self.az.stopped(name) for name in APPS):
                    raise ReleaseError("old_apps_not_stopped")
                plan.check_window(720)
                result = self.run_job(image, "upgrade", source)
                if (result["result"], result["gate"], result["source"], result["target"]) != (
                        "migrated", "fenced", source, target):
                    raise ReleaseError("migration_result_mismatch")
            elif plan.mode == "maintenance":
                if (not resume or gate not in {"fenced", "open"}
                        or gate == "open" and already_new != set(APPS)
                        or gate == "fenced" and any(not self.az.stopped(name)
                                                   for name in APPS if name not in already_new)):
                    raise ReleaseError("partial_maintenance_requires_reconciliation")
            elif gate != "open":
                raise ReleaseError("rolling_requires_open_gate")
            summary(f"- Database: **{'migrated' if pending else 'skipped (schema current)'}**; schema `{target}`.")
            for name in APPS:
                plan.check_window(480)
                if self.ready(name, desired):
                    continue
                suffix = f"r{self.checkpoint.run}-a{self.checkpoint.attempt}"
                props = self.az.app(name)
                current, revision = single(props["template"])["image"], props.get("latestRevisionName") or ""
                if current != desired[name] or not re.search(rf"--r{self.checkpoint.run}-a[1-9][0-9]{{0,9}}$", revision):
                    self.record(f"update-{name}")
                    self.az.update(name, desired[name], suffix)
                if self.az.app_state(name) == "Stopped":
                    plan.check_window(480)
                    self.record(f"start-{name}")
                    self.az.lifecycle(name, "start")
                poll(lambda: self.ready(name, desired), 480, f"{name}_revision_not_ready")
                summary(f"- `{name}` rollout completed.")
            if gate == "fenced":
                plan.check_window(720)
                self.az.probes()
                if not all(self.ready(name, desired) for name in APPS):
                    raise ReleaseError("application_version_or_readiness_mismatch")
                result = self.run_job(image, "reopen", target)
                if (result["result"], result["gate"], result["source"], result["target"]) != (
                        "opened", "open", target, target):
                    raise ReleaseError("reopen_evidence_invalid")
            self.record("verify")
        self.az.probes()
        actual = {name: self.ready(name, desired) for name in APPS}
        if any(result is None for result in actual.values()):
            raise ReleaseError("application_version_or_readiness_mismatch")
        for name, result in actual.items():
            assert result is not None
            digest = checked_digest(result[0])
            suffix = result[1].rsplit("--", 1)[-1]
            revision = f"`{suffix}`" if re.fullmatch(r"r[0-9]{1,20}-a[0-9]{1,10}", suffix) else "existing (see Azure)"
            summary(f"- `{name}`: `{digest}`, revision {revision}, ready.")
        if verify_attempt is None:
            self.stage = "verified"
            self.checkpoint = self.az.record(self.checkpoint, replace(
                self.checkpoint, stage="verified", manifest_digest=None,
                digests=(checked_digest(desired["api"]), checked_digest(desired["web"])),
            ))
        summary("- Homepage HTTP 200; API and database healthy. **Verified**.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("candidate", "prepare", "deploy"))
    parser.add_argument("--candidate-dir", default="candidate")
    parser.add_argument("--manifest", type=Path, default=Path("aca-release-images.json"))
    args = parser.parse_args()
    phase = args.command
    publish = None
    try:
        if args.command == "candidate":
            assert_no_caller_release_secrets()
            return verify_candidate()
        selected, plan = candidate()
        if (selected.sha != os.environ["APPROVAL_CANDIDATE_SHA"]
                or plan.notes_hash != os.environ["APPROVAL_NOTES_HASH"]):
            raise ReleaseError("approved_candidate_mismatch")
        run, attempt = run_identity()
        target = release_target_from_environment()
        approval(run, attempt, str(target["github_environment_id"]), maintenance=plan.mode == "maintenance")
        az = Azure(target)
        cp = az.checkpoint()
        if args.command == "prepare":
            decision = cp.decision(selected, run, attempt)
            if decision in ("verify", "resume"):
                return
            plan.check_window()
            phase = "preflight"
            az.job_template()
            az.assert_job_idle()
            _, host = registry(az)
            baseline = ready_baseline(az, host, cp.verified_baseline() if cp.stage == "verified" else None)
            phase = "reserve"
            cp = az.record(cp, Checkpoint("reserved", selected, run, attempt, attempt))
            phase = "images"
            digests = images(az, host, selected, run, attempt, args.candidate_dir)
            args.manifest.write_text(json.dumps({
                "protocol": 2, "candidate": asdict(selected), "run": run, "attempt": attempt, "digests": digests,
                "base": baseline, "plan": [plan.mode, plan.source, plan.target],
            }), encoding="utf-8")
            summary(f"- Candidate `{selected.tag}` at `{selected.sha}`: both images pushed and read back.")
            return
        if cp.selected != selected or cp.run != run:
            raise ReleaseError("checkpoint_candidate_mismatch")
        if cp.stage == "reserved" and cp.attempt == attempt and args.manifest.is_file():
            decision = "new"
        else:
            decision = cp.decision(selected, run, attempt)
        phase = "manifest_and_target"
        manifest = None
        if decision == "new":
            artifact_id = os.environ["TRUSTED_ARTIFACT_ID"]
            digest = "sha256:" + os.environ["TRUSTED_ARTIFACT_DIGEST"].removeprefix("sha256:")
            if not NUMBER.fullmatch(artifact_id) or not DIGEST.fullmatch(digest):
                raise ReleaseError("trusted_artifact_identity_missing")
            manifest = download_manifest(cp, expected_id=artifact_id, expected_digest=digest)
            cp = az.record(cp, replace(cp, stage="images", manifest_digest=digest))
        elif decision == "resume":
            if cp.manifest_digest is None:
                raise ReleaseError("checkpoint_manifest_missing")
            manifest = download_manifest(cp, expected_digest=cp.manifest_digest)
        _, host = registry(az)
        if manifest is not None:
            plan.check_window()
            if manifest["plan"] != [plan.mode, plan.source, plan.target]:
                raise ReleaseError("original_cutover_plan_changed")
            digests = manifest["digests"]
            desired = {name: image_ref(host, name, digests["web" if name == "web" else "backend"]) for name in APPS}
            if decision == "new":
                ready_baseline(az, host, manifest["base"])
            else:
                for name in APPS:
                    allowed = {image_ref(host, name, manifest["base"][name]), desired[name]}
                    current = single(az.app(name)["template"])["image"]
                    if current not in allowed or any(
                        single(revision["properties"]["template"])["image"] not in allowed
                        for revision in az.active_revisions(name)
                    ):
                        raise ReleaseError(f"{name}_baseline_changed")
            az.job_template()
            az.assert_job_idle()
            if decision == "resume":
                images(az, host, selected, run, attempt, args.candidate_dir, prior=digests)
                cp = az.record(cp, replace(cp, stage="images", attempt=attempt))
        else:
            desired = {name: image_ref(host, name, digest) for name, digest in cp.verified_baseline().items()}
        az.assert_keepalive_config()
        publish = Publish(az, cp)
        publish.finish(desired, plan, verify_attempt=attempt if decision == "verify" else None,
                       resume=decision == "resume")
    except ReleaseError as error:
        step = publish.stage if publish else phase
        summary(f"- **Failed or unconfirmed at `{step}`:** `{error}`. No automatic retry or rollback.")
        raise SystemExit(f"Release blocked at {step}: {error}") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, zipfile.BadZipFile, tarfile.TarError):
        step = publish.stage if publish else phase
        summary(f"- **Failed or unconfirmed at `{step}`:** missing or invalid data. Inspect restricted evidence.")
        raise SystemExit(f"Release blocked at {step}: missing or invalid data.") from None


if __name__ == "__main__":
    main()
