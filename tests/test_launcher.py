"""Запускаем настоящий run.cmd с тестовыми базой и главным модулем."""

import os
from pathlib import Path
import shutil
import subprocess
import time
from tempfile import TemporaryDirectory
import unittest
import venv

from citodesk.config import PROJECT_ROOT


@unittest.skipUnless(os.name == "nt", "Windows launcher")
class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory(prefix="citodesk-launcher-test-")
        cls.folder = Path(cls.temp.name)
        venv.EnvBuilder(system_site_packages=True).create(cls.folder / ".venv")
        shutil.copy2(PROJECT_ROOT / "run.cmd", cls.folder / "run.cmd")
        (cls.folder / "tools").mkdir()
        (cls.folder / "tools/__init__.py").touch()
        (cls.folder / "tools/check_database.py").write_text(
            "from pathlib import Path\nraise SystemExit(0 if Path('ready').exists() else 1)\n",
            encoding="ascii",
        )
        (cls.folder / "main.py").write_text(
            "from pathlib import Path\nPath('launched').touch()\n", encoding="ascii"
        )
        (cls.folder / "install.cmd").write_bytes(
            b"@echo off\r\necho %* > setup-args\r\nif exist fail-setup exit /b 1\r\ntype nul > ready\r\nexit /b 0\r\n"
        )

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        for name in ("ready", "launched", "setup-args", "fail-setup"):
            (self.folder / name).unlink(missing_ok=True)

    def launch(self):
        env = dict(os.environ, CITODESK_RUN_NO_PAUSE="1")
        return subprocess.run(
            ["cmd.exe", "/d", "/c", str(self.folder / "run.cmd")],
            cwd=self.folder,
            env=env,
            capture_output=True,
            timeout=45,
        )

    def test_ready_database_skips_installation(self):
        (self.folder / "ready").touch()
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stdout)
        deadline = time.monotonic() + 5
        while not (self.folder / "launched").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue((self.folder / "launched").exists())
        self.assertFalse((self.folder / "setup-args").exists())

    def test_missing_database_does_not_start_installers_or_application(self):
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.folder / "launched").exists())
        self.assertFalse((self.folder / "setup-args").exists())

    def test_missing_python_does_not_start_installer(self):
        original = self.folder / ".venv/Scripts/pythonw.exe"
        backup = original.with_suffix(".backup")
        original.rename(backup)
        try:
            result = self.launch()
        finally:
            backup.rename(original)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.folder / "launched").exists())
        self.assertFalse((self.folder / "setup-args").exists())
