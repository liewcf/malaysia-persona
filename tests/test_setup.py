from hashlib import sha256
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from zipfile import ZipFile

from malaysia_personas.dataset import ROOT
from malaysia_personas.models import TOOLS


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="personas test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = dict(os.environ, HOME=tmp.name, CODEX_HOME=str(self.home / ".codex"),
                        UV_OFFLINE="1", UV_NO_CONFIG="1", HTTPS_PROXY="http://127.0.0.1:1")
        self.checkout = self.home / "test checkout"
        self.checkout.mkdir()
        for name in ("setup.sh", "personas"):
            shutil.copy2(ROOT / name, self.checkout)

    def invoke(self, *args, root=None):
        return subprocess.run([str((root or self.checkout) / args[0]), *args[1:]],
                              cwd=self.home, env=self.env, text=True, capture_output=True, timeout=30)

    def test_help_and_invalid_arguments_do_not_install(self):
        self.assertEqual(self.invoke("setup.sh", "--help").returncode, 0)
        for args in [("--unknown",), ("--codex", "--force")]:
            self.assertNotEqual(self.invoke("setup.sh", *args).returncode, 0)
        self.env["CODEX_HOME"] = str(self.home / "custom")
        self.assertIn("Custom CODEX_HOME", self.invoke("setup.sh", "--codex").stderr)
        self.assertFalse((self.checkout / ".venv").exists())
        self.assertFalse((self.home / ".codex").exists())

    def test_missing_environment(self):
        result = self.invoke("personas", "info")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("./setup.sh", result.stderr)

    @unittest.skipUnless(shutil.which("uv"), "requires uv")
    def test_protect_existing_environment(self):
        venv = self.checkout / ".venv"
        venv.mkdir()
        marker = venv / "keep"
        marker.write_text("unchanged")
        self.assertNotEqual(self.invoke("setup.sh").returncode, 0)
        self.assertEqual(marker.read_text(), "unchanged")
        venv.rename(self.home / "other")
        venv.symlink_to(self.home / "other")
        self.assertNotEqual(self.invoke("setup.sh").returncode, 0)
        self.assertTrue(venv.is_symlink())
        self.assertEqual(marker.read_text(), "unchanged")

    @unittest.skipUnless(shutil.which("uv"), "requires uv")
    @unittest.skipIf(platform.system() == "Darwin" and platform.machine() != "arm64", "manual install only")
    def test_hash_enforcement_and_existing_version_check(self):
        self.env.update(UV_NO_INDEX="1", UV_FIND_LINKS=str(self.home), UV_CACHE_DIR=str(self.home / "cache"))
        venv = self.checkout / ".venv"
        subprocess.run(["uv", "venv", "--python", sys.executable, str(venv)], env=self.env,
                       capture_output=True, check=True)
        pending = venv / ".malaysia-personas-installing"
        pending.touch()
        wheel = self.home / "fixture-1.0-py3-none-any.whl"
        with ZipFile(wheel, "w") as archive:
            metadata = "fixture-1.0.dist-info/"
            archive.writestr(metadata + "METADATA", "Metadata-Version: 2.1\nName: fixture\nVersion: 1.0\n")
            archive.writestr(metadata + "WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            archive.writestr(metadata + "RECORD", "")
        digest = sha256(wheel.read_bytes()).hexdigest()
        lock = self.checkout / "requirements.lock"
        build = self.checkout / "requirements-build.lock"
        for target in (lock, build):
            lock.write_text("")
            build.write_text("")
            for suffix in ("", " --hash=sha256:" + "0" * 64):
                with self.subTest(lock=target.name, missing=not suffix):
                    target.write_text("fixture==1.0" + suffix + "\n")
                    result = self.invoke("setup.sh")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("hash", result.stderr.lower())
                    self.assertTrue(pending.exists())
                    self.assertFalse(list(venv.rglob("fixture-*.dist-info")))

        good = f"fixture==1.0 \\\n    --hash=sha256:{digest}\n"
        lock.write_text(good)
        subprocess.run(["uv", "pip", "install", "--python", str(venv / "bin/python"),
                        "--require-hashes", "-r", str(lock)], env=self.env, capture_output=True, check=True)
        pending.unlink()
        lock.write_text(good.replace("fixture==1.0", "fixture==2.0"))
        result = self.invoke("setup.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected fixture==2.0", result.stderr)
        self.assertEqual(len(list(venv.rglob("fixture-1.0.dist-info"))), 1)

    def test_wrapper_from_other_directory(self):
        result = self.invoke("personas", "sample", "--count", "5", "--seed", "42",
                             "--fields", "state,district,age", "--json", root=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["profiles"]), 5)
        invalid = self.invoke("personas", "info", "--unknown", root=ROOT)
        self.assertNotEqual(invalid.returncode, 0)

    @unittest.skipUnless(shutil.which("uv"), "requires uv")
    @unittest.skipIf(platform.system() == "Darwin" and platform.machine() != "arm64", "manual install only")
    def test_offline_repeat_and_optional_codex(self):
        manifest = (ROOT / "manifest.json").read_bytes()
        self.assertFalse((ROOT / ".venv/.malaysia-personas-installing").exists())
        result = self.invoke("setup.sh", root=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified 150,000", result.stdout)
        for district in ("Ranau", "Lundu", "Tongod", "Kuching"):
            self.assertIn(district, result.stdout)
        config = self.home / ".codex/config.toml"
        self.assertFalse(config.exists())
        config.parent.mkdir()
        config.write_text("# existing settings\n")
        for _ in range(2):
            result = self.invoke("setup.sh", "--codex", root=ROOT)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_text().count("[mcp_servers.malaysia_personas]"), 1)
        entry = tomllib.loads(config.read_text())["mcp_servers"]["malaysia_personas"]
        self.assertEqual(entry, dict(command=str(ROOT / ".venv/bin/personas-mcp"), enabled_tools=list(TOOLS),
                                     startup_timeout_sec=20, tool_timeout_sec=25))
        self.assertEqual((self.home / ".agents/skills/malaysia-personas").resolve(),
                         ROOT / "skills/malaysia-personas")
        backups = list((self.home / ".local/state/malaysia-personas").glob("config.toml.before-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "# existing settings\n")
        self.assertEqual((ROOT / "manifest.json").read_bytes(), manifest)
