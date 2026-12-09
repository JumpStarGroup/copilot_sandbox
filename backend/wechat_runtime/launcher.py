"""Exec the existing Copilot CLI with its verified authentication HOME."""

import json
import os
from pathlib import Path
import sys


manifest = json.loads(Path(sys.argv[1]).read_text())
profile = manifest["auth_profile"]
environment = {
    "HOME": profile["home"],
    "PATH": profile["path"],
    "LANG": "C.UTF-8",
    "WECHAT_ACP_TELEMETRY": "0",
}
if os.environ.get("NODE_EXTRA_CA_CERTS"):
    environment["NODE_EXTRA_CA_CERTS"] = os.environ["NODE_EXTRA_CA_CERTS"]
os.execve(profile["cli"], [profile["cli"], "--no-auto-update", "--acp"], environment)
