"""Package the shared research skill with the existing private ChatGPT app."""
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from malaysia_personas.dataset import ROOT, Problem, regular_file
from malaysia_personas.service import STATE, private_dirs, profile_id, status


def package(app_id, archive):
    if not re.fullmatch(r"asdk_app_[a-zA-Z0-9][a-zA-Z0-9_-]*", app_id):
        raise Problem("Expected the connected Malaysia Personas Tools app ID.")
    config = {"apps": {"malaysia-personas-tools": {"id": app_id}}}
    skill = Path("skills/malaysia-personas")
    files = {"plugin.json": ROOT / "config/plugin.json", str(skill / "SKILL.md"): ROOT / skill / "SKILL.md",
             str(skill / "agents/openai.yaml"): ROOT / skill / "agents/openai.yaml",
             str(skill / "scripts/panel_reuse.py"): ROOT / skill / "scripts/panel_reuse.py"}
    if not all(regular_file(p) and p.resolve().is_relative_to(ROOT) for p in files.values()):
        raise Problem("Unsafe plugin material.")
    payload = {k: v.read_bytes() for k, v in files.items()}
    payload[".app.json"] = json.dumps(config, indent=2).encode()
    manifest = json.loads(payload["plugin.json"])
    assert manifest["name"] == "malaysia-personas"
    assert manifest["extensions"]["com.openai"]["apps"] == "./.app.json"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as z:
        for name, data in payload.items():
            z.writestr(name, data)
    with ZipFile(archive) as z:
        assert set(z.namelist()) == set(payload) and z.testzip() is None
        assert all(z.read(k) == v for k, v in payload.items())


if __name__ == "__main__":
    os.umask(0o077)
    private_dirs()
    info = status()
    profile_id()
    if not (info["healthy"] and info["ready"] and info["polling"] and info.get("toolset_matches")):
        raise SystemExit("Verify the ten tools through the live tunnel before packaging.")
    version = json.loads((ROOT / "config/plugin.json").read_text())["version"]
    output = STATE / f"malaysia-personas-{version}.zip"
    package(input("Verified Malaysia Personas Tools app ID: ").strip(), output)
    print("Verified private archive", output)
