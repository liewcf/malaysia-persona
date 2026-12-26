from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from malaysia_personas import acquire, dataset
from malaysia_personas.dataset import Problem, connect, verified


class Response(BytesIO):
    url = "https://huggingface.co/fixture"

    def __init__(self, contents, status=200, content_range=""):
        super().__init__(contents)
        self.status = status
        self.headers = {"Content-Range": content_range, "Content-Length": len(contents)}


class DataTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_real_release(self):
        doc, paths = verified(full=True)
        self.assertEqual(len(paths), 3)
        self.assertEqual(sum(f["bytes"] for f in doc["files"]), 299273470)
        self.assertEqual([f["rows"] for f in doc["files"]], [50000] * 3)
        self.assertEqual(len(doc["schema"]), 25)
        for f in doc["files"]:
            self.assertEqual(f["sha256"], f["upstream_sha256"])
        with connect(paths) as db:
            self.assertEqual(db.execute("SELECT count(*), count(DISTINCT uuid), min(age), max(age), "
                                        "count(DISTINCT state), count(DISTINCT district), count(DISTINCT city), "
                                        "count(DISTINCT postcode) FROM people").fetchone(),
                             (150000, 150000, 20, 95, 16, 144, 1556, 1948))
            for field in doc["schema"]:
                missing = db.execute(f'SELECT count(*) FROM people WHERE "{field}" IS NULL '
                                     f"OR trim(\"{field}\"::varchar) = ''").fetchone()[0]
                self.assertEqual(missing, 0, field)
            duplicate = db.execute("SELECT count(*)-count(DISTINCT sha256(to_json(t))) "
                                   "FROM (SELECT * EXCLUDE(uuid) FROM people) t").fetchone()[0]
            self.assertEqual(duplicate, 0)

    def test_resume_and_restart(self):
        part = self.tmp / "fixture"
        url = Response.url
        interrupted = Response(b"abc")
        interrupted.headers["Content-Length"] = 6
        with patch.object(acquire, "urlopen", return_value=interrupted):
            with self.assertRaises(OSError):
                acquire.transfer(url, part, 6)
        with patch.object(acquire, "urlopen", return_value=Response(b"def", 206, "bytes 3-5/6")) as get:
            acquire.transfer(url, part, 6)
            self.assertEqual(get.call_args.args[0].get_header("Range"), "bytes=3-")
        self.assertEqual(part.read_bytes(), b"abcdef")
        part.write_bytes(b"abc")
        with patch.object(acquire, "urlopen", return_value=Response(b"def", 206, "bytes 1-3/6")):
            with self.assertRaises(Problem):
                acquire.transfer(url, part, 6)
        self.assertEqual(part.read_bytes(), b"abc")
        with patch.object(acquire, "urlopen", return_value=Response(b"uvwxyz")):
            acquire.transfer(url, part, 6)
        self.assertEqual(part.read_bytes(), b"uvwxyz")

    def test_wrong_hash_and_existing_files(self):
        entry = dict(name="fixture", bytes=3, upstream_sha256=sha256(b"abc").hexdigest())
        target = self.tmp / "fixture"
        with patch.object(acquire, "DATA", self.tmp), patch.object(acquire, "urlopen", return_value=Response(b"bad")):
            with self.assertRaises(Problem):
                acquire.fetch("a" * 40, entry)
            self.assertFalse(target.exists())
            target.write_bytes(b"bad")
            with self.assertRaises(Problem):
                acquire.fetch("a" * 40, entry)
            self.assertEqual(target.read_bytes(), b"bad")
        target.write_bytes(b"abc")
        with patch.object(acquire, "DATA", self.tmp), patch.object(acquire, "urlopen") as get, \
                patch.object(acquire, "inspect_shard", return_value=({"uuid": "VARCHAR"}, 1)):
            acquire.fetch("a" * 40, entry)
            get.assert_not_called()
            self.assertIsNotNone(entry["downloaded_at"])
            self.assertIn("estimated", entry["download_time_basis"])
            rerun = {k: entry[k] for k in ("name", "bytes", "upstream_sha256")}
            acquire.fetch("a" * 40, rerun, entry)
            self.assertEqual(rerun, entry)
            get.assert_not_called()

    def test_manifest_corruption_paths_and_stat_changes(self):
        doc, _ = verified()
        manifest = self.tmp / "manifest.json"
        with patch.object(dataset, "MANIFEST", manifest):
            for k, bad in [("name", "../other.parquet"), ("sha256", "e" * 64), ("mtime_ns", 0)]:
                changed = json.loads(json.dumps(doc))
                changed["files"][0][k] = bad
                manifest.write_text(json.dumps(changed))
                with self.assertRaises(Problem):
                    verified()
            manifest.write_text(json.dumps(doc))
            with patch.object(dataset, "DATA", self.tmp):
                linked = self.tmp / doc["files"][0]["name"]
                linked.symlink_to(manifest)
                with self.assertRaises(Problem):
                    verified()

    def test_duplicate_uuid_fixture(self):
        file = self.tmp / "duplicate.parquet"
        with connect() as db:
            db.execute("COPY (SELECT repeat('a',32) AS uuid FROM range(2)) TO ? (FORMAT PARQUET)", [str(file)])
        with self.assertRaises(Problem):
            dataset.inspect_shard(file)
