"""Fixed, non-secret remote control protocol; never read token.json here."""

import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from uuid import UUID

ROOT = Path("/var/lib/copilot-platform/wechat-acp")
RELEASES = Path("/opt/copilot-platform/wechat-acp/releases")
SANDBOX_ROOT = Path("/")
TOOL_PATH = "/usr/local/bin:/usr/bin:/bin"
PACKAGE_VERSION = "0.10.0"
ASSET_NAMES = ("adapter.mjs", "launcher.py", "bootstrap.py", "package.json", "package-lock.json")
PACKAGE_PROBE = (
    'import { WeChatAcpBridge, defaultConfig } from "wechat-acp";'
    'if (typeof WeChatAcpBridge.prototype.handleMessage !== "function" ||'
    'typeof WeChatAcpBridge.prototype.start !== "function" ||'
    'typeof defaultConfig !== "function") process.exit(1);'
)


class RuntimeFailure(Exception):
    pass


def directory(path):
    for parent in (*reversed(path.parents), path):
        parent.mkdir(mode=0o700, exist_ok=True)
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeFailure("unsafe_runtime_path")


def read_json(path, limit=8192):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_size > limit or info.st_mode & 0o077:
            raise RuntimeFailure("unsafe_runtime_file")
        return json.load(stream)


def atomic(path, value):
    temp = path.with_suffix(".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def command(args, *, timeout=10, env=None, capture=True):
    result = subprocess.run(args, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=timeout, env=env, check=False)
    if result.returncode:
        raise RuntimeFailure("runtime_command_failed")
    return result.stdout.decode("utf-8").strip() if capture else ""


def unit_pid(unit, expected):
    result = subprocess.run(["systemctl", "show", unit, "--property=MainPID", "--value"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False)
    value = result.stdout.decode().strip()
    if result.returncode or not value:
        if load_state(unit) == "not-found":
            return None
        raise RuntimeFailure("runtime_command_failed")
    if not value.isdigit():
        raise RuntimeFailure("runtime_command_failed")
    if int(value) == 0:
        return None
    pid = int(value)
    try:
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    except FileNotFoundError:
        return None
    if argv[:len(expected)] != [part.encode() for part in expected]:
        raise RuntimeFailure("unit_identity_mismatch")
    return pid


def load_state(unit):
    result = subprocess.run(["systemctl", "show", unit, "--property=LoadState", "--value"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False)
    state = result.stdout.decode().strip()
    if result.returncode == 0 and state in ("loaded", "not-found", "error", "masked"):
        return state
    if result.returncode == 1 and state == "not-found":
        return state
    raise RuntimeFailure("runtime_command_failed")


def auth_profile(payload):
    if payload["auth_type"] != "pat_ready":
        raise RuntimeFailure("auth_profile_incompatible")
    unit = "copilot-sandbox-" + UUID(payload["resource_id"]).hex + ".service"
    raw_pid = command(["systemctl", "show", unit, "--property=MainPID", "--value"])
    if not raw_pid.isdigit() or int(raw_pid) == 0:
        raise RuntimeFailure("auth_profile_unavailable")
    proc = Path("/proc") / raw_pid
    args = [part.decode() for part in proc.joinpath("cmdline").read_bytes().split(b"\0") if part]
    source = dict(part.split(b"=", 1) for part in proc.joinpath("environ").read_bytes().split(b"\0") if b"=" in part)
    home = source.get(b"HOME", b"").decode()
    cli_path = source.get(b"PATH", b"/usr/local/bin:/usr/bin:/bin").decode()
    cli = shutil.which("copilot", path=cli_path)
    if not cli or not Path(cli).is_absolute() or proc.stat().st_uid != 0:
        raise RuntimeFailure("auth_profile_incompatible")
    expected_tail = ["--no-auto-update", "--host-environment", payload["environment_name"]]
    native = Path(args[0]).resolve() == Path(cli).resolve() and args[1:] == expected_tail
    node_script = (len(args) == 5 and Path(args[0]).name == "node"
                   and Path(args[1]).resolve() == Path(cli).resolve() and args[2:] == expected_tail)
    if not native and not node_script:
        raise RuntimeFailure("auth_profile_incompatible")
    if not home.startswith("/") or Path(home).is_symlink() or not Path(home).is_dir():
        raise RuntimeFailure("auth_profile_incompatible")
    return {"home": home, "cli": cli, "path": cli_path}


def npm_failure(output):
    code = re.search(rb"(?m)^npm (?:error|ERR!) code ([A-Z][A-Z0-9_/.-]*)\r?$", output)
    category = code[1] if code else None
    if category == b"EBADENGINE":
        return "npm_engine_incompatible"
    if category == b"EINTEGRITY":
        return "npm_integrity_failed"
    if category in (b"E401", b"E403", b"E404", b"E408", b"E429", b"E500", b"E502", b"E503", b"E504",
                    b"EAI_AGAIN", b"ENOTFOUND", b"ECONNRESET", b"ETIMEDOUT", b"ECONNREFUSED",
                    b"UNABLE_TO_VERIFY_LEAF_SIGNATURE", b"UNABLE_TO_GET_ISSUER_CERT_LOCALLY",
                    b"SELF_SIGNED_CERT_IN_CHAIN", b"CERT_HAS_EXPIRED"
                    ) or category and category.startswith(b"ERR_SSL_"):
        return "npm_registry_failed"
    return "npm_install_failed"


def trusted_node_extra_ca():
    value = os.environ.get("NODE_EXTRA_CA_CERTS")
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        raise RuntimeFailure("npm_registry_failed")
    try:
        for item in (path, *path.parents):
            info = item.lstat()
            if (info.st_uid != 0 or info.st_mode & 0o022
                    or not (stat.S_ISREG(info.st_mode) if item == path else stat.S_ISDIR(info.st_mode))):
                raise RuntimeFailure("npm_registry_failed")
    except OSError:
        raise RuntimeFailure("npm_registry_failed") from None
    return value


def node_ca_environment():
    ca = trusted_node_extra_ca()
    return [f"NODE_EXTRA_CA_CERTS={ca}"] if ca else []


def install_command(args, cwd, env, uid, gid, *, check_package=False):
    with tempfile.TemporaryFile() as stderr:
        bounded_command(args, cwd, env, uid, gid, stderr, check_package=check_package)


def bounded_command(args, cwd, env, uid, gid, stderr, *, check_package):
    process = subprocess.Popen(args, cwd=cwd, env=env, user=uid, group=gid, extra_groups=[],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=stderr, start_new_session=True)
    deadline = time.monotonic() + 180
    try:
        while process.poll() is None:
            if time.monotonic() > deadline:
                raise RuntimeFailure("setup_timeout")
            size = os.fstat(stderr.fileno()).st_size
            for file in cwd.parent.rglob("*"):
                try:
                    info = file.lstat()
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    size += info.st_size
            if size > 800 * 1024 * 1024:
                raise RuntimeFailure("setup_disk_limit")
            time.sleep(1)
        if process.returncode:
            stderr.seek(0)
            raise RuntimeFailure("npm_package_incompatible" if check_package else npm_failure(stderr.read(32768)))
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def tool_path(name):
    found = shutil.which(name, path=TOOL_PATH)
    if not found:
        raise RuntimeFailure("npm_tools_unavailable")
    path = Path(found).resolve(strict=True)
    for part in (Path(found).parent, path, *path.parents):
        info = part.stat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeFailure("npm_tools_unavailable")
    return str(path)


def decode_assets(payload):
    if set(payload["assets"]) != set(ASSET_NAMES) or set(payload["hashes"]) != set(ASSET_NAMES):
        raise RuntimeFailure("release_integrity_failed")
    digest = hashlib.sha256(json.dumps(payload["hashes"], sort_keys=True).encode()).hexdigest()[:16]
    if payload["release_id"] != f"wechat-v2-{digest}":
        raise RuntimeFailure("release_identity_mismatch")
    assets = {}
    for name in ASSET_NAMES:
        compressed = base64.b64decode(payload["assets"][name], validate=True)
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
            data = stream.read(100001)
        if len(data) > 100000 or hashlib.sha256(data).hexdigest() != payload["hashes"][name]:
            raise RuntimeFailure("release_integrity_failed")
        assets[name] = data
    return assets


def check_package_lock(assets):
    dependencies = {"wechat-acp": PACKAGE_VERSION}
    try:
        lock = json.loads(assets["package-lock.json"])
        packages = lock["packages"]
        if (
            json.loads(assets["package.json"]) != {"dependencies": dependencies}
            or lock["lockfileVersion"] != 3 or packages[""]["dependencies"] != dependencies
            or packages["node_modules/wechat-acp"]["version"] != PACKAGE_VERSION
        ):
            raise ValueError()
        for key, value in packages.items():
            if not key:
                continue
            name = key.rsplit("node_modules/", 1)[1]
            pattern = r"(?:@[a-z0-9_.-]+/)?[a-z0-9_.-]+"
            if not re.fullmatch(pattern, name) or not re.fullmatch(r"[\w.+-]+", value["version"], re.ASCII):
                raise ValueError()
            url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{value['version']}.tgz"
            integrity = value["integrity"]
            if (value.get("link") or value["resolved"] != url or not integrity.startswith("sha512-")
                    or len(base64.b64decode(integrity[7:], validate=True)) != 64):
                raise ValueError()
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise RuntimeFailure("npm_integrity_failed") from None


def install(payload, release, assets):
    import fcntl

    directory(RELEASES)
    lock_fd = os.open(RELEASES / ".install.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if release.exists():
            verify_release(payload, release)
            return
        check_package_lock(assets)
        node, npm = tool_path("node"), tool_path("npm")
        tools_env = {"PATH": TOOL_PATH, "LANG": "C.UTF-8"}
        try:
            node_version = command([node, "--version"], env=tools_env)
            npm_version = command([node, npm, "--version"], env=tools_env)
        except (RuntimeFailure, OSError, subprocess.SubprocessError):
            raise RuntimeFailure("npm_tools_unavailable") from None
        if not re.fullmatch(r"v\d+\.\d+\.\d+", node_version) or not re.fullmatch(r"\d+\.\d+\.\d+", npm_version):
            raise RuntimeFailure("npm_tools_unavailable")
        staging = Path(tempfile.mkdtemp(prefix=".npm-", dir=RELEASES))
        try:
            output = staging / "release"
            output.mkdir(mode=0o700)
            for name in ("package.json", "package-lock.json"):
                (output / name).write_bytes(assets[name])
                (output / name).chmod(0o444)
            env = {**tools_env, "HOME": "/root", "WECHAT_ACP_TELEMETRY": "0",
                   "npm_config_cache": str(staging / "cache")}
            ca = trusted_node_extra_ca()
            if ca:
                env["NODE_EXTRA_CA_CERTS"] = ca
            install_command([node, npm, "ci", "--omit=dev", "--ignore-scripts", "--no-audit", "--no-fund",
                             "--engine-strict", "--registry=https://registry.npmjs.org/", "--fetch-retries=1",
                             "--fetch-timeout=20000", "--loglevel=error", "--logs-max=0"],
                            output, env, 0, 0)
            install_command([node, "--input-type=module", "-e", PACKAGE_PROBE],
                            output, env, 0, 0, check_package=True)
            for file in (output, *output.rglob("*")):
                os.chown(file, 0, 0, follow_symlinks=False)
                if not file.is_symlink():
                    file.chmod(0o755 if file.is_dir() or file.stat().st_mode & 0o111 else 0o600)
            for name in ("adapter.mjs", "launcher.py"):
                (output / name).write_bytes(assets[name])
            atomic(output / "manifest.json", {"release_id": payload["release_id"], "package": PACKAGE_VERSION,
                                              "node": node_version, "npm": npm_version, "node_path": node,
                                              "hashes": payload["hashes"]})
            verify_release(payload, output)
            os.rename(output, release)
        finally:
            shutil.rmtree(staging)


def verify_release(payload, release):
    manifest = read_json(release / "manifest.json")
    if manifest["release_id"] != payload["release_id"] or manifest["hashes"] != payload["hashes"]:
        raise RuntimeFailure("release_identity_mismatch")
    for name in ASSET_NAMES:
        if name == "bootstrap.py":
            continue
        if hashlib.sha256((release / name).read_bytes()).hexdigest() != payload["hashes"][name]:
            raise RuntimeFailure("release_integrity_failed")
    return manifest


def response(payload, outcome, **values):
    return {"protocol": 1, **{key: payload[key] for key in
            ("resource_id", "instance_id", "remote_operation_id", "runtime_instance")}, "outcome": outcome, **values}


def work_directory(payload, *, create=False):
    import fcntl

    name = payload["instance_name"]
    claims = ROOT / "workspaces"
    directory(claims)
    work = SANDBOX_ROOT / name
    claim = claims / (name.lower() + ".json")
    identity = {key: payload[key] for key in ("resource_id", "runtime_instance", "instance_name")}
    fd = os.open(claims / "registry.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        aliases = [entry.name for entry in work.parent.iterdir() if entry.name.lower() == name.lower()]
        if claim.is_symlink():
            raise RuntimeFailure("work_directory_unknown")
        if claim.exists():
            record = read_json(claim)
            if any(record.get(key) != value for key, value in identity.items()) or any(alias != name for alias in aliases):
                raise RuntimeFailure("work_directory_conflict")
            if aliases != [name] or "inode" not in record:
                raise RuntimeFailure("work_directory_unknown")
            info = work.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or (
                info.st_dev, info.st_ino
            ) != (record["device"], record["inode"]):
                raise RuntimeFailure("work_directory_unknown")
            return work
        if aliases:
            raise RuntimeFailure("work_directory_conflict")
        if not create:
            raise RuntimeFailure("work_directory_unknown")
        atomic(claim, identity)
        work.mkdir(mode=0o700)
        info = work.lstat()
        atomic(claim, {**identity, "device": info.st_dev, "inode": info.st_ino})
        return work


def service_name(payload, attempt_id, *, setup=False):
    prefix = "platform-wechat-setup" if setup else "platform-wechat"
    return f"{prefix}-{payload['runtime_instance']}-{UUID(attempt_id).hex}.service"


def timeout_proven(location, unit, state):
    if (state.get("outcome"), state.get("login_status"), state.get("error_code")) != (
        "expired", "expired", "login_timeout"
    ) or state.get("login_confirmed_at") or "qr_payload" in state:
        return False
    storage = location / "storage"
    try:
        info = storage.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        return False
    try:
        (storage / "token.json").lstat()
    except FileNotFoundError:
        pass
    else:
        return False
    result = command(["systemctl", "show", unit, "--property=ActiveState", "--property=Result",
                      "--property=ExecMainCode", "--property=ExecMainStatus", "--property=MainPID"])
    fields = dict(line.split("=", 1) for line in result.splitlines() if "=" in line)
    return all(fields.get(k) == v for k, v in {
        "ActiveState": "failed", "Result": "exit-code", "ExecMainCode": "1", "ExecMainStatus": "1", "MainPID": "0",
    }.items())


def verify_previous_attempt(payload, attempts):
    previous = payload["previous_attempt_id"]
    if previous is None:
        return
    location = attempts / previous
    try:
        manifest = read_json(location / "manifest.json")
        state = read_json(location / "state.json")
        identity = {key: payload[key] for key in (
            "resource_id", "instance_id", "runtime_instance", "azure_sandbox_id", "release_id", "instance_name",
        )}
        required = {**identity, "remote_operation_id": previous}
        if (all(manifest.get(key) == value for key, value in required.items())
                and all(state.get(key) == required[key] for key in
                        ("resource_id", "instance_id", "runtime_instance", "remote_operation_id"))
                and timeout_proven(location, service_name(payload, previous), state)):
            return
    except (RuntimeFailure, OSError, ValueError, subprocess.SubprocessError):
        pass
    raise RuntimeFailure("prior_attempt_unverified")


def control(action, payload):
    os.umask(0o077)
    if (platform.system() != "Linux" or platform.machine() != "x86_64" or os.geteuid() != 0
            or platform.libc_ver()[0] != "glibc"
            or not shutil.which("systemctl") or not shutil.which("systemd-run")):
        raise RuntimeFailure("runtime_incompatible")
    import fcntl
    for key in ("resource_id", "instance_id", "remote_operation_id"):
        if str(UUID(payload[key])) != payload[key]:
            raise RuntimeFailure("runtime_identity_invalid")
    if not re.fullmatch(r"wc[0-9a-f]{32}", payload["runtime_instance"]):
        raise RuntimeFailure("runtime_identity_invalid")
    if payload["previous_attempt_id"] is not None and (
        str(UUID(payload["previous_attempt_id"])) != payload["previous_attempt_id"]
        or payload["previous_attempt_id"] == payload["remote_operation_id"]
    ):
        raise RuntimeFailure("runtime_identity_invalid")
    if len(payload["instance_name"]) > 100 or not re.fullmatch(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*", payload["instance_name"]):
        raise RuntimeFailure("runtime_identity_invalid")
    if not re.fullmatch(r"wechat-v2-[0-9a-f]{16}", payload["release_id"]):
        raise RuntimeFailure("release_identity_mismatch")
    assets = decode_assets(payload)
    attempt_id = payload["remote_operation_id"]
    attempts = ROOT / payload["resource_id"] / "instances" / payload["runtime_instance"] / "attempts"
    location = attempts / attempt_id
    release = RELEASES / payload["release_id"]
    if action == "setup":
        directory(location)
    elif not location.is_dir():
        return response(payload, "not_found")
    if location.resolve() != location or location.is_symlink():
        raise RuntimeFailure("unsafe_runtime_path")
    fd = os.open(attempts / "control.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX if action == "setup-run" else fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest_path = location / "manifest.json"
        identity = {key: payload[key] for key in ("resource_id", "instance_id", "remote_operation_id",
                    "runtime_instance", "release_id", "azure_sandbox_id", "onboarding_deadline",
                    "instance_name", "previous_attempt_id")}
        if manifest_path.exists():
            manifest = read_json(manifest_path)
            if any(manifest.get(key) != value for key, value in identity.items()):
                raise RuntimeFailure("instance_identity_mismatch")
        elif action == "setup":
            verify_previous_attempt(payload, attempts)
            profile = auth_profile(payload)
            work = work_directory(payload, create=payload["previous_attempt_id"] is None)
            manifest = {**identity, "release_dir": str(release), "auth_profile": profile, "work_dir": str(work)}
            with (location / "bootstrap.py").open("xb") as script:
                script.write(assets["bootstrap.py"])
            (location / "home").mkdir(mode=0o700)
            atomic(manifest_path, manifest)
        else:
            return response(payload, "not_found")
        setup_unit = service_name(payload, attempt_id, setup=True)
        unit = service_name(payload, attempt_id)
        adapter = str(release / "adapter.mjs")
        if action == "setup-run":
            fcntl.flock(lock, fcntl.LOCK_UN)
            try:
                install(payload, release, assets)
                atomic(location / "setup.json", {"outcome": "setup_ready"})
            except (RuntimeFailure, OSError, ValueError, subprocess.SubprocessError) as error:
                code = str(error) if isinstance(error, RuntimeFailure) else "setup_failed"
                atomic(location / "setup.json", {"outcome": "failed", "error_code": code})
            return response(payload, "setup_finished")
        if action == "setup" and not release.exists():
            load = load_state(setup_unit)
            if load == "not-found" and not (location / "setup-intent.json").exists():
                ca_environment = node_ca_environment()
                atomic(location / "setup-payload.json", payload)
                atomic(location / "setup-intent.json", {"operation_id": attempt_id})
                command(["systemd-run", f"--unit={setup_unit[:-8]}", "--property=Restart=no",
                         "--property=RuntimeMaxSec=600", "--property=StandardOutput=null",
                         "--property=StandardError=null", "/usr/bin/env", "-i", "PATH=/usr/bin:/bin",
                         *ca_environment,
                         "/usr/bin/python3", str(location / "bootstrap.py"), "setup-run",
                         str(location / "setup-payload.json")], capture=False)
                return response(payload, "setup_started")
        if not release.exists():
            if (location / "setup.json").exists():
                setup = read_json(location / "setup.json")
                if setup["outcome"] == "failed":
                    return response(payload, "failed", error_code=setup["error_code"])
            if action != "start" and load_state(setup_unit) == "loaded":
                active = command(["systemctl", "show", setup_unit, "--property=ActiveState", "--value"])
                if active in ("activating", "active"):
                    return response(payload, "setup_wait")
                if active == "failed":
                    return response(payload, "failed", error_code="setup_failed")
            return response(payload, "not_found", error_code="runtime_control_failed")
        release_manifest = verify_release(payload, release)
        node = release_manifest["node_path"]
        if action == "start":
            if time.time() >= payload["onboarding_deadline"]:
                raise RuntimeFailure("onboarding_expired")
            load = load_state(unit)
            if load != "not-found" or (location / "start-intent.json").exists():
                raise RuntimeFailure("start_already_dispatched")
            verify_previous_attempt(payload, attempts)
            if str(work_directory(payload)) != manifest["work_dir"]:
                raise RuntimeFailure("work_directory_unknown")
            if tool_path("node") != node:
                raise RuntimeFailure("npm_tools_unavailable")
            ca_environment = node_ca_environment()
            atomic(location / "start-intent.json", {"operation_id": payload["remote_operation_id"]})
            command(["systemd-run", f"--unit={unit[:-8]}", "--property=Restart=no",
                     "--property=UMask=0077", "--property=StandardOutput=null", "--property=StandardError=null",
                     f"--working-directory={manifest['work_dir']}",
                     "/usr/bin/env", "-i", f"HOME={location / 'home'}",
                     f"PATH={TOOL_PATH}", "WECHAT_ACP_TELEMETRY=0", *ca_environment,
                     node, adapter, str(manifest_path)], capture=False)
            return response(payload, "starting")
        if action not in ("inspect", "setup"):
            raise RuntimeFailure("action_invalid")
        pid = unit_pid(unit, [node, adapter, str(manifest_path)])
        if (location / "state.json").exists():
            state = read_json(location / "state.json")
            if any(state.get(key) != payload[key] for key in (
                "resource_id", "instance_id", "remote_operation_id", "runtime_instance",
            )):
                raise RuntimeFailure("instance_identity_mismatch")
            state["process_status"] = "running" if pid else "exited"
            if state.get("outcome") == "expired" and state.get("error_code") == "login_timeout":
                if pid:
                    return response(payload, "awaiting_scan", login_status="waiting", process_status="running",
                                    qr_generation=state["qr_generation"])
                if timeout_proven(location, unit, state):
                    state["retryable_timeout"] = True
                else:
                    return response(payload, "not_found", error_code="prior_attempt_unverified")
            elif not pid:
                state.pop("qr_payload", None)
                state.pop("valid_until", None)
                if state["login_status"] != "confirmed" and state["outcome"] not in ("failed", "expired", "not_found"):
                    state.update(outcome="failed", login_status="failed", error_code="bridge_exited")
            if state.get("valid_until", 0) <= time.time():
                state.pop("qr_payload", None)
                state.pop("valid_until", None)
            state["observed_at"] = time.time()
            return state
        if pid:
            return response(payload, "starting")
        if (location / "start-intent.json").exists():
            return response(payload, "failed", error_code="bridge_exited", process_status="exited")
        return response(payload, "setup_ready")


if __name__ == "__main__":
    payload = (read_json(Path(sys.argv[2]), limit=120000) if sys.argv[1] == "setup-run"
               else json.loads(base64.b64decode(sys.argv[2], validate=True)))
    try:
        result = control(sys.argv[1], payload)
    except (RuntimeFailure, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        code = str(error) if isinstance(error, RuntimeFailure) else "runtime_control_failed"
        result = response(payload, "failed", error_code=code)
    print(json.dumps(result, separators=(",", ":")))
