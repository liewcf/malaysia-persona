"""Create a private client bundle using the mini's public host key and MagicDNS name."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from malaysia_personas.dataset import ROOT, verified
from malaysia_personas.models import TOOLS
from malaysia_personas.query import execute

os.umask(0o077)
doc, _ = verified()
tailscale = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
host = json.loads(subprocess.check_output([tailscale, "status", "--json"]))["Self"]["DNSName"].rstrip(".")
user = subprocess.check_output(["/usr/bin/id", "-un"], text=True).strip()
key = Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()[:2]
assert key[0] == "ssh-ed25519" and host.endswith(".ts.net")
folder = ROOT / ".runtime/Malaysia-Personas-Air"
folder.mkdir(parents=True, exist_ok=True)
(folder / "known_hosts").write_text(f"{host} {' '.join(key)}\n")
args = ["-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o",
        "UserKnownHostsFile=~/.config/malaysia-personas/known_hosts", "-o", "ConnectTimeout=8",
        "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes", f"{user}@{host}",
        str(ROOT / ".venv/bin/personas-mcp")]
ids = execute("create_panel", {"count": 20, "seed": 42, "fields": ["uuid"]})["ids"]
settings = dict(args=args, tools=sorted(TOOLS), revision=doc["revision"], records=doc["rows"],
                panel_sha256=hashlib.sha256("\n".join(ids).encode()).hexdigest())
(folder / "target.json").write_text(json.dumps(settings, indent=2))
(folder / "codex.toml").write_text(
    '[mcp_servers.malaysia_personas]\ncommand = "/usr/bin/ssh"\n'
    f'args = {json.dumps(args)}\nenabled_tools = {json.dumps(list(TOOLS))}\n'
    'startup_timeout_sec = 25\ntool_timeout_sec = 30\n')
shutil.copyfile(ROOT / "examples/install_air.py", folder / "install_air.py")
shutil.copytree(ROOT / "skills/malaysia-personas", folder / "malaysia-personas", dirs_exist_ok=True)
print(shutil.make_archive(str(folder), "zip", folder.parent, folder.name))
