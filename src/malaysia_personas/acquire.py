"""Explicit local acquisition only. The MCP server never imports this module."""
from datetime import UTC, datetime
import fcntl
import http.client
import json
import os
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .dataset import (DATA, FILES, LICENCE, MANIFEST, REPO, REVISION, SHA, SOURCE,
                      Problem, check_ids, digest, inspect_shard, now, regular_file)


def remote():
    with urlopen(f"https://huggingface.co/api/datasets/{REPO}?blobs=true", timeout=30) as response:
        doc = json.load(response)
    if (doc["id"] != REPO or doc["cardData"]["license"] != "cc-by-4.0"
            or not REVISION.fullmatch(doc["sha"])):
        raise Problem("Review the upstream source, licence or revision.")
    files = {}
    for item in doc["siblings"]:
        name = item["rfilename"]
        if name.endswith(".parquet"):
            if name not in {"data/" + n for n in FILES} or name in files:
                raise Problem("Upstream files changed. Review before acquisition.")
            checksum = (item.get("lfs") or {}).get("sha256")
            if checksum is not None and not SHA.fullmatch(checksum):
                raise Problem("Invalid upstream checksum.")
            if not 0 < item["size"] <= 200_000_000:
                raise Problem("Unexpected upstream size. Review before acquisition.")
            files[name] = {"name": name[5:], "bytes": item["size"], "upstream_sha256": checksum}
    if len(files) != len(FILES):
        raise Problem("Missing upstream files.")
    return doc["sha"], [files["data/" + name] for name in FILES]


def transfer(url, part, size):
    start = part.stat().st_size if part.exists() else 0
    if start == size:
        return
    if start > size:
        raise Problem("Oversized partial file. Inspect it before resuming.")
    req = Request(url, headers={"Accept-Encoding": "identity"})
    if start:
        req.add_header("Range", f"bytes={start}-")
    with urlopen(req, timeout=60) as r:
        if not r.url.startswith("https://"):
            raise Problem("Insecure redirect refused.")
        if r.status == 200:
            start = 0
        elif r.status != 206 or r.headers.get("Content-Range") != f"bytes {start}-{size-1}/{size}":
            raise Problem("Invalid resume response.")
        if int(r.headers.get("Content-Length", size - start)) != size - start:
            raise Problem("Unexpected content length.")
        with part.open("ab" if start else "wb") as out:
            while data := r.read(512 * 1024):
                if out.tell() + len(data) > size:
                    raise Problem("Download exceeds expected length.")
                out.write(data)
            if out.tell() != size:
                raise OSError("Incomplete transfer")


def fetch(revision, entry, previous=None):
    name, size = entry["name"], entry["bytes"]
    path = DATA / name
    expected = entry["upstream_sha256"] or (previous or {}).get("sha256")
    part = DATA / f".{revision}-{name}.partial"
    for p in (path, part):
        if p.is_symlink() or (p.exists() and not regular_file(p)):
            raise Problem("Refusing unsafe download destination.")
    if path.exists():
        if not expected or path.stat().st_size != size or digest(path) != expected:
            raise Problem(f"Existing {name} failed verification. Preserved for review.")
        print("Verified existing", name, flush=True)
        prior = previous or {}
        entry.update(sha256=expected, downloaded_at=prior.get("downloaded_at"))
        if not entry["downloaded_at"]:
            # A previous run can finish a shard before publishing the complete manifest.
            entry["downloaded_at"] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")
            entry["download_time_basis"] = "file modification time, estimated"
        elif "download_time_basis" in prior:
            entry["download_time_basis"] = prior["download_time_basis"]
    else:
        print("Fetching", name, flush=True)
        for attempt in range(4):
            try:
                transfer(f"{SOURCE}/resolve/{revision}/data/{name}", part, size)
                break
            except (OSError, http.client.HTTPException) as exc:
                if attempt == 3:
                    raise Problem(f"Download interrupted ({getattr(exc, 'code', type(exc).__name__)}). Rerun to resume.") from exc
                time.sleep(2**attempt)
        sha = digest(part)
        if expected and sha != expected:
            part.rename(part.with_suffix(f".rejected-{time.time_ns()}"))
            raise Problem("Checksum mismatch. Partial file quarantined. Rerun to retry.")
        entry.update(sha256=sha, downloaded_at=now())
    schema, entry["rows"] = inspect_shard(path if path.exists() else part)
    if not path.exists():
        part.chmod(0o400)
        os.link(part, path)
        part.unlink()
    entry.update(mtime_ns=path.stat().st_mtime_ns, ctime_ns=path.stat().st_ctime_ns)
    return schema


def acquire():
    os.umask(0o077)
    DATA.mkdir(exist_ok=True)
    if DATA.is_symlink() or MANIFEST.is_symlink():
        raise Problem("Unsafe data directory or manifest.")
    lock = os.open(DATA, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        revision, files = remote()
        print("Resolved", revision, sum(f["bytes"] for f in files), "bytes", flush=True)
        old = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
        if old and (old["revision"] != revision or old["source"] != SOURCE):
            raise Problem("Installed revision differs. No automatic replacement.")
        previous = {f["name"]: f for f in old.get("files", [])}
        schema = None
        for f in files:
            observed = fetch(revision, f, previous.get(f["name"]))
            if schema is not None and observed != schema:
                raise Problem("Inconsistent shard schema.")
            schema = observed
        rows = sum(f["rows"] for f in files)
        check_ids([DATA / name for name in FILES], rows)
        doc = dict(source=SOURCE, attribution="NVIDIA Nemotron-Personas-Malaysia",
                   licence=LICENCE, revision=revision, rows=rows, files=files,
                   verified_at=now(), schema=schema)
        with tempfile.NamedTemporaryFile(dir=MANIFEST.parent, mode="w", delete=False) as out:
            json.dump(doc, out, indent=2)
            out.write("\n")
        os.replace(out.name, MANIFEST)
        print("Verified", rows, "records")
    finally:
        os.close(lock)


if __name__ == "__main__":
    try:
        acquire()
    except (Problem, HTTPError, OSError) as error:
        sys.exit(str(error) if isinstance(error, Problem) else f"Acquisition failed ({type(error).__name__}, {getattr(error, 'code', error.errno)}).")
