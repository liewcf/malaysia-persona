"""Local dataset paths, integrity checks and bounded in-memory connections."""
from datetime import UTC, datetime
from hashlib import file_digest
import json
from pathlib import Path
import re

import duckdb

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
MANIFEST = ROOT / "manifest.json"
REPO = "nvidia/Nemotron-Personas-Malaysia"
SOURCE = f"https://huggingface.co/datasets/{REPO}"
LICENCE = "https://creativecommons.org/licenses/by/4.0/"
FILES = [f"train-{i:05d}-of-00003.parquet" for i in range(3)]
REVISION = re.compile(r"[a-f0-9]{40}")
SHA = re.compile(r"[a-f0-9]{64}")


class Problem(ValueError):
    """Safe user-facing error without raw database or filesystem details."""


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def connect(paths=()):
    db = duckdb.connect(":memory:", config={
        "threads": 1, "async_threads": 1, "memory_limit": "384MiB",
        "max_temp_directory_size": "0B", "autoload_known_extensions": False,
        "autoinstall_known_extensions": False,
    })
    try:
        db.execute("SET enable_progress_bar=false")
        # A full-text miss otherwise prefetches all twelve narrative columns at once.
        db.execute("SET disable_parquet_prefetching=true")
        db.execute("SET enable_external_file_cache=false")
        if paths:
            db.execute("SET VARIABLE shards = ?", [[str(p) for p in paths]])
            db.execute("CREATE TEMP VIEW people AS SELECT * FROM read_parquet(getvariable('shards'))")
        return db
    except BaseException:
        db.close()
        raise


def inspect_shard(path):
    with connect([path]) as db:
        schema = {row[0]: row[1] for row in db.execute("DESCRIBE people").fetchall()}
        count, distinct = db.execute("SELECT count(*), count(DISTINCT uuid) FROM people").fetchone()
        if not count or distinct != count:
            raise Problem("Invalid or duplicate identifiers in shard.")
        return schema, count


def check_ids(paths, rows):
    with connect(paths) as db:
        n, ids, valid = db.execute(
            "SELECT count(*), count(DISTINCT uuid), "
            "count(*) FILTER (WHERE regexp_full_match(uuid,'[a-f0-9]{32}')) FROM people"
        ).fetchone()
    if n != rows or n != ids or n != valid:
        raise Problem("Dataset count or UUID integrity failure.")


def regular_file(path):
    return path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1


def verified(full=False):
    """Fast stat guard for normal reads. Full verification recomputes all hashes."""
    if DATA.is_symlink() or not regular_file(MANIFEST):
        raise Problem("Missing or unsafe dataset. Run the local acquisition script.")
    try:
        doc = json.loads(MANIFEST.read_text())
        if (doc["source"] != SOURCE or not REVISION.fullmatch(doc["revision"])
                or [f["name"] for f in doc["files"]] != FILES
                or doc["licence"] != LICENCE or not doc["verified_at"]):
            raise Problem("Unexpected manifest or source.")
        paths = []
        for entry in doc["files"]:
            path = DATA / entry["name"]
            if not regular_file(path) or path.stat().st_size != entry["bytes"]:
                raise Problem("Missing, linked or resized dataset shard.")
            checksum = entry["sha256"]
            if not SHA.fullmatch(checksum) or entry["upstream_sha256"] not in (None, checksum):
                raise Problem("Invalid checksum in manifest.")
            if full and (digest(path) != checksum or inspect_shard(path) != (doc["schema"], entry["rows"])):
                raise Problem("Checksum, schema or row count mismatch.")
            if path.stat().st_mtime_ns != entry["mtime_ns"] or path.stat().st_ctime_ns != entry["ctime_ns"]:
                raise Problem("Dataset file changed. Revalidate with the acquisition script.")
            paths.append(path)
        if doc["rows"] != sum(f["rows"] for f in doc["files"]):
            raise Problem("Inconsistent manifest counts.")
        if full:
            check_ids(paths, doc["rows"])
        return doc, paths
    except (OSError, TypeError, KeyError, json.JSONDecodeError, duckdb.Error) as exc:
        raise Problem("Invalid manifest or unreadable dataset.") from exc
