"""The max-props gate works when the checkout's absolute path contains spaces."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class MaxPropsGate(unittest.TestCase):
    def test_gate_in_a_checkout_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="actions checkout ") as tmp:
            checkout = Path(tmp)
            (checkout / "Makefile").symlink_to(ROOT / "Makefile")
            (checkout / "oxlint-rules").symlink_to(ROOT / "oxlint-rules", target_is_directory=True)
            result = subprocess.run(["make", "-j4", "max-props"], cwd=checkout, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
