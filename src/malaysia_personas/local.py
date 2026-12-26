"""Local-only export and saved panel management."""
import csv
from datetime import UTC, datetime
import json
import os
import tempfile

from . import panels
from .dataset import LICENCE, ROOT, SOURCE, Problem, regular_file


def save_panel(name, result, exposed=False):
    path = panels.location(name)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    doc = {key: result[key] for key in ("selection", "ids", "method_version", "revision")}
    doc.update(name=name, exposed=exposed)
    with path.open("x") as file:
        json.dump(doc, file, indent=2, ensure_ascii=False)
        file.write("\n")


def manage(action, name):
    doc = panels.read(name, local=True)
    path = panels.location(name)
    if not regular_file(path):
        raise Problem("Unsafe panel path.")
    if action == "remove":
        path.unlink()
    else:
        doc["exposed"] = action == "expose"
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            json.dump(doc, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        os.replace(stream.name, path)
    return {"panel": name, "action": action}


def export(result, fmt):
    folder = ROOT / "exports"
    if folder.is_symlink():
        raise Problem("Unsafe exports directory.")
    folder.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S-%fZ")
    path = folder / f"personas-{stamp}.{fmt}"
    note = dict(attribution="NVIDIA Nemotron-Personas-Malaysia", source=SOURCE, licence=LICENCE,
                revision=result["revision"], transformation="Selected synthetic records. Excerpts are the first 180 characters.")
    if not result["profiles"]:
        raise Problem("No eligible profiles to export.")
    with path.open("x", newline="", encoding="utf-8") as file:
        if fmt == "json":
            json.dump({**note, **result}, file, indent=2, ensure_ascii=False)
            file.write("\n")
        else:
            writer = csv.DictWriter(file, fieldnames=[*result["profiles"][0], *note])
            writer.writeheader()
            for profile in result["profiles"]:
                writer.writerow({**profile, **note})
    return {"file": str(path), "profiles": result["actual"], "selection": result["selection"],
            "revision": result["revision"]}
