"""E2E-owned local evidence collector; no shared service or database operations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/evidence/sandbox-operation-feedback/20261126-test-independent-1255"


def manifest():
    paths = []
    for folder in ("backend", "frontend/src", "migrations", "tests", ".github/agents"):
        paths.extend(p for p in (ROOT / folder).rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts)
    paths.extend(ROOT / name for name in (
        "README.md", "requirements.txt", "requirements-test.txt", "alembic.ini",
        "frontend/package.json", "frontend/package-lock.json", "scripts/start.py",
        "docs/PROJECT-WORKFLOW-ROLES-DEV-TEST.md",
        "docs/requirements/req-sandbox-operation-feedback.md",
        "docs/design/design-sandbox-operation-feedback.md",
        "docs/development/dev-sandbox-operation-feedback.md",
        "compose.yaml", "compose.local-http.yaml", "compose.worker.yaml", "compose.pat-local.yaml"))
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(set(paths))}


def save(name, value):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / name
    if path.exists():
        raise RuntimeError(f"Evidence already exists: {name}")
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        save(args.name + ".json", {
            "cwd": str(ROOT), "branch": subprocess.check_output(
                ["git", "branch", "--show-current"], cwd=ROOT, text=True).strip(),
            "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "status": subprocess.check_output(["git", "--no-pager", "status", "--short"], cwd=ROOT, text=True),
            "sha256": manifest(),
        })
        return 0
    env = os.environ.copy()
    # Do not inherit authorization for business databases or live integration.
    for key in ("MYSQL_TEST_DATABASE_URL", "MYSQL_MIGRATION_TEST_DATABASE_URL",
                "DATABASE_URL", "LIVE_PORTAL_URL", "LIVE_TEST_JWT_SECRET"):
        env.pop(key, None)
    env["PYTHONIOENCODING"] = "utf-8"
    start = time.time()
    save(args.name + "-started.json", {"command": command, "cwd": str(ROOT), "started": start})
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = EVIDENCE / (args.name + ".log")
    log.write_text(result.stdout + "\n--- stderr ---\n" + result.stderr, encoding="utf-8")
    save(args.name + "-result.json", {"command": command, "cwd": str(ROOT),
         "started": start, "ended": time.time(), "exit_code": result.returncode})
    print(result.stdout)
    print(result.stderr, file=sys.stderr)
    print(f"ACTUAL_EXIT_CODE={result.returncode}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
