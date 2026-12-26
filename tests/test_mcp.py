import asyncio
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from time import monotonic
import unittest
from zipfile import ZipFile

from jsonschema import Draft202012Validator
from mcp import Client, StdioServerParameters

from malaysia_personas.dataset import ROOT, Problem, verified
from malaysia_personas.models import TOOLS
from malaysia_personas.query import execute
from scripts.package_plugin import package

MCP = str(ROOT / ".venv/bin/personas-mcp")


def sdk(mode="auto", **env):
    return Client(StdioServerParameters(command=MCP, cwd=tempfile.gettempdir(), env=env),
                  mode=mode, read_timeout_seconds=20)


async def data(c, name, args=None):
    answer = await c.call_tool(name, args or {})
    assert not answer.is_error, answer.content[0].text
    assert answer.structured_content == json.loads(answer.content[0].text)
    return answer.structured_content


def snapshot():
    return {p: (p.stat().st_size, p.stat().st_mtime_ns) for dirname in ("data", "panels", "exports")
            for p in (ROOT / dirname).glob("*")} | {ROOT / "manifest.json": (ROOT / "manifest.json").stat().st_mtime_ns}


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_every_tool_and_clients(self):
        initial = snapshot()
        args = {"count": 20, "seed": 42, "fields": ["uuid"]}
        expected = execute("create_panel", args)
        async with sdk() as c:
            self.assertEqual(c.protocol_version, "2026-07-28")
            self.assertEqual(c.server_info.name, "malaysia-personas")
            tools = (await c.list_tools()).tools
            self.assertEqual(set(t.name for t in tools), set(TOOLS))
            self.assertEqual(len(tools), 10)
            for t in tools:
                self.assertTrue(t.annotations.read_only_hint)
                self.assertFalse(t.annotations.open_world_hint)
                self.assertFalse(t.input_schema["additionalProperties"])
                self.assertIn("revision", t.output_schema["required"])
                self.assertFalse(t.output_schema["additionalProperties"])
                Draft202012Validator.check_schema(t.output_schema)
            info = await data(c, "dataset_info")
            self.assertEqual(info["records"], 150000)
            self.assertEqual(info["revision"], expected["revision"])
            self.assertIn("labour_status", (await data(c, "list_filters"))["categories"])
            self.assertEqual((await data(c, "list_filters", {"field": "state", "prefix": "Se"}))["values"], ["Selangor"])
            self.assertEqual(len((await data(c, "list_panels"))["panels"]), 8)
            r = await data(c, "search_personas", {"filters": {"state": "KL", "age_min": 30}})
            self.assertEqual(len(r["profiles"]), 10)
            self.assertTrue(all(p["state"] == "WP Kuala Lumpur" and p["age"] >= 30 for p in r["profiles"]))
            r = await data(c, "get_persona", {"uuid": expected["ids"][0], "full": True})
            self.assertEqual(len(r["profile"]), 25)
            sample = await data(c, "sample_personas", args)
            self.assertEqual(sample["profiles"], expected["profiles"])
            panel = await data(c, "create_panel", args)
            self.assertEqual(panel, expected)
            replay = await data(c, "get_panel", {"ids": panel["ids"][::-1], "revision": panel["revision"]})
            self.assertEqual([p["uuid"] for p in replay["profiles"]], panel["ids"][::-1])
            self.assertEqual((await data(c, "get_panel", {"name": "geographic"}))["kind"], "recipe")
            stat = await data(c, "get_statistics", {"dimension": "occupation"})
            self.assertEqual(len(stat["distribution"]), 11)
            comp = await data(c, "compare_groups", {"group_a": {"state": "Sabah"}, "group_b": {"state": "Sarawak"}})
            self.assertEqual(comp["overlap"], 0)
            self.assertEqual(comp["group_a"]["denominator"], 11400)
        async with sdk("legacy") as c:
            self.assertEqual(c.protocol_version, "2025-11-25")
            self.assertEqual((await data(c, "create_panel", args))["ids"], expected["ids"])
        self.assertEqual(snapshot(), initial)

    async def test_server_rejections_and_limits(self):
        before = snapshot()
        async with sdk() as c:
            for name, params in [
                ("create_panel", {"save": "x"}), ("get_panel", {"name": "../manifest"}),
                ("list_filters", {"field": "unsupported"}), ("sample_personas", {"count": 51}),
                ("search_personas", {"filters": {"unknown": True}}),
                ("search_personas", {"filters": {"keyword": "x" * 20000}}),
                ("sample_personas", {"fields": ["read_parquet"]}),
                ("get_panel", {"ids": ["a"*32]*51, "revision": verified()[0]["revision"]}),
                ("sample_personas", {"count": 50, "fields": ["professional_persona", "sports_persona", "travel_persona"]}),
            ]:
                result = await c.call_tool(name, params)
                self.assertTrue(result.is_error, name)
                self.assertLess(len(result.content[0].text), 350)
                if name == "sample_personas" and params.get("count") == 50:
                    error = json.loads(result.content[0].text)["error"]
                    seed = int(re.search(r"seed (\d+)", error)[1])
                    self.assertIn(verified()[0]["revision"], error)
                    retry = {"seed": seed, "count": 50, "fields": ["uuid"]}
                    records = (await data(c, name, retry))["profiles"]
                    self.assertEqual([row["uuid"] for row in records], execute("create_panel", retry)["ids"])
            self.assertEqual((await data(c, "dataset_info"))["records"], 150000)
        async with sdk(PERSONAS_MAX_BYTES="1024") as c:
            self.assertTrue((await c.call_tool("list_filters")).is_error)
            self.assertFalse((await c.call_tool("dataset_info")).is_error)
        self.assertEqual(snapshot(), before)

    async def test_concurrent_and_cancellation(self):
        async with sdk() as c, sdk() as independent:
            jobs = [data(c, "create_panel", {"seed": 42, "count": 5}) for _ in range(4)]
            panels = await asyncio.gather(*jobs, data(independent, "create_panel", {"seed": 42, "count": 5}))
            self.assertTrue(all(r == panels[0] for r in panels))
            task = asyncio.create_task(c.call_tool("search_personas", {"filters": {"keyword": "missinglongliteral"}}))
            await asyncio.sleep(.12)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual((await data(c, "dataset_info"))["records"], 150000)
        async with sdk(PERSONAS_TIMEOUT="0.3") as c:
            start = monotonic()
            res = await c.call_tool("search_personas", {"filters": {"keyword": "unlikely-missing-phrase-4729"}})
            self.assertTrue(res.is_error)
            self.assertIn("timed out", res.content[0].text)
            self.assertLess(monotonic() - start, 2.0)
            self.assertEqual((await data(c, "dataset_info"))["records"], 150000)


class CleanTransportTests(unittest.TestCase):
    def test_wire_shutdown(self):
        requests = [
            ("initialize", dict(protocolVersion="2025-11-25", capabilities={}, clientInfo=dict(name="test", version="1"))),
            ("notifications/initialized", {}), ("tools/list", {}),
            ("tools/call", {"name": "dataset_info"}),
            ("tools/call", {"name": "export", "arguments": {"secret": "local-sentinel-854"}}),
        ]
        p = subprocess.Popen([MCP], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, cwd=tempfile.gettempdir())
        try:
            for i, (method, params) in enumerate(requests):
                req = dict(jsonrpc="2.0", method=method, params=params)
                if i != 1:
                    req["id"] = i + 1
                p.stdin.write(json.dumps(req) + "\n")
                p.stdin.flush()
                if i != 1:
                    line = p.stdout.readline()
                    res = json.loads(line)
                    self.assertEqual(res["id"], i + 1)
                    self.assertNotIn("local-sentinel-854", line)
                    if i == 4:
                        self.assertTrue("error" in res or res["result"]["isError"])
            rest, errors = p.communicate(timeout=7)
            self.assertEqual((p.returncode, rest, errors), (0, "", ""))
        finally:
            if p.poll() is None:
                p.terminate()
                p.communicate(timeout=4)

    def test_plugin_package_fixture(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "local-only.zip"
            for prefix in ("tunnel_", "plugins_", "plugin_asdk_app_"):
                with self.assertRaises(Problem):
                    package(prefix + "2" * 32, path)
            app_id = "asdk_app_" + "2" * 32
            package(app_id, path)
            with ZipFile(path) as archive:
                self.assertEqual(len(archive.namelist()), 5)
                self.assertIn("skills/malaysia-personas/scripts/panel_reuse.py", archive.namelist())
                for item in archive.namelist():
                    self.assertNotIn(b"/Users/", archive.read(item))
                    self.assertNotIn(b"sk-proj-", archive.read(item))
                manifest = json.loads(archive.read("plugin.json"))
                self.assertEqual(manifest["extensions"]["com.openai"]["apps"], "./.app.json")
                self.assertEqual(json.loads(archive.read(".app.json")),
                                 {"apps": {"malaysia-personas-tools": {"id": app_id}}})
                self.assertNotIn("mcp.json", archive.namelist())
                self.assertIn("skills/malaysia-personas/SKILL.md", archive.namelist())
