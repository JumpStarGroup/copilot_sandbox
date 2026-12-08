"""Initialize a transient Copilot host in a running Azure Sandbox."""

import logging
import re
import shlex
from pathlib import Path
from uuid import UUID

from .azure_sandboxes import AzureSandboxClient


LOG = logging.getLogger(__name__)
_CLI_VERSION_EVIDENCE = re.compile(
    r"copilot-cli before=([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,4}) "
    r"update=(yes|no) after=([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,4})"
)


def check_copilot_model_list(client: AzureSandboxClient, sandbox_id: str) -> None:
    script = Path(__file__).with_name("copilot_model_probe.py").read_text(encoding="utf-8")
    result = client.execute_command(sandbox_id, command="python3", args=["-c", script], working_directory="/tmp")
    if result.get("stdout", "").strip() != "copilot-model-list=passed" or result.get("stderr", "").strip():
        raise ValueError("The Copilot model-list result could not be verified.")


def start_pat_host(client: AzureSandboxClient, sandbox_id: str, resource_id: str, environment_name: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*", environment_name) or len(environment_name) > 100:
        raise ValueError("Invalid environment name.")
    unit = f"copilot-sandbox-{UUID(resource_id).hex}"
    script = f"""
set -eu
cli=$(command -v copilot) || exit 10
case "$cli" in /*) ;; *) exit 10 ;; esac
[ -n "${{HOME:-}}" ] && [ -d "$HOME" ] || exit 11
[ "$(id -u)" = 0 ] || exit 12
load=$(systemctl show {shlex.quote(unit)}.service --property=LoadState --value 2>/dev/null || true)
[ "$load" = not-found ] || exit 13
supported_version() {{
  local version
  version=$("$cli" --no-auto-update --version 2>/dev/null) || return 2
  [[ "$version" =~ GitHub[[:space:]]Copilot[[:space:]]CLI[[:space:]]([0-9]{{1,3}})\\.([0-9]{{1,3}})\\.([0-9]{{1,4}}) ]] || return 2
  version_number="${{BASH_REMATCH[1]}}.${{BASH_REMATCH[2]}}.${{BASH_REMATCH[3]}}"
  local major=$((10#${{BASH_REMATCH[1]}})) minor=$((10#${{BASH_REMATCH[2]}})) patch=$((10#${{BASH_REMATCH[3]}}))
  (( major > 1 || (major == 1 && (minor > 0 || patch >= 114)) ))
}}
version_status=0
supported_version || version_status=$?
[ "$version_status" != 2 ] || exit 18
before="$version_number"
updated=no
if [ "$version_status" = 1 ]; then
  if timeout 40s "$cli" update >/dev/null 2>&1; then
    :
  else
    exit 17
  fi
  cli=$(command -v copilot) || exit 18
  case "$cli" in /*) ;; *) exit 18 ;; esac
  supported_version || exit 18
  updated=yes
fi
"$cli" --no-auto-update config ahpEnvironment.allowCreatingNewSessions true >/dev/null 2>&1 || exit 19
systemd-run --unit={shlex.quote(unit)} --same-dir --property=User=root \\
  --property=Restart=on-failure --property=RestartSec=5 \\
  --property=StandardOutput=null --property=StandardError=null --setenv="HOME=$HOME" \\
  "$cli" --no-auto-update --host-environment {shlex.quote(environment_name)} >/dev/null 2>&1 || exit 20
sleep 5 || exit 21
if ! (
  [ "$(systemctl show {shlex.quote(unit)}.service --property=ActiveState --value)" = active ] &&
  [ "$(systemctl show {shlex.quote(unit)}.service --property=SubState --value)" = running ] &&
  pid=$(systemctl show {shlex.quote(unit)}.service --property=MainPID --value) &&
  case "$pid" in ''|*[!0-9]*|0) false ;; *) kill -0 "$pid" ;; esac
); then
  systemctl stop {shlex.quote(unit)}.service >/dev/null 2>&1 || exit 15
  exit 14
fi
printf 'copilot-cli before=%s update=%s after=%s\\n' "$before" "$updated" "$version_number"
"""
    result = client.execute_command(sandbox_id, command="bash", args=["-c", script])
    evidence = _CLI_VERSION_EVIDENCE.fullmatch(result.get("stdout", "").strip())
    if evidence is None:
        LOG.warning("Copilot CLI version evidence unavailable: unit=%s", unit)
    else:
        LOG.info("Copilot CLI version evidence: unit=%s before=%s update=%s after=%s", unit, *evidence.groups())
