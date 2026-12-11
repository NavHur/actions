"""Regression tests for the revision's Git attribute lookup."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from complexity.skill.scripts.revision import exempt_files


class ExemptFiles(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)

    def test_large_mixed_language_path_list(self):
        # More than 3 MB of paths overall, beyond Linux's usual 2 MB argv limit.
        files = [
            f"{'nested-directory/' * 8}{i}.{suffix}" for suffix in ("py", "js", "rs", "php", "gd") for i in range(5000)
        ]
        self.assertEqual(exempt_files(self.repo, files), [])

    def test_only_set_and_true_values_are_exempt(self):
        (self.repo / ".gitattributes").write_text(
            "bare/** complexity-exempt\ntrue/** complexity-exempt=true\n"
            "false/** complexity-exempt=false\nunset/** -complexity-exempt\n"
        )
        files = ["bare/with\nnewline.py", "true/with spaces.js", "false/a.rs", "unset/b.php", "ordinary.gd"]
        self.assertEqual(exempt_files(self.repo, files), files[:2])
