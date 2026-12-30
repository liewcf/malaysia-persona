import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from malaysia_personas import service
from malaysia_personas.dataset import Problem
from scripts.setup_tunnel import preflight, runtime_metadata


class ServiceTests(unittest.TestCase):
    def test_tunnel_preflight_explains_platform_and_client_requirements(self):
        with patch("subprocess.run") as run:
            with patch("sys.platform", "linux"), self.assertRaisesRegex(Problem, "macOS"):
                preflight()
            with patch("sys.platform", "darwin"), patch("scripts.setup_tunnel.CLIENT", ""), \
                    self.assertRaisesRegex(Problem, "Homebrew"):
                preflight()
            run.assert_not_called()

    def test_observed_traffic_is_separate_from_readiness(self):
        summary = service.activity({})
        self.assertFalse(summary["mcp_initialized"])
        self.assertIsNone(summary["toolset_matches"])
        listing = dict(ok=True, complete=True, tool_names=list(service.TOOLS))
        components = {"mcp": {"details": {"initialize": {"ok": True}, "tools_list": listing}},
                      "queue": {"details": {"enqueued": 5}},
                      "response-delivery": {"details": {"accepted": 4}}}
        summary = service.activity(components)
        self.assertTrue(summary["toolset_matches"])
        self.assertEqual(summary["tools_observed"], 10)
        self.assertEqual((summary["requests_received"], summary["responses_delivered"]), (5, 4))
        listing["tool_names"].append("unexpected_internal_name")
        self.assertFalse(service.activity(components)["toolset_matches"])
        self.assertNotIn("unexpected_internal_name", json.dumps(service.activity(components)))
        listing["complete"] = False
        self.assertIsNone(service.activity(components)["toolset_matches"])

    def test_bounded_private_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "state/events.jsonl"
            with patch.multiple(service, STATE=log.parent, CONFIG=root / "cfg", LOG=log):
                for seq in range(110):
                    service.event("probe", seq=seq)
                self.assertTrue(service.safe(log))
                self.assertEqual(len(log.read_text().splitlines()), 100)
                events = service.service("logs")["events"]
                self.assertEqual([e["seq"] for e in events], list(range(85, 110)))
                log.rename(root / "original")
                log.symlink_to(root / "original")
                with self.assertRaises(Problem):
                    service.event("test")
                self.assertEqual(service.service("logs")["events"], [])

    def test_restart_refuses_unowned_job(self):
        with patch.object(service, "status", return_value={"loaded": False}), patch("subprocess.run") as run:
            with self.assertRaises(Problem):
                service.service("restart")
            run.assert_not_called()
        foreign = subprocess.CompletedProcess([], 0, stdout="state = running\npid = 1\n")
        with patch("subprocess.run", return_value=foreign) as run:
            with self.assertRaises(Problem):
                service.service("restart")
            self.assertEqual(run.call_args.args[0], [service.LAUNCHCTL, "print", service.TARGET])
            self.assertEqual(run.call_count, 1)

    def test_tunnel_identity_and_scope(self):
        tunnel_id = "tunnel_" + "2" * 32
        doc = dict(name="Malaysia Personas", id=tunnel_id, organization_ids=["fixture"])
        for changes in [{"name": "Unrelated"}, {"id": "tunnel_" + "3" * 32},
                        {"organization_ids": ["a", "b"]}, {"workspace_ids": ["a", "b"]}]:
            res = subprocess.CompletedProcess([], 0, stdout=json.dumps({**doc, **changes}))
            with patch("subprocess.run", return_value=res) as run, self.assertRaises(Problem):
                runtime_metadata(tunnel_id, "example-only")
            self.assertNotIn("example-only", run.call_args.args[0])

    def test_private_profile_and_loopback_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key, profile = root / "runtime.key", root / "tunnel.yaml"
            tunnel_id = "tunnel_" + "2" * 32
            with patch.multiple(service, KEY=key, PROFILE=profile, HEALTH=root / "health.url"):
                key.write_text("dummy-value")
                key.chmod(0o600)
                text = service.profile(tunnel_id)
                self.assertNotIn("dummy-value", text)
                self.assertIn(f'api_key: "file:{key}"', text)
                self.assertIn('listen_addr: "127.0.0.1:0"', text)
                self.assertIn(f'command: "{service.ROOT}/.venv/bin/personas-mcp"', text)
                profile.write_text(text)
                profile.chmod(0o600)
                self.assertEqual(service.profile_id(), tunnel_id)
                key.chmod(0o644)
                with self.assertRaises(Problem):
                    service.profile_id()
                key.chmod(0o600)
                profile.write_text(text.replace("personas-mcp", "personas"))
                with self.assertRaises(Problem):
                    service.profile_id()
        with patch.object(service.LOCAL, "open") as request:
            for base in ("http://0.0.0.0:80", "http://127.0.0.1:80@example.invalid", "https://example.invalid"):
                with self.assertRaises(Problem):
                    service.probe(base)
            request.assert_not_called()
