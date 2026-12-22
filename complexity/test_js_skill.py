"""The JS test setup's own failures.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_js_skill.py"
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALL_FROM = "import sys, pathlib, js_skill; js_skill.HERE = pathlib.Path(sys.argv[1]); js_skill.installed_skill()"


class InstallFailure(unittest.TestCase):
    def test_the_installers_reason_is_printed(self):
        with tempfile.TemporaryDirectory() as scratch:
            (Path(scratch) / "skill").mkdir()
            (Path(scratch) / "oxlint.py").write_text('import sys\nsys.exit("oxlint.py: registry unreachable")\n')
            command = [sys.executable, "-c", INSTALL_FROM, scratch]
            run = subprocess.run(command, cwd=HERE, capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("oxlint.py: registry unreachable", run.stderr)


if __name__ == "__main__":
    unittest.main()
