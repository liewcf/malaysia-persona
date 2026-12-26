"""The dedicated LaunchAgent's lifecycle. No shared service names or generic commands."""
from datetime import UTC, datetime
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import time
from urllib.request import ProxyHandler, build_opener

from .dataset import ROOT, Problem, now, regular_file
from .models import TOOLS

LABEL = "local.malaysia-personas.tunnel"
TARGET = f"gui/{os.getuid()}/{LABEL}"
HOME = Path.home()
STATE = HOME / ".local/state/malaysia-personas"
CONFIG = HOME / ".config/malaysia-personas"
PROFILE = CONFIG / "tunnel.yaml"
KEY = CONFIG / "runtime.key"
PLIST = HOME / "Library/LaunchAgents" / (LABEL + ".plist")
HEALTH = STATE / "health.url"
LOG = STATE / "events.jsonl"
CLIENT = "/opt/homebrew/bin/tunnel-client"
LAUNCHCTL = "/bin/launchctl"
LOCAL = build_opener(ProxyHandler({}))
ID = re.compile("tunnel_[a-f0-9]{32}")


def safe(path):
    return regular_file(path) and path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0


def private_dirs():
    for folder in (CONFIG, STATE):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
            raise Problem("Unsafe permissions on Malaysia Personas state or config.")


def profile(tunnel_id):
    if not ID.fullmatch(tunnel_id):
        raise Problem("Invalid tunnel identifier.")
    text = (ROOT / "config/tunnel.yaml.in").read_text()
    return (text.replace("@TUNNEL@", tunnel_id).replace("@KEY@", str(KEY))
            .replace("@HEALTH@", str(HEALTH)).replace("@MCP@", str(ROOT / ".venv/bin/personas-mcp")))


def profile_id():
    if not safe(PROFILE) or not safe(KEY):
        raise Problem("Missing or insecure private tunnel files.")
    match = re.search(r'tunnel_id: "(tunnel_[0-9a-f]{32})"', PROFILE.read_text())
    if not match or PROFILE.read_text() != profile(match[1]):
        raise Problem("Unexpected private tunnel configuration. Review locally.")
    return match[1]


def agent():
    return {"Label": LABEL, "ProgramArguments": [str(ROOT / ".venv/bin/python"), "-I", "-m",
                                                 "malaysia_personas.service"],
            "WorkingDirectory": str(STATE), "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 30,
            "Umask": 0o077, "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null"}


def event(kind, **details):
    private_dirs()
    if os.path.lexists(LOG) and not safe(LOG):
        raise Problem("Unsafe event log.")
    with open(LOG, "a+", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW, 0o600)) as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        out.seek(0)
        lines = out.readlines()[-99:]
        out.seek(0)
        out.truncate()
        out.writelines(lines)
        out.write(json.dumps({"at": now(), "event": kind, **details}) + "\n")


def launch():
    """Replace this short-lived bootstrap with the client. Retain an exclusive lock across exec."""
    os.umask(0o077)
    private_dirs()
    profile_id()
    lock = os.open(STATE / "running.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.set_inheritable(lock, True)
    if os.path.lexists(HEALTH):
        if not safe(HEALTH):
            raise Problem("Unsafe health URL file.")
        HEALTH.unlink()
    event("launch")
    os.execve(CLIENT, [CLIENT, "run", "--profile-file", str(PROFILE),
                       "--mcp.stdio-send-initialized-notification", "--control-plane.max-inflight", "3"],
              {"HOME": str(HOME), "PATH": "/usr/bin:/bin:/opt/homebrew/bin", "LANG": "en_US.UTF-8"})


def launched():
    result = subprocess.run([LAUNCHCTL, "print", TARGET], capture_output=True, text=True, timeout=6)
    if result.returncode:
        return False, None
    if str(PLIST) not in result.stdout or "malaysia_personas.service" not in result.stdout:
        raise Problem("LaunchAgent label belongs to an unexpected configuration.")
    match = re.search(r"(?m)^\s*pid = (\d+)", result.stdout)
    return True, int(match[1]) if match else None


def activity(components):
    """Report only observed counts and flags. Health checks never invoke MCP."""
    mcp = components.get("mcp", {}).get("details", {})
    listing = mcp.get("tools_list") or {}
    names = listing.get("tool_names") or []
    complete = listing.get("ok") and listing.get("complete") and not listing.get("limited")
    exact = sorted(names) == sorted(TOOLS) if complete else None
    return dict(mcp_initialized=(mcp.get("initialize") or {}).get("ok") is True,
                tools_observed=len(names), toolset_matches=exact,
                requests_received=components.get("queue", {}).get("details", {}).get("enqueued"),
                responses_delivered=components.get("response-delivery", {}).get("details", {}).get("accepted"))


def probe(base):
    if not re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}", base):
        raise Problem("Invalid local health listener.")
    with LOCAL.open(base + "/healthz", timeout=2) as alive:
        live = alive.status == 200
    with LOCAL.open(base + "/health?details=true", timeout=2) as reply:
        health = json.load(reply)
    ctrl = health["components"]["control-plane"]["details"]
    last = ctrl.get("last_success")
    last_error = ctrl.get("last_error")
    if not isinstance(last_error, str) or not re.fullmatch(r"[0-9T:.+Z-]{19,35}", last_error):
        last_error = None
    failures = ctrl.get("consecutive_failures")
    recent = bool(last) and 0 <= (datetime.now(UTC) - datetime.fromisoformat(last)).total_seconds() < 100
    try:
        with LOCAL.open(base + "/readyz", timeout=2) as ready:
            ok = ready.status == 200
    except OSError:
        ok = False
    return dict(healthy=live, ready=ok, polling=recent and failures == 0, last_poll=last,
                last_poll_error=last_error, failures=failures,
                **activity(health["components"]))


def status():
    loaded, pid = launched()
    result = dict(label=LABEL, configured=safe(PROFILE) and safe(KEY), loaded=loaded, pid=pid,
                  healthy=False, ready=False, polling=False)
    if pid and safe(HEALTH):
        try:
            result.update(probe(HEALTH.read_text().strip().rstrip("/")))
        except (OSError, KeyError, TypeError, ValueError):
            pass
    return result


def wait_ready(old_pid=None):
    for _ in range(70):
        state = status()
        if state["healthy"] and state["ready"] and state["polling"] and state["pid"] != old_pid:
            event("ready", pid=state["pid"])
            return state
        time.sleep(1)
    event("readiness_timeout")
    raise Problem("Tunnel not ready after 70 seconds. Inspect service status and dedicated credentials.")


def service(action):
    if action == "logs":
        return {"events": [json.loads(line) for line in LOG.read_text().splitlines()[-25:]] if safe(LOG) else []}
    info = status()
    if action == "status":
        if info["configured"]:
            event("probe", healthy=info["healthy"], ready=info["ready"], polling=info["polling"])
        return info
    if action != "restart" or not info["loaded"] or not safe(PLIST) or plistlib.loads(PLIST.read_bytes()) != agent():
        raise Problem("Dedicated LaunchAgent is not installed or does not match. No action taken.")
    profile_id()
    event("restart_requested")
    if subprocess.run([LAUNCHCTL, "kickstart", "-k", TARGET], capture_output=True, timeout=15).returncode:
        raise Problem("Dedicated LaunchAgent restart failed.")
    return wait_ready(info["pid"])


if __name__ == "__main__":
    launch()
