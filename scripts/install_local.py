"""Install only Malaysia Personas symlinks and its targeted Codex config table."""
import json
import os
from pathlib import Path
import tempfile
import time
import tomllib

from malaysia_personas.dataset import ROOT, verified
from malaysia_personas.models import TOOLS

HOME = Path.home()
STATE = HOME / ".local/state/malaysia-personas"
CONFIG = HOME / ".codex/config.toml"
SERVER = "malaysia_personas"


def install():
    os.umask(0o077)
    verified()
    links = {HOME / ".local/bin" / name: ROOT / ".venv/bin" / name for name in ("personas", "personas-mcp")}
    skill = HOME / ".agents/skills/malaysia-personas"
    links[skill] = ROOT / "skills/malaysia-personas"
    for dst, src in links.items():
        if not src.exists() or (os.path.lexists(dst) and not (dst.is_symlink() and dst.resolve() == src)):
            raise SystemExit(f"Missing source or conflicting destination for {dst.name}.")
    if CONFIG.is_symlink() or STATE.is_symlink():
        raise SystemExit("Refusing linked config or state path.")
    old = CONFIG.read_bytes() if CONFIG.exists() else b""
    prev = tomllib.loads(old.decode())
    entry = dict(command=str(ROOT / ".venv/bin/personas-mcp"), enabled_tools=list(TOOLS),
                 startup_timeout_sec=20, tool_timeout_sec=25)
    existing = prev.get("mcp_servers", {}).get(SERVER)
    if existing is not None and existing != entry:
        raise SystemExit("Existing Codex entry differs. Review before changing.")
    for dst, src in links.items():
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.is_symlink():
            dst.symlink_to(src)
    if existing is None:
        STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"[mcp_servers.{SERVER}]", *(f"{k} = {json.dumps(v)}" for k, v in entry.items())]
        new = old.rstrip(b"\n") + b"\n\n" + ("\n".join(lines) + "\n").encode()
        prev.setdefault("mcp_servers", {})[SERVER] = entry
        if tomllib.loads(new.decode()) != prev:
            raise SystemExit("Unexpected config change. Cancelled.")
        if old:
            backup = STATE / f"config.toml.before-{time.time_ns()}"
            with backup.open("xb") as copy:
                copy.write(old)
            print("Private pre-install backup", backup)
        with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False) as f:
            f.write(new)
        if (CONFIG.read_bytes() if CONFIG.exists() else b"") != old:
            Path(f.name).unlink()
            raise SystemExit("Config changed during installation. Retry.")
        os.replace(f.name, CONFIG)
    if tomllib.loads(CONFIG.read_text()) != prev:
        raise SystemExit("Config readback failed.")
    print("Verified CLI links, user skill and Codex table. All unrelated settings preserved.")


if __name__ == "__main__":
    install()
