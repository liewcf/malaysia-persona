"""Read-only panel resolution. Only the local CLI can create or change a file."""
import json
import re

from .dataset import ROOT, Problem, regular_file
from .models import validate

PANEL_DIR = ROOT / "panels"
SLUG = re.compile("[a-z][a-z0-9-]{0,47}")
PRESETS = {
    "general": ("Covered Malaysian adults, ages 20–95", {}),
    "klang-valley-proxy": ("WP Kuala Lumpur plus Gombak, Klang, Petaling and Ulu Langat districts. Approximation.",
                          {"filters": {"district": ["W. P. Kuala Lumpur", "Gombak", "Klang", "Petaling", "Ulu Langat"]}}),
    "east-malaysia": ("Sabah, Sarawak and WP Labuan, including Labuan explicitly",
                      {"filters": {"state": ["Sabah", "Sarawak", "WP Labuan"]}}),
    "young-workers": ("Employed, ages 20–34", {"filters": {"age_max": 34, "labour_status": "Bekerja"}}),
    "middle-aged-workers": ("Employed, ages 35–54", {"filters": {"age_min": 35, "age_max": 54, "labour_status": "Bekerja"}}),
    "seniors": ("Ages 60 and above", {"filters": {"age_min": 60}}),
    "geographic": ("State and district coverage, deliberately diverse", {"method": "diverse", "count": 20}),
    "education": ("Balanced education categories", {"method": "stratified", "by": "education_level", "count": 16}),
}


def location(name):
    if not SLUG.fullmatch(name) or name in PRESETS or PANEL_DIR.is_symlink():
        raise Problem("Use a unique lowercase panel slug, up to 48 characters.")
    return PANEL_DIR / (name + ".json")


def read(name, local):
    path = location(name)
    if regular_file(path) and path.stat().st_size < 65536:
        try:
            doc = json.loads(path.read_text())
            if doc["name"] == name and (local or doc["exposed"] is True):
                validate("get_panel", {"ids": doc["ids"], "revision": doc["revision"]})
                validate("create_panel", doc["selection"])
                return doc
        except (KeyError, TypeError, ValueError):
            pass
    raise Problem("Panel unavailable. See list_panels.")


def catalog(req, local):
    items = [{"name": key, "kind": "recipe", "description": title}
             for key, (title, _) in PRESETS.items()]
    if not PANEL_DIR.is_symlink():
        for path in sorted(PANEL_DIR.glob("*.json")):
            try:
                doc = read(path.stem, local)
            except Problem:
                continue
            brief = dict(name=path.stem, kind="fixed", count=len(doc["ids"]), revision=doc["revision"])
            if local:
                brief["exposed"] = doc["exposed"]
            items.append(brief)
    end = req.offset + req.limit
    return {"panels": items[req.offset:end], "next_offset": end if end < len(items) else None}
