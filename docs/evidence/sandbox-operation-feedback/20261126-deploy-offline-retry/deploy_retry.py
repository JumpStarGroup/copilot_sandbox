"""Reuse identical installed dependencies without downloading or weakening TLS."""
import importlib.util
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(r"C:\source\copilot_sandbox")
RUN = ROOT / "docs" / "evidence" / "sandbox-operation-feedback" / "20261126-deploy-offline-retry"
PRIOR = ROOT / "docs" / "evidence" / "sandbox-operation-feedback" / "20261126-deploy-1223"
spec = importlib.util.spec_from_file_location("deployment_evidence", PRIOR / "deployment_check.py")
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)
evidence.RUN = RUN
BASE_TAG = "copilot_sandbox-api:base-20261126-deploy-offline-retry"
WEB_IMAGE = "sha256:e8baee36e4581fedc2d5d8403a9154122f9476d4f6f3526f6c4eb96b3d4edc7c"


def prepare():
    before = evidence.snapshot()
    for service, expected in evidence.EXPECTED_IDS.items():
        if before["containers"][service]["id"] != expected:
            raise RuntimeError(f"{service}: changed since authorized target was inspected")
    prior = json.loads((PRIOR / "before.json").read_text(encoding="utf-8"))
    if before["input_lock"] != prior["input_lock"]:
        raise RuntimeError("Candidate source/configuration changed since validated deployment attempt")
    evidence.save("before.json", before)
    base = before["containers"]["api"]["image_id"]
    probe = (
        "import hashlib,pathlib,importlib.metadata,flask,sqlalchemy,jwt;"
        "print(hashlib.sha256(pathlib.Path('/app/requirements.txt').read_bytes()).hexdigest())"
    )
    actual = evidence.command([
        "docker", "--context", "desktop-linux", "run", "--rm", "--network", "none",
        "--read-only", "--entrypoint", "python", base, "-c", probe,
    ]).strip()
    expected = evidence.sha((ROOT / "requirements.txt").read_bytes())
    if actual != expected:
        raise RuntimeError("Immutable base requirements differ; offline reuse is not permitted")
    if evidence.command([
        "git", "diff", "--name-only", "HEAD", "--", "requirements.txt",
        r"backend\Dockerfile", r"frontend\Dockerfile", "migrations", "alembic.ini",
    ]).strip():
        raise RuntimeError("Dependency/runtime definition changed; offline reuse is not permitted")
    evidence.command(["docker", "--context", "desktop-linux", "image", "tag", base, BASE_TAG])
    rollback = {}
    for service in ("api", "web"):
        tag = f"copilot_sandbox-{service}:rollback-20261126-deploy-1223"
        actual = evidence.command([
            "docker", "--context", "desktop-linux", "image", "inspect", tag,
            "--format", "{{.Id}}",
        ]).strip()
        if actual != before["containers"][service]["image_id"]:
            raise RuntimeError(f"{service}: rollback image identity mismatch")
        rollback[service] = {"image_id": actual, "tag": tag}
    evidence.save("dependency-provenance.json", {
        "base_image_id": base, "base_tag": BASE_TAG,
        "requirements_sha256": expected, "immutable_base_imports": "passed",
        "runtime_and_dependency_definitions_unchanged": True,
        "dockerfile_sha256": evidence.sha((RUN / "Dockerfile.api").read_bytes()),
        "rollback": rollback,
        "source_lock": before["input_lock"],
        "reason": "Regular dependency download failed TLS; reuse exact existing dependencies",
    })
    rc = evidence.run_logged("build-api-offline", [
        "docker", "--context", "desktop-linux", "build", "--pull=false",
        "-f", str(RUN / "Dockerfile.api"), "-t", "copilot_sandbox-api", ".",
    ])
    if rc:
        return rc
    built = {}
    for service in ("api", "web"):
        reference = f"copilot_sandbox-{service}"
        actual = evidence.command([
            "docker", "--context", "desktop-linux", "image", "inspect", reference,
            "--format", "{{.Id}}",
        ]).strip()
        if service == "web" and actual != WEB_IMAGE:
            raise RuntimeError("Web candidate tag changed concurrently")
        built[service] = {"reference": reference, "image_id": actual}
    evidence.save("built-images.json", built)
    print(json.dumps({"prepared": built, "dependency_identity": "verified"}, indent=2))
    return 0


def deploy_and_verify():
    rc = evidence.deploy()
    if rc:
        return rc
    return verify_current()


def verify_current():
    before = json.loads((RUN / "before.json").read_text(encoding="utf-8"))
    built = json.loads((RUN / "built-images.json").read_text(encoding="utf-8"))
    after = evidence.snapshot()
    evidence.save("after-verification.json", after)
    if before["compose_config_sha256"] != after["compose_config_sha256"]:
        raise RuntimeError("Compose configuration changed during deployment")
    if before["input_lock"] != after["input_lock"]:
        raise RuntimeError("Candidate source changed during deployment")
    for service in ("worker", "mysql"):
        for key in ("id", "image_id", "environment_sha256", "runtime_spec_sha256", "started_at"):
            if before["containers"][service][key] != after["containers"][service][key]:
                raise RuntimeError(f"{service}: protected service changed")
    for service in ("api", "web"):
        if after["containers"][service]["image_id"] != built[service]["image_id"]:
            raise RuntimeError(f"{service}: deployed image does not match candidate")
        if before["containers"][service]["environment_sha256"] != after["containers"][service]["environment_sha256"]:
            raise RuntimeError(f"{service}: environment changed")
        if before["containers"][service]["runtime_spec_sha256"] != after["containers"][service]["runtime_spec_sha256"]:
            if service != "web":
                raise RuntimeError(f"{service}: runtime configuration changed")
            old_mounts = before["containers"][service]["mounts"]
            new_mounts = after["containers"][service]["mounts"]
            if len(old_mounts) != len(new_mounts):
                raise RuntimeError("Web mounts changed")
            for old_mount, new_mount in zip(old_mounts, new_mounts):
                for key in ("type", "target", "read_only"):
                    if old_mount[key] != new_mount[key]:
                        raise RuntimeError("Web mount configuration changed")
                if (not re.match(r"^[A-Za-z]:[\\/]", old_mount["source"])
                        or evidence.normalize_path(old_mount["source"]) != evidence.normalize_path(new_mount["source"])):
                    raise RuntimeError("Web bind source changed")
            obj = json.loads(evidence.command([
                "docker", "--context", "desktop-linux", "inspect", evidence.NAMES[service],
            ]))[0]
            config = obj["Config"]
            stable = {
                "env": evidence.env_map(config.get("Env")),
                "cmd": config.get("Cmd"), "entrypoint": config.get("Entrypoint"),
                "user": config.get("User"), "working_dir": config.get("WorkingDir"),
                "healthcheck": config.get("Healthcheck"), "exposed_ports": config.get("ExposedPorts"),
                "ports": obj["HostConfig"].get("PortBindings"), "mounts": old_mounts,
                "restart_policy": obj["HostConfig"].get("RestartPolicy"),
                "network_mode": obj["HostConfig"].get("NetworkMode"),
            }
            if evidence.digest(stable) != before["containers"][service]["runtime_spec_sha256"]:
                raise RuntimeError("Web runtime differs beyond Windows bind path spelling")
            evidence.save("windows-bind-path-case.json", {
                "service": "web", "before_mounts": old_mounts, "after_mounts": new_mounts,
                "same_windows_paths": True, "all_other_runtime_fields_identical": True,
                "initial_verification": "failed due to c: versus C: host bind source spelling",
            })
        if not after["containers"][service]["running"]:
            raise RuntimeError(f"{service}: not running")
    if after["containers"]["api"]["health"] != "healthy":
        raise RuntimeError("Deployed API is not healthy")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def read(path, expected=200):
        try:
            response = opener.open("http://127.0.0.1:8080" + path, timeout=15)
        except urllib.error.HTTPError as error:
            if error.code != expected:
                raise
            return b""
        with response:
            if response.status != expected:
                raise RuntimeError(f"{path}: HTTP {response.status}, expected {expected}")
            return response.read()

    read("/api/health")
    for path in ("/api/v1/admin/requests", "/api/v1/admin/resources", "/api/v1/admin/applicants"):
        read(path, 401)
    checks = {"api_health_http": 200, "anonymous_admin_http": 401, "api_sources": {}, "assets": {}}
    for file in ("app.py", "service.py"):
        probe = (
            "import hashlib,pathlib;"
            f"print(hashlib.sha256(pathlib.Path('/app/backend/{file}').read_bytes()).hexdigest())"
        )
        actual = evidence.command([
            "docker", "--context", "desktop-linux", "exec", evidence.NAMES["api"],
            "python", "-c", probe,
        ]).strip()
        expected = evidence.sha((ROOT / "backend" / file).read_bytes())
        if actual != expected:
            raise RuntimeError(f"Deployed backend/{file} differs from candidate")
        checks["api_sources"][file] = actual
    index = read("/")
    image_index = evidence.command([
        "docker", "--context", "desktop-linux", "exec", evidence.NAMES["web"],
        "sha256sum", "/usr/share/nginx/html/index.html",
    ]).split()[0]
    if evidence.sha(index) != image_index:
        raise RuntimeError("Served index differs from deployed image")
    checks["index_sha256"] = image_index
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+\.(?:js|css))"', index.decode("utf-8"))
    if not any(asset.endswith(".js") for asset in assets) or not any(asset.endswith(".css") for asset in assets):
        raise RuntimeError("Index is missing expected JS/CSS assets")
    for asset in assets:
        if not re.fullmatch(r"/assets/[A-Za-z0-9_.-]+\.(js|css)", asset):
            raise RuntimeError("Unexpected static asset path")
        payload = read(asset)
        actual = evidence.command([
            "docker", "--context", "desktop-linux", "exec", evidence.NAMES["web"],
            "sha256sum", "/usr/share/nginx/html" + asset,
        ]).split()[0]
        if evidence.sha(payload) != actual:
            raise RuntimeError("Served static asset differs from deployed image")
        checks["assets"][asset] = {"http_status": 200, "sha256": actual}
        if asset.endswith(".js"):
            text = payload.decode("utf-8")
            if not all(label in text for label in ("审批队列", "全部申请", "全部 Sandbox")):
                raise RuntimeError("Deployed JS is missing expected administrator menus")
            if "Azure 交付和 Sandbox 内授权集成尚不可用" in text:
                raise RuntimeError("Deployed JS still contains the obsolete delivery notice")
    checks["runtime_configuration_unchanged"] = True
    checks["worker_mysql_unchanged"] = True
    checks["flags"] = after["containers"]["api"]["flags"]
    checks["images"] = built
    checks["url"] = "http://127.0.0.1:8080"
    checks["independent_test_or_business_acceptance"] = "not performed"
    evidence.save("verification.json", checks)
    print(json.dumps(checks, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    action = sys.argv[1]
    rc = {"prepare": prepare, "deploy": deploy_and_verify, "verify": verify_current}[action]()
    raise SystemExit(rc)
