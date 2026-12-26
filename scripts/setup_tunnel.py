"""Provision only this user's Malaysia Personas tunnel. Never accept secrets on argv."""
import argparse
import getpass
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile

from malaysia_personas.dataset import Problem, verified
from malaysia_personas.service import (CLIENT, CONFIG, HOME, ID, KEY, LABEL, LAUNCHCTL, PLIST,
                                       PROFILE, STATE, agent, launched, private_dirs, profile,
                                       profile_id, safe, status, wait_ready)


def doctor(file, env):
    result = subprocess.run([CLIENT, "doctor", "--profile-file", str(file), "--json"],
                            env=env, capture_output=True, timeout=40)
    if not result.stdout.startswith(b"{"):
        raise Problem("Profile validation failed. Check the installed tunnel-client version.")
    data = json.loads(result.stdout)
    failures = [x["id"] for x in data["checks"] if x.get("status") == "FAIL"]
    if result.returncode or failures:
        raise Problem("Tunnel checks failed. Review locally: " + ", ".join(failures))
    print("Tunnel profile checks passed", len(data["checks"]))


def preflight():
    if sys.platform != "darwin":
        raise Problem("The managed tunnel needs macOS and launchd. See docs/setup.md for local MCP.")
    if not Path(CLIENT).is_file() or not os.access(CLIENT, os.X_OK):
        raise Problem(f"Missing executable {CLIENT}. See docs/chatgpt.md for the Homebrew installation.")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "local-fixture.yaml"
        fixture = profile("tunnel_" + "2" * 32).replace("https://api.openai.com", "http://127.0.0.1:1")
        file.write_text(fixture.replace(f"file:{KEY}", "env:LOCAL_FIXTURE"))
        doctor(file, {"HOME": folder, "PATH": "/usr/bin:/bin", "LOCAL_FIXTURE": "test-only"})
        plist = Path(folder) / "agent.plist"
        plist.write_bytes(plistlib.dumps(agent()))
        subprocess.run(["/usr/bin/plutil", "-lint", str(plist)], check=True)


def new_file(path, data):
    if os.path.lexists(path):
        if safe(path) and path.read_bytes() == data:
            return
        raise Problem("Existing configuration differs. No replacement made.")
    with path.open("xb") as stream:
        stream.write(data)


def runtime_metadata(tunnel_id, runtime_key):
    env = {"HOME": str(HOME), "PATH": "/usr/bin:/bin", "CONTROL_PLANE_API_KEY": runtime_key}
    result = subprocess.run([CLIENT, "admin", "--json", "tunnels", "get", tunnel_id],
                            capture_output=True, env=env, timeout=30)
    if result.returncode:
        raise Problem("Unable to verify Malaysia Personas metadata with this runtime key. Check Tunnels Read and Use.")
    doc = json.loads(result.stdout)
    doc = doc.get("tunnel", doc)
    name = doc.get("name", "")
    if (doc.get("id", doc.get("tunnel_id")) != tunnel_id
            or name.lower().replace(" ", "-") != "malaysia-personas"
            or len(doc.get("organization_ids") or []) > 1 or len(doc.get("workspace_ids") or []) > 1):
        raise Problem("Tunnel identity, name or scope differs. Review in personal Platform settings.")
    print("Malaysia Personas identity verified. Confirm personal-only access before enabling.")


def enable():
    private_dirs()
    running, _ = launched()
    if running:
        profile_id()
        print("Already registered. No duplicate started.", status())
        return
    if os.path.lexists(PLIST) and (not safe(PLIST) or PLIST.read_bytes() != plistlib.dumps(agent())):
        raise Problem("Existing job differs. No replacement made.")
    if safe(PROFILE) and safe(KEY):
        tunnel_id, secret = profile_id(), KEY.read_text().strip()
    else:
        if not sys.stdin.isatty():
            raise Problem("Use a private interactive Terminal for first setup.")
        tunnel_id = input("Dedicated Malaysia Personas tunnel ID: ").strip()
        if not ID.fullmatch(tunnel_id):
            raise Problem("Invalid tunnel ID.")
        secret = getpass.getpass("Dedicated Tunnels Read + Use runtime key (hidden): ").strip()
        if not secret.startswith("sk-") or secret.startswith("sk-admin-") or re.search(r"\s", secret):
            raise Problem("A dedicated non-admin runtime key is required.")
    runtime_metadata(tunnel_id, secret)
    if not sys.stdin.isatty() or input("Personal scope and restricted permissions verified? Type yes: ") != "yes":
        raise Problem("Activation cancelled.")
    new_file(KEY, (secret + "\n").encode())
    new_file(PROFILE, profile(tunnel_id).encode())
    profile_id()
    doctor(PROFILE, {"HOME": str(HOME), "PATH": "/usr/bin:/bin"})
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    new_file(PLIST, plistlib.dumps(agent()))
    result = subprocess.run([LAUNCHCTL, "bootstrap", f"gui/{os.getuid()}", str(PLIST)],
                            capture_output=True, timeout=20)
    if result.returncode and not launched()[0]:
        raise Problem("Could not load this job in the GUI login session.")
    print(wait_ready())


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable", action="store_true", help="Configure a verified account and load this LaunchAgent")
    args = parser.parse_args()
    try:
        verified(full=True)
        preflight()
        if args.enable:
            enable()
        else:
            print("Preflight only. No account, launchd or credential changes.")
    except (Problem, subprocess.SubprocessError, OSError, ValueError) as error:
        sys.exit(str(error) if isinstance(error, Problem) else f"Setup failed ({type(error).__name__}).")
