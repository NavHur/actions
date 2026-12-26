"""The scratch NavHur repository that the complexity action's end-to-end tests run run.sh in, and their fixtures."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent / "run.sh"
AT_THE_LIMIT = """\
def nested(a, b, c):
    if a:
        if b:
            if c:
                return 1
    return 0
"""  # cognitive 6: 1 + 2 + 3
OVER_THE_LIMIT = AT_THE_LIMIT.replace("return 1", "return 1 if c else 2")  # cognitive 10
JS_OVER_THE_LIMIT = """\
export function nested(a, b, c) {
  if (a) {
    if (b) {
      if (c) {
        return a && b ? 1 : 2;
      }
    }
  }
  return 0;
}
"""  # cognitive 11: 1 + 2 + 3 for the ifs, 4 for the ternary, 1 for &&


class ScratchRepo(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("remote", "add", "origin", "https://github.com/NavHur/example.git")
        self.commit("README.md", "example\n")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args: str) -> str:
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(command, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self, path: str, text: str) -> None:
        (self.repo / path).write_text(text)
        self.git("add", path)
        self.git("commit", "-qm", f"add {path}")

    def run_action(self, scope: str | None = None) -> subprocess.CompletedProcess:
        env = {
            **os.environ,
            "BASE": self.base,
            "RUNNER_TEMP": str(self.scratch / "runner"),
            # A resolved temp tree makes oxlint report relative filenames, so the subdirectory test exercises the rewrite.
            "TMPDIR": str(self.scratch),
        }
        if scope is None:
            env.pop("SCOPE", None)
        else:
            env["SCOPE"] = scope
        # One stream, so that a failed assertion on stdout also shows why the action stopped, such as a refused download.
        return subprocess.run(
            ["bash", str(RUN)], cwd=self.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
