"""The Makefile's targets fail when they have nothing to check."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"


class Rules(unittest.TestCase):
    def test_fails_when_no_rule_has_a_test(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            shutil.copy(MAKEFILE, scratch)
            result = subprocess.run(["make", "rules"], cwd=scratch, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("no oxlint-rules/test/*.test.mjs to run", result.stderr)


if __name__ == "__main__":
    unittest.main()
