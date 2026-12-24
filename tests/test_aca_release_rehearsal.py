import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "JumpStarGroup/copilot_sandbox/.github/workflows/aca-release-trusted.yml"


def load_rehearsal():
    spec = importlib.util.spec_from_file_location(
        "aca_release_rehearsal", ROOT / "scripts" / "azure" / "aca_release_rehearsal.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_actions_read_from_cloud_release_cli():
    rehearsal = load_rehearsal()
    actions = rehearsal.migration_actions((ROOT / "backend" / "cloud_release.py").read_text(encoding="utf-8"))
    assert rehearsal.REQUIRED_MIGRATION_ACTIONS <= actions
    narrowed = 'parser.add_argument("action", choices=("inspect", "upgrade"))'
    assert rehearsal.REQUIRED_MIGRATION_ACTIONS - rehearsal.migration_actions(narrowed) == {"drain", "fence", "reopen"}


def test_caller_pins_only_accept_full_sha_for_trusted_workflow():
    rehearsal = load_rehearsal()
    sha = "529a6f9d786112495f22fb785163a6c32c5df62f"
    assert rehearsal.caller_pins(f"    uses: {WORKFLOW}@{sha}\n", WORKFLOW) == [sha]
    template = (ROOT / ".github" / "workflows" / "aca-release.yml.example").read_text(encoding="utf-8")
    assert rehearsal.caller_pins(template, WORKFLOW) == []
    assert rehearsal.caller_pins(f"    uses: {WORKFLOW}@main\n", WORKFLOW) == []


def test_cutover_suggestion_requires_maintenance_only_when_heads_differ():
    rehearsal = load_rehearsal()
    assert rehearsal.cutover_suggestion("0009_keepalive_rules", "0009_keepalive_rules") == [
        "Mode: rolling", "Schema: 0009_keepalive_rules -> 0009_keepalive_rules"]
    lines = rehearsal.cutover_suggestion("0009_keepalive_rules", "0010_next")
    assert lines[:2] == ["Mode: maintenance", "Schema: 0009_keepalive_rules -> 0010_next"]
    assert lines[2].startswith("Window: ")
