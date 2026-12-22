"""The checks action end to end: run.sh in a scratch NavHur repository, running both real checks.

Downloads the complexity action's pinned releases, so it needs network and GH_TOKEN.
run.sh uses a scratch HOME, so a signed-in gh alone is not enough: GH_TOKEN="$(gh auth token)".
Run from the repository root: python3 -m unittest discover -s checks -p "test_*.py"
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent / "run.sh"
OVERSIZED = "x" * 20_001 + "\n"  # one line, over file-size's 20,000-byte cap
OVER_COMPLEXITY = """\
def nested(a, b, c):
    if a:
        if b:
            if c:
                return 1 if c else 2
    return 0
"""  # cognitive 10, over NavHur's 6
SIMPLE = "def simple():\n    return 1\n"


class Documentation(unittest.TestCase):
    def test_actions_document_minimum_git_version(self):
        for action in ("checks", "complexity"):
            with self.subTest(action=action):
                metadata = (RUN.parents[1] / action / "action.yml").read_text()
                header = " ".join(metadata.split("runs:", 1)[0].split())
                self.assertIn("Git 2.40 or later", header)

    def test_scope_example_avoids_unsupported_release(self):
        readme = (RUN.parents[1] / "README.md").read_text()
        pin = readme.split("NavHur/actions/checks@", 1)[1].splitlines()[0]
        self.assertEqual(pin.split()[0], "<SCOPE_RELEASE_SHA>")


class Action(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("remote", "add", "origin", "https://github.com/NavHur/example.git")
        self.commit({"README.md": "example\n"})
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args: str) -> str:
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(command, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def run_action(self, base: str | None = None, scope: str | None = None) -> subprocess.CompletedProcess:
        env = {**os.environ, "BASE": base or self.base, "RUNNER_TEMP": str(self.scratch / "runner")}
        if scope is None:
            env.pop("SCOPE", None)
        else:
            env["SCOPE"] = scope
        return subprocess.run(["bash", str(RUN)], cwd=self.repo, env=env, capture_output=True, text=True)

    def test_a_change_within_both_limits_passes(self):
        self.commit({"ok.py": SIMPLE})
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("file-size: passed", result.stdout)
        self.assertIn("complexity: passed", result.stdout)

    def test_complexity_still_runs_after_file_size_fails(self):
        self.commit({"big.txt": OVERSIZED, "ok.py": SIMPLE})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("::error title=file-size::", result.stdout)
        self.assertIn("complexity: passed", result.stdout)

    def test_both_failures_are_reported(self):
        self.commit({"big.txt": OVERSIZED, "over.py": OVER_COMPLEXITY})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("::error title=file-size::", result.stdout)
        self.assertIn("::error title=complexity::", result.stdout)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)
        self.assertIn("checks: failed: file-size complexity", result.stdout)

    def test_an_event_without_a_base_commit_compares_nothing(self):
        result = self.run_action(base="0" * 40)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("nothing to compare", result.stdout)
        self.assertNotIn("passed", result.stdout)

    def test_tree_scope_fails_on_an_over_limit_function_in_an_unchanged_file(self):
        self.commit({"over.py": OVER_COMPLEXITY})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.commit({"ok.py": SIMPLE})
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("file-size: passed", result.stdout)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)
        self.assertIn("checks: failed: complexity", result.stdout)

    def test_tree_scope_passes_a_clean_tree(self):
        self.commit({"ok.py": SIMPLE})
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("file-size: passed", result.stdout)
        self.assertIn("complexity: passed", result.stdout)

    def test_tree_scope_without_a_base_commit_runs_only_complexity(self):
        self.commit({"big.txt": OVERSIZED, "over.py": OVER_COMPLEXITY})
        result = self.run_action(base="0" * 40, scope="tree")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("file-size has nothing to compare", result.stdout)
        self.assertNotIn("── file-size", result.stdout)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)
        self.assertIn("checks: failed: complexity", result.stdout)

    def test_empty_scope_fails_with_or_without_a_base(self):
        for base in (self.base, "0" * 40):
            result = self.run_action(base=base, scope="")
            self.assertEqual(result.returncode, 1)
            self.assertIn("unknown scope ''", result.stdout)
            self.assertNotIn("──", result.stdout)

    def test_an_unknown_scope_fails_before_any_check(self):
        result = self.run_action(scope="everything")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("::error title=checks::unknown scope 'everything'; use diff or tree", result.stdout)
        self.assertNotIn("──", result.stdout)


if __name__ == "__main__":
    unittest.main()
