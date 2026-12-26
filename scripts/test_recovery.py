"""Isolate two failed polls on a loopback fixture. No live profile or network changes."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from socketserver import TCPServer
import subprocess
import sys
import tempfile
import threading
import time

from malaysia_personas import service
from malaysia_personas.dataset import ROOT

FIXTURE = "tunnel_" + "2" * 32


class LocalServer(ThreadingHTTPServer):
    server_bind = TCPServer.server_bind  # No host name lookup on bind.
    requests = 0


class EmptyQueue(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests += 1
        time.sleep(0.25)
        if self.server.requests in (4, 5):
            self.close_connection = True
            return
        body = json.dumps({"id": FIXTURE, "name": "Malaysia Personas"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def check(home, port):
    config = home / ".config/malaysia-personas"
    config.mkdir(parents=True)
    template = (ROOT / "config/tunnel.yaml.in").read_text()
    endpoint = f"http://127.0.0.1:{port}"
    template = template.replace("https://api.openai.com", endpoint).replace("@MCP@", str(ROOT / ".venv/bin/personas-mcp"))
    if endpoint not in template or "https:" in template:
        raise RuntimeError("Unexpected control plane configuration.")
    (home / "config").mkdir()
    (home / "config/tunnel.yaml.in").write_text(template)
    health = home / ".local/state/malaysia-personas/health.url"
    key = config / "runtime.key"
    key.write_text("local-test-only\n")
    (config / "tunnel.yaml").write_text(template.replace("@KEY@", str(key)).replace(
        "@HEALTH@", str(health)).replace("@TUNNEL@", FIXTURE))
    boot = "from malaysia_personas import service as s; s.ROOT = s.HOME; s.launch()"
    proc = subprocess.Popen([sys.executable, "-I", "-c", boot], cwd=home,
                            env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        failed_at = None
        for _ in range(200):
            time.sleep(0.1)
            if proc.poll() is not None:
                raise RuntimeError("Test client stopped early.")
            if not service.safe(health) or not health.stat().st_size:
                continue
            state = service.probe(health.read_text().strip().rstrip("/"))
            if state["failures"]:
                assert not state["polling"]
                if state["failures"] >= 2:
                    failed_at = state["last_poll"]
            if failed_at and state["polling"] and state["last_poll"] != failed_at:
                assert state["healthy"] and state["ready"] and state["failures"] == 0
                assert state["last_poll_error"] and state["last_poll_error"] < state["last_poll"]
                print("Two dropped polls detected. Same client recovered with a fresh poll and zero failures.")
                return
        raise RuntimeError("Did not observe failure and recovery.")
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp, LocalServer(("127.0.0.1", 0), EmptyQueue) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            check(Path(tmp), server.server_address[1])
        finally:
            server.shutdown()
