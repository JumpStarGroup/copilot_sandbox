"""Validate local evidence/protected inputs without launching browsers or services."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

from run_evidence import EVIDENCE, ROOT, manifest, save


def functions(source):
    return {node.name: ast.dump(node, include_attributes=False)
            for node in ast.parse(source).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")}


def main():
    initial = json.loads((EVIDENCE / "initial-manifest.json").read_text(encoding="utf-8"))
    current = manifest()
    changed_protected = {path: {"before": before, "after": current.get(path)}
                         for path, before in initial["sha256"].items()
                         if not path.startswith("tests/e2e/") and current.get(path) != before}
    save("protected-input-check.json", {"changed_count": len(changed_protected),
                                       "changed": changed_protected})
    assert not changed_protected, changed_protected
    tests = {}
    for path in ("tests/test_api.py", "tests/test_service.py", "tests/e2e/test_portal.py"):
        old = functions(subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT).decode("utf-8"))
        now = functions((ROOT / path).read_text(encoding="utf-8"))
        tests[path] = {"original_count": len(old), "current_count": len(now),
                       "removed": sorted(set(old) - set(now)),
                       "changed_original": sorted(name for name in old if old[name] != now.get(name))}
        assert not tests[path]["removed"]
        if "/e2e/" not in path:
            assert not tests[path]["changed_original"], tests[path]
    save("original-test-integrity.json", tests)
    # Machine-readable count of actual executions; repeated tests remain separate.
    executions = {}
    from xml.etree import ElementTree
    for path in EVIDENCE.glob("*.xml"):
        root = ElementTree.parse(path).getroot()
        cases = root.findall(".//testcase")
        executions[path.name] = {
            "cases": len(cases),
            "failed": sum(case.find("failure") is not None or case.find("error") is not None for case in cases),
            "skipped": sum(case.find("skipped") is not None for case in cases),
        }
    save("execution-counts.json", executions)
    defect_path = EVIDENCE / "web-feedback-03" / (
        "tests_e2e_test_feedback_boundaries.py_test_pat_submission_clear_close_navigate_reopen_tracks_without_replay")
    calls, resource_snapshots = [], []
    with zipfile.ZipFile(defect_path / "trace.zip") as trace:
        for name in trace.namelist():
            if not name.endswith(".network"):
                continue
            for line in trace.read(name).decode("utf-8").splitlines():
                snapshot = json.loads(line).get("snapshot", {})
                req, res = snapshot.get("request", {}), snapshot.get("response", {})
                if "/api/" not in req.get("url", ""):
                    continue
                calls.append({"method": req.get("method"), "url": req.get("url"), "http": res.get("status")})
                sha = res.get("content", {}).get("_sha1")
                if sha and "resources" in req.get("url", ""):
                    body = json.loads(trace.read("resources/" + sha))
                    for row in body if isinstance(body, list) else [body]:
                        resource_snapshots.append({key: row.get(key) for key in (
                            "id", "operation_id", "operation_type", "operation_stage", "can_activate",
                            "provisioning_status", "device_auth_status")})
    save("D-01-trace-summary.json", {
        "calls": calls, "resource_snapshots": resource_snapshots,
        "activation_posts": sum(call["method"] == "POST" and call["url"].endswith("/activation") for call in calls),
        "cancellation_requests": sum("/activation/cancel" in call["url"] for call in calls),
    })
    report = ROOT / "docs/testing/test-sandbox-operation-feedback.md"
    assert report.stat().st_size > 0
    paths = [path for path in EVIDENCE.rglob("*") if path.is_file() and "backend-tmp" not in path.parts]
    save("evidence-sha256.json", {path.relative_to(EVIDENCE).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                 for path in paths})
    print(json.dumps({"protected_changes": changed_protected, "test_integrity": tests,
                      "executions": executions}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
