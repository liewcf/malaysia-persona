"""Exercise the installed client in a fresh ephemeral, read-only Codex thread, without inference."""
import argparse
from collections import Counter
import hashlib
import json
import os
import runpy
import shutil
import signal
import subprocess
import tempfile
import time

from malaysia_personas.dataset import ROOT, connect, now, verified
from malaysia_personas.models import TOOLS
from malaysia_personas.query import execute
from malaysia_personas.service import status

NAME = "malaysia_personas"
HERE = str(ROOT)


def verify_delivery(before, count=1):
    # The control plane can return the result before the client records its acknowledgement.
    deadline = time.monotonic() + 4
    while True:
        after = status()
        assert after["pid"] == before["pid"] and after["toolset_matches"]
        if all(after[key] - before[key] >= count for key in ("requests_received", "responses_delivered")):
            return after
        if time.monotonic() >= deadline:
            raise AssertionError("Did not observe matching tunnel requests and deliveries")
        time.sleep(0.1)


def collect_ids(call, revision, filters, target, *, excluded=(), seed=None):
    """Exercise the skill's UUID-first sampling or stable search pagination."""
    excluded = set(excluded)
    seen = excluded.copy()
    ids = []
    offset = repeats = removed = 0
    while len(ids) < target:
        args = dict(fields=["uuid"], filters=filters, count=min(50, target - len(ids)))
        if seed is None:
            data = call("search_personas", dict(args, offset=offset))
        else:
            data = call("create_panel", dict(args, method="random", seed=seed))
            seed += 1
        assert data["revision"] == revision
        rows = data["profiles"]
        assert all(set(row) == {"uuid"} for row in rows)
        batch = [row["uuid"] for row in rows]
        assert len(batch) <= args["count"] and data.get("ids", batch) == batch
        before = len(ids)
        for uid in batch:
            if uid in excluded:
                removed += 1
            elif uid in seen:
                repeats += 1
            else:
                seen.add(uid)
                ids.append(uid)
        if not batch or len(ids) == target:
            break
        if seed is None:
            next_offset = data.get("next_offset")
            if next_offset is None or next_offset <= offset:
                break
            offset = next_offset
        elif data["shortfall"] or len(ids) == before:
            break
    return ids, repeats, removed


def check_large_panel(call):
    info = call("dataset_info", {})
    revision = info["revision"]
    states = ["Selangor", "WP Kuala Lumpur"]
    options = call("list_filters", {})
    assert options["revision"] == revision
    assert set(states) <= set(options["categories"]["state"])
    filters = dict(state=states, labour_status="Bekerja", age_min=30, age_max=45)
    original = call("create_panel", dict(count=10, seed=42, method="diverse", by="state",
                                         secondary="occupation", filters=filters, fields=["uuid"]))
    assert original["revision"] == revision and len(set(original["ids"])) == 10
    ids, repeats, removed = collect_ids(call, revision, filters, 500, excluded=original["ids"], seed=42)
    assert len(ids) == len(set(ids)) == 500 and set(ids).isdisjoint(original["ids"])
    fields = ["age", "state", "labour_status", "occupation", "professional_persona", "skills_and_expertise_list"]
    counts = Counter()
    for start in range(0, len(ids), 25):
        batch = ids[start:start + 25]
        data = call("get_panel", dict(ids=batch, revision=revision, fields=fields))
        assert data["revision"] == revision and data["ids"] == batch
        assert [p["uuid"] for p in data["profiles"]] == batch
        for p in data["profiles"]:
            assert p["state"] in states and p["labour_status"] == "Bekerja" and 30 <= p["age"] <= 45
            assert set(fields) <= p.keys()
            counts[p["state"]] += 1
    doc, paths = verified()
    assert doc["revision"] == revision
    with connect(paths) as db:
        unique_content = db.execute("""
            SELECT count(*) FROM (SELECT DISTINCT * EXCLUDE (uuid)
            FROM people WHERE uuid IN (SELECT unnest(?)))""", [ids]).fetchone()[0]
    assert unique_content == 500 and sum(counts.values()) == 500
    return dict(verified_at=now(), revision=revision, attribution=info["attribution"], filters=filters,
                method="random", first_seed=42, excluded_ids=original["ids"], excluded_hits=removed,
                repeats_removed=repeats, unique_ids=len(set(ids)), unique_content=unique_content,
                states=counts, ordered_ids_sha256=hashlib.sha256("\n".join(ids).encode()).hexdigest(), ids=ids)


def check_reuse(call):
    """Replay the exact two web panels locally, then request one new field through Codex."""
    runtime = ROOT / ".runtime"
    helper = runpy.run_path(ROOT / "skills/malaysia-personas/scripts/panel_reuse.py")
    ref = json.loads((runtime / "panel-500-codex_apps.json").read_text())
    web = json.loads((runtime / "malaysia-panel-500-web-verified.json").read_text())
    audit = json.loads((runtime / "panel-reuse-verification.json").read_text())["local_replay"]
    doc, _ = verified()
    revision = doc["revision"]
    assert revision == ref["revision"] == web["revision"] == audit["revision"]
    groups = {
        "original": dict(ids=ref["excluded_ids"], count=10, ordered_ids_sha256=audit["original_digest"],
                         method="diverse", by="state", secondary="occupation", seed=42),
        "comparison": dict(ids=ref["ids"], count=500, ordered_ids_sha256=audit["large_digest"],
                           method="random", seeds=list(range(42, 53)), excludes="original"),
    }
    original = helper["checked_ids"](groups["original"])
    large = helper["checked_ids"](groups["comparison"])
    assert large == web["ids"] and set(large).isdisjoint(original)
    all_ids = large + original
    fields = ["age", "state", "labour_status", "occupation", "professional_persona", "skills_and_expertise"]

    # Simulate retained tool results from the same Parquet revision without sending profiles again.
    evidence = helper["Evidence"](revision)
    prior = evidence.missing(all_ids, fields)
    assert [len(q["ids"]) for q in prior] == [25] * 20 + [10]
    for request in prior:
        evidence.remember(request, execute("get_panel", request))
    assert list(evidence.rows) == all_ids
    assert not evidence.missing(all_ids, ["occupation", "professional_persona", "skills_and_expertise"])
    assert not evidence.missing(all_ids, fields)

    # A new question asks for education only for the original ten.
    requested = ["state", "occupation", "education_level"]
    missing = evidence.missing(original, requested)
    assert missing == [dict(ids=original, revision=revision, fields=["education_level"])]
    for request in missing:
        evidence.remember(request, call("get_panel", request))
    assert not evidence.missing(original, requested) and not evidence.missing(large, fields)
    for name, group in groups.items():
        rows = [evidence.rows[uid] for uid in group["ids"]]
        assert all(30 <= row["age"] <= 45 and row["labour_status"] == "Bekerja" for row in rows)
        dimensions = ["state", "occupation"] + (["education_level"] if name == "original" else [])
        counts = {field: Counter(row[field] for row in rows) for field in dimensions}
        counts["age"] = Counter(str(row["age"]) for row in rows)
        assert all(None not in c and c.total() == group["count"] for c in counts.values())
        group["summary"] = dict(denominator=len(rows), counts=counts, fields_examined=sorted(rows[0].keys()))
        # Keep both summaries ahead of the long ID list in limited chat previews.
        group["ids"] = group.pop("ids")
    assert groups["comparison"]["summary"]["counts"]["state"] == ref["states"]
    assert groups["original"]["summary"]["counts"]["state"] == {"Selangor": 5, "WP Kuala Lumpur": 5}
    return dict(revision=revision, attribution=ref["attribution"], source=doc["source"],
                licence=doc["licence"], filters=ref["filters"],
                limits="Synthetic membership and aggregates only. No individual values or measured opinions.",
                groups=groups)


def main(hosted=False, panel_500=False, reuse=False):
    runtime = ROOT / ".runtime"
    if panel_500:
        if runtime.is_symlink():
            raise SystemExit("Refusing a linked .runtime directory.")
        runtime.mkdir(mode=0o700, exist_ok=True)
    if hosted and not (runtime / "registration.json").is_file():
        raise SystemExit("Hosted verification needs your own .runtime/registration.json. See docs/chatgpt.md.")
    command = [shutil.which("codex"), "app-server", "--stdio"]
    if hosted:
        command.extend(["-c", f"mcp_servers.{NAME}.enabled=false"])
    client = subprocess.Popen(command,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    def rpc(method, params, number=None):
        message = dict(method=method, params=params)
        if number is not None:
            message["id"] = number
        client.stdin.write(json.dumps(message) + "\n")
        client.stdin.flush()
        if number is None:
            return
        while line := client.stdout.readline():
            obj = json.loads(line)
            if obj.get("id") == number and "method" not in obj:
                if "error" in obj:
                    raise RuntimeError(f"{method} failed ({obj['error'].get('code')})")
                return obj["result"]
        raise RuntimeError("Codex ended prematurely.")

    def timeout(*_):
        raise TimeoutError("No response from Codex.")

    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(300 if panel_500 else 85)
    try:
        rpc("initialize", {"clientInfo": {"name": "personas_check", "version": "1.0.0"},
                           "capabilities": {"experimentalApi": True}}, 1)
        rpc("initialized", {})
        start = rpc("thread/start", {"cwd": HERE, "ephemeral": True, "sandbox": "read-only",
                                     "approvalPolicy": "never"}, 2)
        thread = start["thread"]["id"]
        servers = rpc("mcpServerStatus/list", {"threadId": thread, "limit": 100}, 3)
        assert not servers.get("nextCursor"), "Incomplete server inventory"
        by_name = {s["name"]: s["tools"] for s in servers["data"]}
        server = "codex_apps" if hosted else NAME
        tools = by_name[server]
        if hosted:
            assert not by_name.get(NAME), "Local fallback is active"
            receipt = json.loads((runtime / "registration.json").read_text())
            ref = {"remoteMarketplaceName": "created-by-me-remote"}
            plugin = rpc("plugin/read", dict(ref, pluginName=receipt["plugin_id"]), 7)["plugin"]
            assert plugin["summary"]["installed"] and plugin["summary"]["enabled"]
            assert plugin["summary"]["version"] == receipt["version"]
            assert [a["id"] for a in plugin["apps"]] == [receipt["app_id"]]
            skill = rpc("plugin/skill/read", dict(ref, remotePluginId=receipt["plugin_id"],
                                                  skillName="malaysia-personas"), 8)
            assert skill["contents"] == (ROOT / "skills/malaysia-personas/SKILL.md").read_text()
            tools = {k: t for k, t in tools.items()
                     if (t.get("_meta") or {}).get("connector_id") == receipt["app_id"]}
        names = {k.split(".")[-1]: k for k in tools}
        assert len(tools) == len(TOOLS) and set(names) == set(TOOLS)
        assert all(t["annotations"]["readOnlyHint"] for t in tools.values())
        print("Discovered", len(tools), "read-only tools via", server)
        calls = Counter()
        if hosted:
            before = status()

        def call(tool, args):
            calls[tool] += 1
            request = dict(threadId=thread, server=server, tool=names[tool], arguments=args)
            result = rpc("mcpServer/tool/call", request, 10 + calls.total())
            assert not result.get("isError"), f"{tool} failed on call {calls.total()}"
            data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            expected = json.loads(json.dumps(execute(tool, args)))
            assert data == expected, f"{tool} result differs from local query"
            return data

        if reuse:
            evidence = check_reuse(call)
            assert calls == {"get_panel": 1}
            print("Exact 500 + 10. Covered fields 0 calls. New education field for 10 only 1 call. Repeat 0 calls.")
        elif panel_500:
            evidence = check_large_panel(call)
        else:
            info = call("dataset_info", {})
            print("dataset_info", info["revision"], info["records"])
            panel = call("create_panel", {"count": 20, "seed": 42, "fields": ["uuid"]})
            print("create_panel", panel["revision"], len(panel["ids"]))
        skills = rpc("skills/list", {"cwds": [HERE], "forceReload": True}, 6)
        found = [s for entry in skills["data"] for s in entry["skills"] if s["name"] == "malaysia-personas"]
        assert found and found[0]["enabled"], "Skill not enabled"
        print("Skill enabled and ordered IDs match local query.")
        if hosted:
            after = verify_delivery(before, calls.total())
            print("Live tunnel calls with local MCP disabled", calls.total())
        if reuse:
            out = runtime / "malaysia-panel-500-plus-10.json"
            if out.exists():
                assert json.loads(out.read_text()) == evidence, "Existing evidence differs. Preserve and inspect it."
            else:
                with open(out, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
                    json.dump(evidence, f, ensure_ascii=False, separators=(",", ":"))
                    f.write("\n")
            print("Checked private group summaries and ordered IDs", out)
        elif panel_500:
            evidence.update(server=server, calls=calls)
            if hosted:
                evidence.update(plugin_version=receipt["version"], requests_before=before["requests_received"],
                                requests_after=after["requests_received"], delivered_before=before["responses_delivered"],
                                delivered_after=after["responses_delivered"])
            out = runtime / f"panel-500-{server}.json"
            with tempfile.NamedTemporaryFile(mode="w", dir=out.parent, delete=False) as f:
                json.dump(evidence, f, indent=2)
                f.write("\n")
            os.replace(f.name, out)
            print("500 distinct UUIDs and profiles. Original panel excluded.", dict(calls), out)
    finally:
        signal.alarm(0)
        client.stdin.close()
        try:
            client.wait(timeout=8)
        except subprocess.TimeoutExpired:
            client.terminate()
            client.wait(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hosted", action="store_true", help="Test the private app through the live tunnel.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--panel-500", action="store_true", help="Verify the large-panel workflow and save IDs privately.")
    mode.add_argument("--reuse", action="store_true", help="Reuse verified panels. Fetch one new field for the original ten.")
    main(**vars(parser.parse_args()))
