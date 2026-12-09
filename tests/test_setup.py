import base64
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase


class SetupScriptTests(SimpleTestCase):
    def test_setup_creates_private_settings_and_preserves_existing_values(self):
        source = Path(__file__).resolve().parents[1] / "scripts" / "setup.py"
        with TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / "scripts" / "setup.py"
            script.parent.mkdir()
            shutil.copyfile(source, script)
            environment = root / ".env"

            first = subprocess.run([sys.executable, str(script)], check=True, capture_output=True, text=True)
            original = environment.read_text(encoding="utf-8")
            settings = dict(line.split("=", 1) for line in original.splitlines())
            self.assertEqual(settings["APP_ORIGIN"], "http://localhost:8080")
            self.assertEqual(len(base64.urlsafe_b64decode(settings["CBS_SESSION_KEY"])), 32)
            for key in ("POSTGRES_PASSWORD", "DJANGO_SECRET_KEY", "BROWSER_BRIDGE_KEY", "CBS_SESSION_KEY"):
                self.assertGreaterEqual(len(settings[key]), 40)
                self.assertNotIn(settings[key], first.stdout + first.stderr)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(environment.stat().st_mode), 0o600)

            subprocess.run([sys.executable, str(script)], check=True, capture_output=True)
            self.assertEqual(environment.read_text(encoding="utf-8"), original)
