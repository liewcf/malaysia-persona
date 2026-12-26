"""Exercise the installed tunnel client's in-memory development transport on loopback only."""
import contextlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from malaysia_personas.dataset import ROOT
from malaysia_personas.models import TOOLS
from malaysia_personas.query import execute
from malaysia_personas.service import probe

LOCAL = build_opener(ProxyHandler({}))
HEADERS = {}


def request(url, method=None, params=None, i=1):
    assert url.startswith("http://127.0.0.1:")
    if not method:
        return LOCAL.open(url, timeout=5)
    payload = dict(jsonrpc="2.0", method=method, id=i, params=params)
    if i is None:
        del payload["id"]
    req = Request(url, data=json.dumps(payload).encode(), headers={**HEADERS, "Content-Type": "application/json",
                                                                 "Accept": "application/json, text/event-stream"})
    try:
        response = LOCAL.open(req, timeout=15)
    except HTTPError as exc:
        raise RuntimeError(f"Local proxy {method} HTTP {exc.code} {exc.read(180)!r}") from None
    with response:
        if response.headers.get('Mcp-Session-Id'):
            HEADERS['Mcp-Session-Id'] = response.headers['Mcp-Session-Id']
        if i is None:
            return
        data = json.load(response)
        if "error" in data:
            raise RuntimeError("Proxy error in " + method + ": " + str(data["error"].get("code")))
        return data["result"]


@contextlib.contextmanager
def start():
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "connection.json"
        proc = subprocess.Popen([shutil.which("tunnel-client"), "dev", "proxy", "--duration", "60s",
                                 "--listen", "127.0.0.1:0", "--health-listen-addr", "127.0.0.1:0",
                                 "--mcp-command", str(ROOT / ".venv/bin/personas-mcp"), "--url-file", str(file)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(150):
                if file.exists() and file.stat().st_size:
                    break
                if proc.poll() is not None:
                    raise RuntimeError("Dev proxy did not start.")
                time.sleep(.1)
            data = json.loads(file.read_text())
            yield data["mcp_url"], data["health_url"].removesuffix("/readyz").rstrip("/")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=8)


def test():
    args = {"seed": 42, "count": 20, "fields": ["uuid"]}
    expected = execute("create_panel", args)["ids"]
    for cycle in range(2):
        with start() as (url, health):
            for route in ["/healthz", "/readyz"]:
                with request(health + route) as reply:
                    assert reply.status == 200
            print("Local tunnel cycle", cycle + 1, "healthy and ready", flush=True)
            HEADERS.clear()
            init = request(url, "initialize", dict(protocolVersion="2025-11-25", capabilities={},
                                                  clientInfo=dict(name="local-verify", version="1")))
            print("MCP", init["protocolVersion"], init["serverInfo"]["name"])
            HEADERS["MCP-Protocol-Version"] = init["protocolVersion"]
            request(url, "notifications/initialized", {}, None)
            listing = request(url, "tools/list", {}, 2)
            assert {t["name"] for t in listing["tools"]} == set(TOOLS)
            assert all(t["annotations"]["readOnlyHint"] for t in listing["tools"])
            dataset = request(url, "tools/call", {"name": "dataset_info", "arguments": {}}, 3)
            assert dataset["structuredContent"] == execute("dataset_info", {})
            result = request(url, "tools/call", {"name": "create_panel", "arguments": args}, 4)
            assert result["structuredContent"]["ids"] == expected
            info = probe(health)
            print("Ten read-only tools, exact ordered IDs matched.", info)
            assert info["polling"] and info["ready"] and info["healthy"]
            assert info["mcp_initialized"] and info["toolset_matches"] and info["tools_observed"] == 10
            assert info["requests_received"] >= 4 and info["responses_delivered"] >= 4


if __name__ == "__main__":
    test()
