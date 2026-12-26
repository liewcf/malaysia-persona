import csv
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from malaysia_personas import local, panels
from malaysia_personas.dataset import ROOT, Problem, connect, verified
from malaysia_personas.models import COLUMNS
from malaysia_personas.query import ALIASES, execute


class QueryTests(unittest.TestCase):
    def test_aliases(self):
        for field, aliases in ALIASES.items():
            values = execute("list_filters", {"field": field})["values"]
            self.assertFalse(set(aliases.values()) - set(values), field)
        r = execute("search_personas", {"filters": {"state": ["sELAngOR", "Kl"], "age_min": 30, "age_max": 45,
                                                     "labour_status": "Employed"}})
        self.assertEqual(len(r["profiles"]), 10)
        for p in r["profiles"]:
            self.assertIn(p["state"], ["Selangor", "WP Kuala Lumpur"])
            self.assertEqual(p["labour_status"], "Bekerja")
            self.assertTrue(30 <= p["age"] <= 45)

    def test_statistics(self):
        args = {"group_a": {"state": "Selangor"}, "group_b": {"state": ["Selangor", "KL"]}}
        comp = execute("compare_groups", args)
        self.assertEqual(comp["overlap"], 32427)
        self.assertEqual(comp["group_b"]["denominator"], 42069)
        for name in ("group_a", "group_b"):
            group = comp[name]
            self.assertEqual(sum(x["count"] for x in group["distribution"]), group["denominator"])
            self.assertAlmostEqual(sum(x["percent"] for x in group["distribution"]), 100, places=2)
        empty = execute("get_statistics", {"filters": {"age_max": 19}})
        self.assertEqual(empty["denominator"], 0)
        self.assertTrue(all(r == {"value": r["value"], "count": 0, "percent": None} for r in empty["distribution"]))

    def test_keyword_unicode_postcode_and_bounds(self):
        doc, paths = verified()
        with connect(paths) as db:
            uuid, story = db.execute("SELECT uuid, persona FROM people WHERE strlen(persona)>length(persona) LIMIT 1").fetchone()
        record = execute("get_persona", {"uuid": uuid, "full": True})["profile"]
        self.assertEqual(set(record), set(COLUMNS))
        self.assertEqual(record["persona"], story)
        r = execute("search_personas", {"filters": {"postcode": "01000"}, "fields": ["postcode"]})
        self.assertTrue(r["profiles"])
        self.assertTrue(all(p["postcode"] == "01000" for p in r["profiles"]))
        r = execute("search_personas", {"filters": {"keyword": "KoMpUtEr"}, "count": 1})
        match = execute("get_persona", {"uuid": r["profiles"][0]["uuid"], "full": True})["profile"]
        self.assertIn("komputer", json.dumps(match).lower())
        r = execute("search_personas", {"filters": {"keyword": "%' OR 1=1 --"}})
        self.assertEqual(r["profiles"], [])
        for age in [20, 95]:
            r = execute("search_personas", {"filters": {"age_min": age, "age_max": age}})
            self.assertTrue(r["profiles"] and all(p["age"] == age for p in r["profiles"]))

    def test_paging(self):
        def page(i):
            return execute("search_personas", {"offset": i, "fields": ["age"]})
        one, two = page(0), page(10)
        self.assertEqual(one["next_offset"], 10)
        self.assertEqual(one, page(0))
        self.assertLess(one["profiles"][-1]["uuid"], two["profiles"][0]["uuid"])
        self.assertFalse(page(150000)["profiles"])
        self.assertEqual(execute("list_filters", {"field": "city", "limit": 7})["next_offset"], 7)

    def test_sampling(self):
        for method in ["random", "stratified", "diverse"]:
            args = {"method": method, "seed": 42, "count": 20, "fields": ["uuid"]}
            one = execute("create_panel", args)
            self.assertEqual(one["ids"], execute("create_panel", args)["ids"])
            self.assertEqual(len(set(one["ids"])), 20)
            self.assertNotEqual(one["ids"], execute("create_panel", {**args, "seed": 43})["ids"])
            cli = subprocess.check_output([str(ROOT / ".venv/bin/personas"), "panel", "--method", method,
                                           "--seed", "42", "--count", "20", "--fields", "uuid", "--json"],
                                          cwd=tempfile.gettempdir())
            self.assertEqual(one["ids"], json.loads(cli)["ids"])
        r = execute("sample_personas", {"count": 50, "filters": {"state": "Labuan", "age_min": 85}})
        self.assertLess(r["actual"], 50)
        self.assertEqual(50, r["shortfall"] + r["actual"])
        self.assertIn("seed", r["selection"])
        small = execute("create_panel", {"filters": {"state": ["Labuan", "Sabah"], "age_min": 85},
                                          "method": "stratified", "count": 30})
        self.assertEqual(len(small["ids"]), len(set(small["ids"])))
        self.assertEqual(len(small["ids"]) + small["shortfall"], 30)
        for name in panels.PRESETS:
            self.assertTrue(execute("get_panel", {"name": name})["profiles"], name)

    def test_local_only_writes_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(panels, "PANEL_DIR", Path(tmp) / "panels"), \
                patch.object(local, "ROOT", Path(tmp)):
            result = execute("create_panel", {"seed": 0, "count": 2})
            self.assertFalse(panels.PANEL_DIR.exists())
            local.save_panel("test", result)
            self.assertFalse(any(p["name"] == "test" for p in execute("list_panels", {})["panels"]))
            self.assertNotIn("profiles", json.loads(panels.location("test").read_text()))
            with self.assertRaises(Problem):
                execute("get_panel", {"name": "test"})
            self.assertEqual(execute("get_panel", {"name": "test"}, local=True)["ids"], result["ids"])
            local.manage("expose", "test")
            self.assertEqual(execute("get_panel", {"name": "test"})["profiles"], result["profiles"])
            local.manage("hide", "test")
            local.manage("remove", "test")
            linked = panels.location("link")
            linked.symlink_to(ROOT / "manifest.json")
            with self.assertRaises(Problem):
                execute("get_panel", {"name": "link"})
            for fmt in ("json", "csv"):
                path = Path(local.export(result, fmt)["file"])
                with path.open() as file:
                    rows = list(csv.DictReader(file)) if fmt == "csv" else json.load(file)["profiles"]
                self.assertEqual(rows[0]["excerpt"], result["profiles"][0]["excerpt"])
                self.assertIn("NVIDIA", path.read_text())

    def test_bad_inputs(self):
        invalid = [
            ("search_personas", {"filters": {"state": "Selangor' OR 1=1 --"}}),
            ("search_personas", {"filters": {"income": "low"}}),
            ("sample_personas", {"filters": {"age_min": 65, "age_max": 18}}),
            ("sample_personas", {"filters": {"age_min": True}}),
            ("sample_personas", {"fields": ["* from read_csv('/etc/passwd')"]}),
            ("sample_personas", {"fields": []}), ("search_personas", {"offset": -1}),
            ("create_panel", {"by": "state"}), ("get_panel", {"name": "../etc"}),
            ("get_persona", {"uuid": "f"*32}), ("get_panel", {"ids": ["a"*32], "revision": "c"*40}),
            ("get_panel", {"ids": ["a"*32]*2, "revision": verified()[0]["revision"]}),
            ("get_statistics", {"dimension": "uuid"}), ("export", {}), ("sql", {})]
        for tool, args in invalid:
            with self.subTest(tool=tool), self.assertRaises(Problem):
                execute(tool, args)
