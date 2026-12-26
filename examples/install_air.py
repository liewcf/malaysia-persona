"""Run with /usr/bin/python3 inside the generated Air bundle on the MacBook Air."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
HOME = Path.home()
MCP = "malaysia_personas"
CONFIG = Path(os.getenv("CODEX_HOME", str(HOME / ".codex"))) / "config.toml"
STATE = HOME / ".config/malaysia-personas"
SKILL = HOME / ".agents/skills/malaysia-personas"


def verify(command, expected):
    client = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def rpc(method, params, i):
        payload = dict(jsonrpc="2.0", method=method, params=params)
        if i:
            payload["id"] = i
        client.stdin.write(json.dumps(payload) + "\n")
        client.stdin.flush()
        if i:
            while True:
                line = client.stdout.readline()
                if not line:
                    sys.exit("SSH ended before MCP responded. Check the authorized Air-to-mini login.")
                msg = json.loads(line)
                if msg.get("id") == i:
                    if "error" in msg:
                        sys.exit("MCP request failed: " + method)
                    return msg["result"]

    def deadline(*args):
        raise TimeoutError("SSH MCP timed out")

    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(45)
    try:
        init = rpc("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                                      clientInfo=dict(name="air-verifier", version="1")), 1)
        if init["serverInfo"]["name"] != "malaysia-personas":
            sys.exit("Unexpected server identity.")
        rpc("notifications/initialized", {}, None)
        tools = rpc("tools/list", {}, 2)["tools"]
        if sorted(t["name"] for t in tools) != expected["tools"] or not all(t["annotations"]["readOnlyHint"] for t in tools):
            sys.exit("Tool list or annotations differ.")
        result = rpc("tools/call", dict(name="dataset_info", arguments={}), 3)["structuredContent"]
        if result["revision"] != expected["revision"] or result["records"] != expected["records"]:
            sys.exit("Dataset changed. Rebuild the bundle on the mini.")
        args = dict(count=20, seed=42, fields=["uuid"])
        panel = rpc("tools/call", dict(name="create_panel", arguments=args), 4)
        data = panel.get("structuredContent") or {}
        ids = data.get("ids") or []
        if (panel.get("isError") or data.get("revision") != result["revision"] or len(ids) != 20
                or hashlib.sha256("\n".join(ids).encode()).hexdigest() != expected["panel_sha256"]):
            sys.exit("Seed-42 panel did not match the mini. Codex configuration unchanged.")
        print("SSH MCP verified", len(tools), "tools,", result["records"], "records,", result["revision"])
        print("All 20 ordered seed-42 UUIDs match the mini.")
    finally:
        signal.alarm(0)
        client.stdin.close()
        try:
            client.wait(timeout=6)
        except subprocess.TimeoutExpired:
            client.terminate()
            client.wait(timeout=3)


def main():
    os.umask(0o077)
    if not shutil.which("codex"):
        sys.exit("Install the Codex CLI on the Air before setup.")
    if any(p.is_symlink() for p in (STATE, SKILL, CONFIG)):
        sys.exit("Existing link at a destination. Review it before proceeding.")
    settings = json.loads((HERE / "target.json").read_text())
    if Path(settings["args"][-1]).exists():
        sys.exit("This installer is for the Air. Do not replace the mini's local configuration.")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = STATE / "known_hosts"
    if os.path.lexists(target):
        if target.is_symlink() or target.read_bytes() != (HERE / "known_hosts").read_bytes():
            sys.exit("Existing host key differs. Verify the mini independently.")
    else:
        with target.open("xb") as out:
            out.write((HERE / "known_hosts").read_bytes())
    verify(["/usr/bin/ssh", *settings["args"]], settings)
    section = (HERE / "codex.toml").read_text().strip()
    old = CONFIG.read_text() if CONFIG.exists() else ""
    found = subprocess.run(["codex", "mcp", "get", MCP], capture_output=True)
    if (found.returncode == 0 or MCP in old) and section not in old:
        sys.exit("Existing MCP entry differs. No overwrite.")
    source = HERE / "malaysia-personas"
    for relative in ["SKILL.md", "agents/openai.yaml", "scripts/panel_reuse.py"]:
        dst = SKILL / relative
        if dst.parent.is_symlink() or dst.is_symlink() or (dst.exists() and dst.read_bytes() != (source / relative).read_bytes()):
            sys.exit("Existing skill differs. No overwrite.")
    if section not in old:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        if old:
            with (STATE / ("config.toml.before-" + str(time.time_ns()))).open("xb") as backup:
                backup.write(CONFIG.read_bytes())
        if CONFIG.exists() and CONFIG.read_text() != old:
            sys.exit("Config changed. Retry.")
        with CONFIG.open("a") as out:
            out.write("\n\n" + section + "\n")
    shutil.copytree(source, SKILL, dirs_exist_ok=True)
    subprocess.run(["codex", "mcp", "get", MCP], check=True)
    print("Start a fresh Codex session and ask Malaysia Personas for dataset_info.")


if __name__ == "__main__":
    main()
