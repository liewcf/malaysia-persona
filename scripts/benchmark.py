"""macOS wall-clock and sampled RSS checks. Starts and closes only test clients."""
from concurrent.futures import ThreadPoolExecutor
import json
from statistics import median
import subprocess
import threading
from time import perf_counter, sleep

from malaysia_personas.dataset import ROOT
from malaysia_personas.query import execute

MCP = str(ROOT / ".venv/bin/personas-mcp")
CLI = str(ROOT / ".venv/bin/personas")
PANEL = {"count": 20, "seed": 42}
ARGS = {"get_statistics": {"dimension": "state"}, "create_panel": PANEL,
        "search_personas": {"filters": {"state": "Selangor", "age_min": 30, "age_max": 45}}}


def rss(clients):
    pids = ",".join(str(c.p.pid) for c in clients)
    r = subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", pids], text=True)
    return round(sum(map(int, r.split())) / 1024, 1)


class Process:
    def __init__(self):
        self.p = subprocess.Popen([MCP], cwd="/private/tmp", text=True, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        info = {"clientInfo": {"name": "test", "version": "1"}, "capabilities": {},
                "protocolVersion": "2025-11-25"}
        self.index = 0
        self.request("initialize", info)
        self.request("notifications/initialized", {}, notify=True)

    def request(self, method, params, notify=False):
        self.index += 1
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            msg["id"] = self.index
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        if not notify:
            result = json.loads(self.p.stdout.readline())["result"]
            assert not result.get("isError")
            return result

    def call(self, name, args):
        return self.request("tools/call", {"name": name, "arguments": args})["structuredContent"]

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=8)
        self.p.stdout.close()


def measure(function, n):
    timings = []
    for _ in range(n):
        start = perf_counter()
        function()
        timings.append(round((perf_counter() - start) * 1000, 1))
    return {"n": n, "median_ms": median(timings), "range_ms": [min(timings), max(timings)]}


def fresh():
    c = Process()
    try:
        c.call("create_panel", PANEL)
    finally:
        c.close()


def peak(clients, name, args):
    samples = [rss(clients)]
    stop = threading.Event()

    def track():
        while not stop.wait(.035):
            samples.append(rss(clients))

    t = threading.Thread(target=track)
    t.start()
    try:
        with ThreadPoolExecutor(max_workers=len(clients)) as pool:
            for result in [pool.submit(c.call, name, args) for c in clients]:
                result.result()
    finally:
        stop.set()
        t.join()
    return max(samples)


def main():
    results = {"fresh_mcp_panel_including_exit": measure(fresh, 3),
               "fresh_cli_panel": measure(lambda: subprocess.run(
                   [CLI, "panel", "--count", "20", "--seed", "42", "--json"],
                   stdout=subprocess.DEVNULL, check=True), 3)}
    c = Process()
    try:
        sleep(.4)
        results["idle_mib"] = rss([c])
        results["warm_mcp_ms"] = {name: measure(lambda: c.call(name, args), 7) for name, args in ARGS.items()}
        results["panel_peak_mib"] = peak([c], "create_panel", {**PANEL, "method": "diverse"})
        sleep(.4)
        results["after_panel_mib"] = rss([c])
        second = Process()
        try:
            results["two_panel_peak_mib"] = peak([c, second], "create_panel", {**PANEL, "method": "diverse"})
        finally:
            second.close()
        results["keyword_peak_mib"] = peak([c], "search_personas", {"filters": {"keyword": "unlikely-phrase-66279"}})
        sleep(.4)
        results["after_keyword_mib"] = rss([c])
    finally:
        c.close()
    results["warm_query_ms"] = {name: measure(lambda: execute(name, args), 7) for name, args in ARGS.items()}
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
