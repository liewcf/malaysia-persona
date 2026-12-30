"""Exercise the MCP handlers and CLI against a private, synthetic checkout."""
import asyncio
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import duckdb
from jsonschema import Draft202012Validator

from malaysia_personas import acquire, cli, dataset, local, panels, query, server, service
from malaysia_personas.models import COLUMNS

REVISION = "a" * 40


def make_dataset():
    dataset.DATA.mkdir()
    expressions = dict.fromkeys(COLUMNS, "'contoh'") | {
        "uuid": "printf('%032x', i)",
        "age": "20 + i",
        "state": "if(i % 2, 'Sabah', 'Sarawak')",
        "district": "printf('Daerah %d', i % 5)",
        "persona": "'Contoh peribadi • teks ujian'",
    }
    columns = ", ".join(f"{value} AS {key}" for key, value in expressions.items())
    files = []
    with dataset.connect() as db:
        for index, name in enumerate(dataset.FILES):
            path = dataset.DATA / name
            db.execute(f"COPY (SELECT {columns} FROM range(?, ?) t(i)) TO ? (FORMAT PARQUET)",
                       [18 * index, 18 * (index + 1), str(path)])
            stat = path.stat()
            checksum = dataset.digest(path)
            schema, rows = dataset.inspect_shard(path)
            files.append(dict(name=name, rows=rows, bytes=stat.st_size, mtime_ns=stat.st_mtime_ns,
                              ctime_ns=stat.st_ctime_ns, sha256=checksum, upstream_sha256=checksum))
    doc = dict(source=dataset.SOURCE, licence=dataset.LICENCE, attribution="NVIDIA (test fixture)",
               revision=REVISION, verified_at="2026-01-01T00:00:00Z", rows=54, schema=schema, files=files)
    dataset.MANIFEST.write_text(json.dumps(doc))


def command(*args):
    previous = os.umask(0o077)
    try:
        with patch("sys.argv", ["personas", *args, "--json"]), redirect_stdout(StringIO()) as output:
            cli.main()
        return json.loads(output.getvalue())
    finally:
        os.umask(previous)


async def call(tool, **args):
    return await server.call_tool(None, server.types.CallToolRequestParams(name=tool, arguments=args))


class SecurityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(dataset, ROOT=self.root, DATA=self.root / "data",
                                         MANIFEST=self.root / "manifest.json"))
        self.enterContext(patch.object(panels, "PANEL_DIR", self.root / "panels"))
        self.enterContext(patch.object(local, "ROOT", self.root))
        self.enterContext(patch.object(cli, "ROOT", self.root))
        make_dataset()

    def snapshot(self):
        return {p.relative_to(self.root): (p.stat().st_ctime_ns, dataset.digest(p) if p.is_file() else None)
                for p in self.root.rglob("*")}

    def test_cli_queries_and_explicit_local_operations(self):
        self.assertEqual(command("info")["records"], 54)
        self.assertEqual(set(command("schema")), set(COLUMNS))
        self.assertTrue(command("verify")["ok"])
        self.assertFalse(command("doctor")["network_checked"])
        self.assertEqual(command("filters", "--field", "state")["values"], ["Sabah", "Sarawak"])
        first = command("search", "--count", "1")["profiles"][0]
        self.assertEqual(command("get", first["uuid"])["profile"], first)
        sample = command("sample", "--seed", "42", "--stratified", "--count", "4")
        self.assertEqual(sample["quotas"], {"Sabah": 2, "Sarawak": 2})
        panel = command("panel", "--seed", "42", "--diverse", "--count", "4")
        self.assertEqual(panel["distinct_pairs"], 4)
        stats = command("stats", "--state", "Sabah")
        self.assertEqual(stats["denominator"], 27)
        groups = command("compare", "--group-a", "{}", "--group-b", '{"state":"Sabah"}', "--dimension", "state")
        self.assertEqual(groups["group_b"]["distribution"], stats["distribution"])
        self.assertEqual(groups["overlap"], 27)
        doc = json.loads(dataset.MANIFEST.read_text())
        with patch.object(acquire, "remote", return_value=("b" * 40, doc["files"])):
            check = command("update", "--check")
        self.assertTrue(check["new_revision"])
        self.assertFalse(check["applied"])
        self.assertEqual(json.loads(dataset.MANIFEST.read_text()), doc)
        with patch.object(service, "service", return_value={"loaded": False}) as control:
            self.assertFalse(command("service", "status")["loaded"])
            control.assert_called_once_with("status")
        export = command("export", "--count", "1", "--seed", "42")
        self.assertEqual(Path(export["file"]).parent, self.root / "exports")
        self.assertEqual(len(json.loads(Path(export["file"]).read_text())["profiles"]), 1)

    async def test_ten_tools_are_read_only_and_offline(self):
        saved = command("panel", "--seed", "42", "--save", "fixture", "--expose", "--fields", "uuid")
        before = self.snapshot()
        sample_inputs = "fields filters count seed method by secondary"
        sample_outputs = "selection method_version actual shortfall profiles"
        # Independent expectations catch a change even if discovery and the implementation agree.
        cases = {
            "dataset_info": ({}, "", "records source licence attribution verified_at synthetic age_range "
                                     "narratives_per_record language dataset_unit"),
            "list_filters": ({"field": "state"}, "field prefix offset limit", "aliases"),
            "search_personas": ({"count": 2}, "fields filters count offset", "filters profiles next_offset"),
            "get_persona": ({"uuid": saved["ids"][0]}, "fields uuid full", "profile"),
            "sample_personas": ({"seed": 42, "method": "stratified"}, sample_inputs, sample_outputs),
            "get_statistics": ({}, "filters dimension", "filters denominator missing distribution dimension"),
            "create_panel": ({"seed": 42, "method": "diverse"}, sample_inputs, sample_outputs + " ids"),
            "get_panel": ({"name": "fixture"}, "fields name ids revision", "ids profiles kind"),
            "list_panels": ({}, "offset limit", "panels next_offset"),
            "compare_groups": ({"group_a": {}, "group_b": {"state": "Sabah"}}, "group_a group_b dimension",
                               "group_a group_b overlap dimension"),
        }
        required = {"get_persona": ["uuid"], "compare_groups": ["group_a", "group_b"]}
        blocked = ["socket.getaddrinfo", "socket.socket.connect", "socket.socket.connect_ex",
                   "socket.socket.sendto", "subprocess.Popen"]
        blocked += ["malaysia_personas." + name for name in (
            "cli.dispatch", "local.save_panel", "local.manage", "local.export",
            "acquire.acquire", "acquire.remote", "service.service", "service.launch")]
        with ExitStack() as stack:
            guards = [stack.enter_context(patch(name, side_effect=AssertionError(name))) for name in blocked]
            tools = (await server.list_tools(None, None)).tools
            self.assertCountEqual([t.name for t in tools], cases)
            for tool in tools:
                with self.subTest(tool=tool.name):
                    args, inputs, outputs = cases[tool.name]
                    self.assertEqual(set(tool.input_schema["properties"]), set(inputs.split()))
                    self.assertCountEqual(tool.input_schema.get("required", []), required.get(tool.name, []))
                    self.assertCountEqual(tool.output_schema["required"], ["revision", *outputs.split()])
                    self.assertIs(tool.annotations.read_only_hint, True)
                    self.assertIs(tool.annotations.destructive_hint, False)
                    self.assertIs(tool.annotations.open_world_hint, False)
                    self.assertIs(tool.annotations.idempotent_hint, True)
                    for schema in (tool.input_schema, tool.output_schema):
                        self.assertIs(schema["additionalProperties"], False)
                        Draft202012Validator.check_schema(schema)
                    Draft202012Validator(tool.input_schema).validate(args)
                    reply = await call(tool.name, **args)
                    self.assertFalse(reply.is_error)
                    Draft202012Validator(tool.output_schema).validate(reply.structured_content)
                    self.assertEqual(reply.structured_content["revision"], REVISION)
            for name in ("export", "acquire", "update", "service", "panels"):
                self.assertTrue((await call(name)).is_error)
            for guard in guards:
                guard.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    async def test_cli_panel_visibility_and_selection_privacy(self):
        saved = command("panel", "--save", "review", "--keyword", "peribadi", "--count", "3",
                        "--seed", "1234", "--fields", "uuid")
        replay = command("panels", "show", "review", "--fields", "uuid")
        self.assertEqual(replay["ids"], saved["ids"])
        self.assertEqual(replay["selection"], saved["selection"])
        self.assertFalse(saved["exposed"])
        missing = await call("get_panel", name="missing")
        self.assertTrue(missing.is_error)
        for action in (None, "expose", "hide"):
            if action:
                command("panels", action, "review")
            before = self.snapshot()
            listing = await call("list_panels")
            self.assertFalse(listing.is_error)
            items = [item for item in listing.structured_content["panels"] if item["name"] == "review"]
            result = await call("get_panel", name="review", fields=["uuid"])
            if action == "expose":
                self.assertEqual(items, [dict(name="review", kind="fixed", count=3, revision=REVISION)])
                self.assertEqual(result.structured_content["profiles"], replay["profiles"])
                self.assertEqual(result.structured_content["ids"], replay["ids"])
                self.assertNotIn("selection", result.structured_content)
                self.assertNotIn("peribadi", result.content[0].text)
            else:
                self.assertFalse(items)
                self.assertEqual(result, missing)
            self.assertEqual(self.snapshot(), before)
        ids = saved["ids"]
        self.assertTrue((await call("get_panel", ids=ids, revision="b" * 40)).is_error)
        self.assertEqual((await call("get_panel", ids=ids, revision=REVISION)).structured_content["ids"], ids)

    async def test_profile_and_byte_boundaries(self):
        for name in ("search_personas", "sample_personas", "create_panel"):
            args = {} if name == "search_personas" else {"seed": 42}
            largest = await call(name, count=50, fields=["uuid"], **args)
            self.assertEqual(len(largest.structured_content["profiles"]), 50)
            for bad in (0, 51, True, "1"):
                self.assertTrue((await call(name, count=bad, **args)).is_error)
        ids = [f"{i:032x}" for i in range(51)]
        self.assertFalse((await call("get_panel", ids=ids[:50], revision=REVISION)).is_error)
        self.assertTrue((await call("get_panel", ids=ids, revision=REVISION)).is_error)

        # Trailing whitespace is stripped by validation. Both prefixes are otherwise valid.
        args = dict(field="state", prefix="é")
        args["prefix"] += " " * (16384 - len(json.dumps(args, ensure_ascii=False).encode()))
        self.assertFalse((await call("list_filters", **args)).is_error)
        args["prefix"] += " "
        error = await call("list_filters", **args)
        self.assertTrue(error.is_error)
        self.assertIn("16 KiB", error.content[0].text)
        result = await call("search_personas")
        self.assertFalse(result.is_error)
        size = len(result.model_dump_json(by_alias=True, exclude_none=True).encode())
        with patch.object(server, "MAX_BYTES", size):
            self.assertFalse((await call("search_personas")).is_error)
        with patch.object(server, "MAX_BYTES", size - 1):
            error = await call("search_personas")
            self.assertTrue(error.is_error)
            self.assertIsNone(error.structured_content)
            self.assertIn("Response too large", error.content[0].text)

    async def test_errors_do_not_echo_inputs_or_backend_details(self):
        secret = "private_key_fixture"
        detail = f"raw backend detail {self.root}/runtime.key {secret}"
        for args in ({"fields": [detail]}, {"filters": {secret: detail}}, {"filters": {"state": detail}}):
            error = await call("search_personas", **args)
            self.assertTrue(error.is_error)
            self.assertNotIn(secret, error.model_dump_json())
        for exc in (duckdb.InvalidInputException(detail), PermissionError(detail)):
            with patch.object(query.Query, "run", side_effect=exc):
                error = await call("dataset_info")
            self.assertTrue(error.is_error)
            self.assertIsNone(error.structured_content)
            for fragment in (secret, str(self.root), "runtime.key", "raw backend detail"):
                self.assertNotIn(fragment, error.model_dump_json())
        self.assertFalse((await call("dataset_info")).is_error)

    async def test_timeout_discards_late_result_and_releases_slot(self):
        with patch.object(query, "time") as clock, patch.object(server, "TIMEOUT", 1):
            clock.monotonic.return_value = 10

            def late_result(*args):
                clock.monotonic.return_value = 11
                return {"records": 54}

            with patch.object(query.Query, "run", side_effect=late_result):
                result = await call("dataset_info")
            self.assertTrue(result.is_error)
            self.assertIsNone(result.structured_content)
            self.assertIn("timed out", result.content[0].text)
        self.assertFalse((await call("dataset_info")).is_error)

    async def test_cancellation_interrupts_worker_and_releases_slot(self):
        started, interrupted = threading.Event(), threading.Event()

        def wait_for_interrupt(*args):
            started.set()
            interrupted.wait(3)
            return {}

        with patch.object(query, "connect") as connect, patch.object(query.Query, "run", wait_for_interrupt):
            connect.return_value.__enter__.return_value.interrupt.side_effect = interrupted.set
            task = asyncio.create_task(call("dataset_info"))
            self.assertTrue(await asyncio.to_thread(started.wait, 3))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(await asyncio.to_thread(interrupted.wait, 3))
        self.assertFalse((await call("dataset_info")).is_error)
