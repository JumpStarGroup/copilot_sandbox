"""Local, bounded development evidence capture; does not access live services."""
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[4]
EVIDENCE = Path(__file__).resolve().parent
COMMANDS = {
    "targeted": [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                 "tests\\test_api.py", "tests\\test_service.py", "-k",
                 "admin_query or admin_applicants or admin_projection or admin_creation or admin_pending or admin_count"],
    "related": [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                "tests\\test_api.py", "tests\\test_service.py"],
    "gate": [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
             "tests\\test_api.py", "tests\\test_service.py", "tests\\test_resource_workflow.py",
             "tests\\test_worker.py", "tests\\test_device_flow.py", "tests\\test_host_process.py",
             "tests\\test_azure_sandboxes.py", "tests\\test_migrations.py"],
    "build": [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "npm --prefix frontend run build"],
    "diff": ["git", "--no-pager", "diff", "--check"],
    "i18n": ["node", "--input-type=module", "-e", """
import i18n from './frontend/src/i18n.js';
function leaves(value, prefix = '') {
  return Object.entries(value).flatMap(([key, item]) => typeof item === 'object'
    ? leaves(item, prefix + key + '.') : [prefix + key]);
}
const en = leaves(i18n.options.resources.en.translation).sort();
const zh = leaves(i18n.options.resources.zh.translation).sort();
if (JSON.stringify(en) !== JSON.stringify(zh)) {
  console.error('Mismatched translation keys', en.filter(key => !zh.includes(key)), zh.filter(key => !en.includes(key)));
  process.exit(1);
}
console.log('Paired translation leaf keys:', en.length);
"""],
    "handoff": [sys.executable, "-c", """
import json
from pathlib import Path
import subprocess
root = Path.cwd()
folder = root / 'docs/evidence/sandbox-operation-feedback/20261126-ac07-13-dev-1141'
initial = json.loads((folder / 'protected-checkpoint.json').read_text(encoding='utf-8'))
final = json.loads((folder / 'final-content-manifest.json').read_text(encoding='utf-8'))
assert final['branch'] == 'chore/agent-workflow-governance'
assert final['head'] == initial['head']
differences = [path for path, value in initial['protected_blobs'].items() if final['protected_blobs'].get(path) != value]
assert not differences, differences
for path, value in final['owned_blobs'].items():
    assert subprocess.check_output(['git', 'hash-object', path], text=True).strip() == value, path
document = (root / 'docs/development/dev-sandbox-operation-feedback.md').read_text(encoding='utf-8')
assert len(document.strip()) > 0 and '## 7.' in document
assert not any(line.rstrip() != line for line in document.splitlines())
main = (root / 'frontend/src/main.jsx').read_text(encoding='utf-8')
readme = (root / 'README.md').read_text(encoding='utf-8')
assert 'https://github.com/settings/personal-access-tokens/new' in main and 'https://github.com/settings/personal-access-tokens/new' in readme
for marker in ('function resourceOperationFeedback', 'function activationOperationFeedback', 'function submitResourceOperation'):
    assert marker in main, marker
assert '### 四角色协作与开发规范' in readme and 'python scripts/start.py local-http' in readme
print('Protected checkpoint files unchanged:', len(initial['protected_blobs']))
print('Final owned content identities verified:', len(final['owned_blobs']))
print('Dev document nonempty / final section / whitespace: OK')
print('Inherited PAT links / original feedback helpers / README workflow and startup: present')
print('No branch or HEAD change; working tree remains uncommitted.')
"""],
}

if sys.argv[1] == "manifest":
    paths = ["README.md", "backend/app.py", "backend/service.py", "frontend/src/main.jsx",
             "frontend/src/i18n.js", "frontend/src/style.css", "tests/test_api.py", "tests/test_service.py",
             "docs/development/dev-sandbox-operation-feedback.md"]
    protected = ["backend/models.py", "backend/worker.py", "frontend/package.json", "frontend/package-lock.json",
                 "docs/requirements/req-sandbox-operation-feedback.md", "docs/design/design-sandbox-operation-feedback.md"]
    protected += [str(path.relative_to(ROOT)).replace("\\", "/") for folder in
                  (ROOT / "tests/e2e", ROOT / ".github/agents", ROOT / "migrations") for path in folder.rglob("*")
                  if path.is_file() and "__pycache__" not in str(path)]
    protected += [path for path in subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
                  if path not in paths and path not in protected and (ROOT / path).is_file()]
    result = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "cwd": str(ROOT),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "branch": subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip(),
        "status": subprocess.check_output(["git", "--no-pager", "status", "--short"], cwd=ROOT, text=True),
        "owned_blobs": {path: subprocess.check_output(["git", "hash-object", path], cwd=ROOT, text=True).strip() for path in paths},
        "protected_blobs": {path: subprocess.check_output(["git", "hash-object", path], cwd=ROOT, text=True).strip() for path in protected},
        "build_blobs": {str(path.relative_to(ROOT)).replace("\\", "/"):
                        subprocess.check_output(["git", "hash-object", str(path)], cwd=ROOT, text=True).strip()
                        for path in (ROOT / "frontend/dist").rglob("*") if path.is_file()},
    }
    destination = EVIDENCE / sys.argv[2]
    if destination.exists():
        raise RuntimeError("Evidence already exists; use a new filename")
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {destination.name}: HEAD={result['head']}, branch={result['branch']}, "
          f"owned={len(result['owned_blobs'])}, protected={len(result['protected_blobs'])}, "
          f"build={len(result['build_blobs'])}")
else:
    name, filename = sys.argv[1:3]
    destination = EVIDENCE / filename
    if destination.exists():
        raise RuntimeError("Evidence already exists; use a new filename")
    command = COMMANDS[name]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    content = (f"cwd: {ROOT}\nUTC: {datetime.now(timezone.utc).isoformat()}\n"
               f"command: {subprocess.list2cmdline(command)}\nexit_code: {completed.returncode}\n"
               f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}")
    destination.write_text(content, encoding="utf-8")
    print(content)
    sys.exit(completed.returncode)
