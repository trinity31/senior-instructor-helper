"""Bootstrap acceptance check, runnable before Django exists."""
import subprocess
import sys
import unittest
from pathlib import Path


class BootstrapTest(unittest.TestCase):
    def test_auth_application_passes_django_checks(self):
        root = Path(__file__).resolve().parents[3]
        result = subprocess.run(
            [sys.executable, '-B', str(root / 'web/manage.py'), 'check',
             '--settings=web.server.authsite.settings_test'],
            cwd=root, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
