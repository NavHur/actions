"""scripts/ci-heavy.sh reads its tool versions from the Test workflow."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path("scripts/ci-heavy.sh")
WORKFLOW = Path(".github/workflows/test.yml")
# The stub uv's exit status: the script read every pin and went on to install the tools.
REACHED_INSTALL = 86


def run_with_workflow(workflow: str) -> subprocess.CompletedProcess[str]:
    """Runs the script in a scratch repository holding this workflow, stopping at its first uv call."""
    # A hook's GIT_DIR would point the scratch repository's git at this one.
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    with tempfile.TemporaryDirectory() as scratch:
        for path in (SCRIPT, WORKFLOW, Path("bin/uv")):
            Path(scratch, path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / SCRIPT, Path(scratch, SCRIPT))
        Path(scratch, WORKFLOW).write_text(workflow)
        uv = Path(scratch, "bin/uv")
        uv.write_text(f"#!/bin/sh\nexit {REACHED_INSTALL}\n")
        uv.chmod(0o755)
        env["PATH"] = f"{uv.parent}{os.pathsep}{env['PATH']}"
        subprocess.run(["git", "init", "--quiet"], cwd=scratch, env=env, check=True)
        return subprocess.run(["bash", str(SCRIPT)], cwd=scratch, env=env, capture_output=True, text=True)


class Pins(unittest.TestCase):
    def test_reads_every_pin_from_the_workflow(self) -> None:
        result = run_with_workflow((ROOT / WORKFLOW).read_text())
        self.assertEqual(result.returncode, REACHED_INSTALL, result.stderr)

    def test_fails_when_jobs_pin_different_versions(self) -> None:
        workflow = (ROOT / WORKFLOW).read_text() + "          version: 0.0.1\n"
        result = run_with_workflow(workflow)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("cannot read one version", result.stderr)


if __name__ == "__main__":
    unittest.main()
