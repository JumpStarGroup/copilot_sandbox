"""Local, bounded deployment evidence helper; never emits environment values."""
import datetime
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(r"C:\source\copilot_sandbox")
RUN = ROOT / "docs/evidence/sandbox-operation-feedback/20261126-deploy-1223"
FILES = ["compose.local-http.yaml", "compose.worker.yaml", "compose.pat-local.yaml"]
COMPOSE = ["docker", "--context", "desktop-linux", "compose", "-p", "copilot_sandbox"]
for file in FILES:
    COMPOSE += ["-f", file]
NAMES = {s: f"copilot_sandbox-{s}-1" for s in ["api", "web", "worker", "mysql"]}
EXPECTED_IDS = {
    "api": "bfdee80ae2a35724564985ef7b70b2a05c34a4acd5d189ce02f5281267dc8988",
    "web": "ad86c306e2126a5f26501fa7b428d7b03198aaf4f68f24c6a49825b67ba38ed7",
    "worker": "98f3bb94d9563b95d11598adbd40054e216739985946f8496f00f38393263402",
    "mysql": "7b3356e097ab27101e05b1e9d4cbd6a6c6484306d4cc6788e74ccf716f5746f6",
}
LABELS = [
    "com.docker.compose.project", "com.docker.compose.service",
    "com.docker.compose.project.working_dir", "com.docker.compose.project.config_files",
    "com.docker.compose.config-hash",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())


def save(name, data):
    with (RUN / name).open("x", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=True, indent=2) + "\n")


def command(args):
    p = subprocess.run(args, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    if p.returncode:
        # Parsing failures could contain expanded secrets: retain only opaque error evidence.
        save(f"command-error-{time.time_ns()}.json", {
            "command": args, "exit_code": p.returncode,
            "stdout_sha256": sha(p.stdout.encode()), "stderr_sha256": sha(p.stderr.encode()),
        })
        raise RuntimeError(f"command failed (exit {p.returncode}); raw output withheld")
    return p.stdout


def config():
    return json.loads(command(COMPOSE + ["config", "--format", "json"]))


def env_map(values):
    return dict(v.split("=", 1) for v in values or [] if "=" in v)


def normalize_path(value):
    return str(value).replace("\\", "/").lower().rstrip("/")


def input_lock():
    paths = set(FILES + [
        "compose.shared.yaml", ".dockerignore", "requirements.txt", "requirements-test.txt",
        "alembic.ini", ".env", "README.md",
        "docs/design/design-sandbox-operation-feedback.md",
        "docs/requirements/req-sandbox-operation-feedback.md",
    ])
    for folder in ["backend", "migrations", "frontend", "tests"]:
        for p in (ROOT / folder).rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(ROOT)
            if any(part in ["node_modules", "dist", "__pycache__", ".pytest_cache"] for part in rel.parts):
                continue
            paths.add(rel.as_posix())
    return {
        "head": command(["git", "rev-parse", "HEAD"]).strip(),
        "branch": command(["git", "branch", "--show-current"]).strip(),
        "sha256": {p: sha((ROOT / p).read_bytes()) if (ROOT / p).is_file() else None for p in sorted(paths)},
    }


def snapshot():
    if command(["docker", "context", "show"]).strip() != "desktop-linux":
        raise RuntimeError("Docker context changed")
    endpoint = command(["docker", "context", "inspect", "desktop-linux",
                        "--format", "{{.Endpoints.docker.Host}}"]).strip()
    if endpoint != "npipe:////./pipe/dockerDesktopLinuxEngine":
        raise RuntimeError("Docker endpoint changed")
    cfg = config()
    inspections = json.loads(command(["docker", "--context", "desktop-linux", "inspect"] + list(NAMES.values())))
    result = {
        "captured_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "context": "desktop-linux", "endpoint": endpoint,
        "compose_files": FILES, "compose_config_sha256": digest(cfg),
        "compose_services_sha256": {s: digest(c) for s, c in cfg["services"].items()},
        "containers": {}, "input_lock": input_lock(),
    }
    for s, obj in zip(NAMES, inspections):
        c = obj["Config"]
        labels = c.get("Labels", {})
        if labels.get(LABELS[0]) != "copilot_sandbox" or labels.get(LABELS[1]) != s:
            raise RuntimeError(f"{s}: project/service identity mismatch")
        if normalize_path(labels.get(LABELS[2], "")) != normalize_path(ROOT):
            raise RuntimeError(f"{s}: unauthorized working directory")
        actual_files = [normalize_path(v.strip()) for v in labels.get(LABELS[3], "").split(",")]
        # MySQL was originally created with only the local-http file and is never a mutation target.
        expected_files = ["compose.local-http.yaml"] if s == "mysql" else FILES
        if actual_files != [normalize_path(ROOT / f) for f in expected_files]:
            raise RuntimeError(f"{s}: configuration labels mismatch")
        env = env_map(c.get("Env"))
        intended = cfg["services"][s].get("environment", {})
        differences = sorted(k for k, v in intended.items() if env.get(k) != str(v))
        if differences:
            save(f"environment-conflict-{s}-{time.time_ns()}.json", {"service": s, "fields": differences})
            raise RuntimeError(f"{s}: environment mismatch fields: {','.join(differences)}")
        ports = obj["HostConfig"].get("PortBindings")
        mounts = sorted([
            {"type": m["Type"], "source": m["Source"], "target": m["Destination"], "read_only": not m["RW"]}
            for m in obj.get("Mounts", [])
        ], key=lambda m: m["target"])
        stable = {
            "env": env, "cmd": c.get("Cmd"), "entrypoint": c.get("Entrypoint"),
            "user": c.get("User"), "working_dir": c.get("WorkingDir"), "healthcheck": c.get("Healthcheck"),
            "exposed_ports": c.get("ExposedPorts"), "ports": ports, "mounts": mounts,
            "restart_policy": obj["HostConfig"].get("RestartPolicy"),
            "network_mode": obj["HostConfig"].get("NetworkMode"),
        }
        flags = {}
        for flag in ["APPROVAL_ONLY", "PAT_ACTIVATION_AVAILABLE", "COOKIE_SECURE"]:
            if flag in env:
                if env[flag].lower() not in ["true", "false"]:
                    raise RuntimeError(f"{s}: {flag} is not an allowed boolean")
                flags[flag] = env[flag].lower() == "true"
        result["containers"][s] = {
            "id": obj["Id"], "image_id": obj["Image"],
            "image_reference": c["Image"],
            "labels": {k: labels.get(k) for k in LABELS},
            "ports": ports, "mounts": mounts,
            "environment_sha256": digest(env), "runtime_spec_sha256": digest(stable),
            "flags": flags, "environment_matches_compose": True,
            "running": obj["State"]["Running"],
            "health": obj["State"].get("Health", {}).get("Status", "not_configured"),
            "started_at": obj["State"]["StartedAt"],
        }
    if result["input_lock"]["branch"] != "chore/agent-workflow-governance":
        raise RuntimeError("Work branch changed")
    return result


def unchanged(before, now):
    differences = []
    for key in ["compose_config_sha256", "input_lock"]:
        if before[key] != now[key]:
            differences.append(key)
    for s in NAMES:
        for key in ["id", "image_id", "environment_sha256", "runtime_spec_sha256", "started_at"]:
            if before["containers"][s][key] != now["containers"][s][key]:
                differences.append(f"{s}.{key}")
    return differences


def run_logged(name, args):
    cfg = config()
    sensitive = set()
    for service in cfg["services"].values():
        for key, value in service.get("environment", {}).items():
            if re.search(r"SECRET|PASSWORD|TOKEN|KEY|DATABASE_URL", key, re.I) and value:
                sensitive.add(str(value))
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    p = subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       encoding="utf-8", errors="replace")
    text = p.stdout
    for value in sorted(sensitive, key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    with (RUN / (name + ".log")).open("x", encoding="utf-8") as f:
        f.write(text)
    save(name + "-meta.json", {
        "command": args, "cwd": str(ROOT), "started_at": started,
        "ended_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "exit_code": p.returncode, "log": name + ".log", "secret_redaction_applied": True,
    })
    # Build output is normal local tool output; emit only after secret redaction.
    print(text, end="", flush=True)
    print(f"\n{name}: exit_code={p.returncode}", flush=True)
    return p.returncode


def before():
    snap = snapshot()
    for s in NAMES:
        if snap["containers"][s]["id"] != EXPECTED_IDS[s]:
            save("before-conflict.json", snap)
            raise RuntimeError(f"{s}: changed since caller investigation; stopped before mutation")
        if not snap["containers"][s]["running"]:
            raise RuntimeError(f"{s}: not running")
    if snap["containers"]["api"]["flags"].get("PAT_ACTIVATION_AVAILABLE") is not True:
        raise RuntimeError("PAT flag differs from existing authorized target")
    if snap["containers"]["api"]["flags"].get("APPROVAL_ONLY") is not False:
        raise RuntimeError("Approval-only flag differs from existing authorized target")
    save("before.json", snap)
    rollback = {}
    for s in ["api", "web"]:
        old = snap["containers"][s]["image_id"]
        tag = f"copilot_sandbox-{s}:rollback-20261126-deploy-1223"
        exists = subprocess.run(["docker", "--context", "desktop-linux", "image", "inspect", tag],
                                cwd=ROOT, capture_output=True).returncode == 0
        if exists:
            raise RuntimeError(f"{s}: rollback tag already exists")
        command(["docker", "--context", "desktop-linux", "image", "tag", old, tag])
        confirmed = command(["docker", "--context", "desktop-linux", "image", "inspect", tag,
                             "--format", "{{.Id}}"]).strip()
        if confirmed != old:
            raise RuntimeError(f"{s}: rollback tag verification failed")
        rollback[s] = {"image_id": old, "local_tag": tag, "verified": True}
    save("rollback-images.json", rollback)
    print(json.dumps({"snapshot": "before.json", "rollback": rollback,
                      "flags": snap["containers"]["api"]["flags"],
                      "environment_matches_compose": True}, indent=2))


def build():
    old = json.loads((RUN / "before.json").read_text())
    now = snapshot()
    diffs = unchanged(old, now)
    save("prebuild-check.json", {"differences": diffs, "snapshot": now})
    if diffs:
        raise RuntimeError("Concurrent changes before build: " + ",".join(diffs))
    rc = run_logged("build-api-web", COMPOSE + ["build", "api", "web"])
    if rc:
        return rc
    images = {}
    for s in ["api", "web"]:
        ref = config()["services"][s].get("image") or f"copilot_sandbox-{s}"
        images[s] = {"reference": ref, "image_id": command([
            "docker", "--context", "desktop-linux", "image", "inspect", ref,
            "--format", "{{.Id}}"]).strip()}
    save("built-images.json", images)
    print(json.dumps(images, indent=2))
    return 0


def deploy():
    old = json.loads((RUN / "before.json").read_text())
    now = snapshot()
    diffs = unchanged(old, now)
    built = json.loads((RUN / "built-images.json").read_text())
    for s, image in built.items():
        actual = command(["docker", "--context", "desktop-linux", "image", "inspect",
                          image["reference"], "--format", "{{.Id}}"]).strip()
        if actual != image["image_id"]:
            diffs.append(s + ".built_image_tag")
    save("predeploy-check.json", {"differences": diffs, "snapshot": now})
    if diffs:
        raise RuntimeError("Concurrent changes before replacement: " + ",".join(diffs))
    # Recreate both target services once; Nginx must resolve the newly recreated API.
    return run_logged("up-api-web", COMPOSE + [
        "up", "-d", "--no-deps", "--no-build", "--pull", "never",
        "--force-recreate", "--wait", "--wait-timeout", "120", "api", "web",
    ])


def blocked_end():
    old = json.loads((RUN / "before.json").read_text())
    now = snapshot()
    diffs = unchanged(old, now)
    save("after-build-blocked.json", now)
    refs = {}
    for s in ["api", "web"]:
        ref = now["containers"][s]["image_reference"]
        refs[s] = {
            "reference": ref,
            "local_tag_image_id": command([
                "docker", "--context", "desktop-linux", "image", "inspect", ref,
                "--format", "{{.Id}}"]).strip(),
            "running_image_id": now["containers"][s]["image_id"],
        }
    http = {}
    # Check the existing service only; this is not verification of a newly deployed candidate.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for path in ["/api/health", "/"]:
        try:
            with opener.open("http://127.0.0.1:8080" + path, timeout=10) as response:
                body = response.read()
                http[path] = {"http_status": response.status, "body_sha256": sha(body)}
        except urllib.error.URLError as exc:
            http[path] = {"error_type": type(exc.reason).__name__,
                          "errno": getattr(exc.reason, "errno", None),
                          "winerror": getattr(exc.reason, "winerror", None)}
            break  # Do not route around socket permission failures.
        except Exception as exc:
            http[path] = {"error_type": type(exc).__name__}
            break
    manifest = json.loads((ROOT / "docs/evidence/sandbox-operation-feedback/20261126-ac07-13-dev-1141/final-content-manifest.json").read_text())
    checks = {}
    for group in ["owned_blobs", "protected_blobs"]:
        checks[group] = {}
        for name, expected in manifest[group].items():
            actual = command(["git", "hash-object", name]).strip() if (ROOT / name).is_file() else None
            checks[group][name] = {"expected_blob": expected, "current_blob": actual,
                                   "matches_previous": actual == expected}
    save("candidate-content-check.json", checks)
    summary = {
        "status": "BLOCKED_BEFORE_DEPLOYMENT", "build_exit_code": 1,
        "reason": "API pip download TLS SSLV3_ALERT_HANDSHAKE_FAILURE at files.pythonhosted.org",
        "deployment_executed": False, "rollback_executed": False,
        "before_after_differences": diffs, "all_running_containers_unchanged": not diffs,
        "image_references": refs, "existing_service_http": http,
        "new_candidate_health_version_assets_auth_checks": "NOT_EXECUTED: API build failed; no replacement",
        "configuration_unchanged": old["compose_config_sha256"] == now["compose_config_sha256"],
        "worker_mysql_unchanged": all(
            old["containers"][s][k] == now["containers"][s][k]
            for s in ["worker", "mysql"]
            for k in ["id", "image_id", "environment_sha256", "runtime_spec_sha256", "started_at"]
        ),
        "git_status": command(["git", "--no-pager", "status", "--short"]),
        "next_decision": "User to resolve Docker build package-download TLS access, then authorize another bounded retry",
    }
    save("deployment-result.json", summary)
    print(json.dumps(summary, ensure_ascii=True, indent=2), flush=True)
    return 1 if diffs else 0


if __name__ == "__main__":
    try:
        action = sys.argv[1]
        rc = {"before": before, "build": build, "deploy": deploy, "blocked-end": blocked_end}[action]()
        sys.exit(rc or 0)
    except Exception as exc:
        # Only intentionally safe validation messages are emitted; unexpected exceptions remain opaque.
        message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        save(f"failure-{time.time_ns()}.json", {"action": sys.argv[1], "error": message})
        print("STOPPED: " + message, flush=True)
        sys.exit(1)
