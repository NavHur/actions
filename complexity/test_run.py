"""The complexity action end to end: run.sh in a scratch NavHur repository, with the pinned binaries.

Downloads the pinned releases, so it needs network and GH_TOKEN (or a signed-in gh).
Run from the repository root: python3 -m unittest discover -s complexity -p "test_*.py"
"""

from __future__ import annotations

import json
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


class Action(unittest.TestCase):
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

    def run_action(self) -> subprocess.CompletedProcess:
        env = {
            **os.environ,
            "BASE": self.base,
            "RUNNER_TEMP": str(self.scratch / "runner"),
            # A resolved temp tree makes oxlint report relative filenames, so the subdirectory test exercises the rewrite.
            "TMPDIR": str(self.scratch),
        }
        return subprocess.run(["bash", str(RUN)], cwd=self.repo, env=env, capture_output=True, text=True)

    def test_a_function_at_the_limit_passes(self):
        self.commit("ok.py", AT_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Pedro's limits for NavHur: cognitive > 6, cyclomatic > 18", result.stdout)

    def test_a_changed_function_over_the_limit_fails(self):
        self.commit("over.py", OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)

    def test_a_js_function_over_the_limit_fails_through_the_installed_oxlint(self):
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 11, cyclomatic 6", result.stdout)
        self.assertIn("measured with NavHur/actions' pbp plugin", result.stdout)

    def test_js_over_limit_summary_follows_source_order(self):
        second = JS_OVER_THE_LIMIT.replace("nested", "later")
        self.commit("a.js", JS_OVER_THE_LIMIT + second)
        self.commit("b.js", JS_OVER_THE_LIMIT)
        diagnostics = [
            {
                "filename": path,
                "code": "pbp(cognitive-complexity)",
                "message": f"Function `{name}` has cognitive complexity 11",
                "severity": "error",
                "labels": [{"span": {"offset": offset, "length": length, "line": line}}],
            }
            for path, name, offset, length, line in [
                ("b.js", "nested", 0, len(JS_OVER_THE_LIMIT), 1),
                ("a.js", "later", len(JS_OVER_THE_LIMIT), len(second), JS_OVER_THE_LIMIT.count("\n") + 1),
                ("a.js", "nested", 0, len(JS_OVER_THE_LIMIT), 1),
            ]
        ]
        oxlint = self.repo / "node_modules/.bin/oxlint"
        oxlint.parent.mkdir(parents=True)
        oxlint.write_text("#!/bin/sh\ncat <<'JSON'\n" + json.dumps({"diagnostics": diagnostics}) + "\nJSON\n")
        oxlint.chmod(0o755)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        summary = result.stdout.split("Result:", 1)[1]
        rows = [line.strip().split(": cognitive", 1)[0] for line in summary.splitlines() if ": cognitive" in line]
        self.assertEqual(rows, ["a.js:1 nested", "a.js:11 later", "b.js:1 nested"])

    def test_subdirectory_config_reports_the_function_path(self):
        (self.repo / "apps/web/src").mkdir(parents=True)
        self.commit("apps/web/.oxlintrc.json", '{"rules": {"complexity": ["error", {"max": 2}]}}')
        self.commit("apps/web/src/over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("apps/web/src/over.js", result.stdout)
        self.assertIn("nested: cognitive 11, cyclomatic 6", result.stdout)

    def install_rules_plugin(self, package_dir: str) -> None:
        """Commit a config that loads the pbp rules from an installed package, as consumers of @navhur/oxlint-rules do."""
        specifier = f"./{package_dir}/node_modules/@navhur/oxlint-rules/pbp.mjs"
        config = {
            "jsPlugins": [{"name": "pbp", "specifier": specifier}],
            "rules": {"pbp/cognitive-complexity": ["error", {"max": 6}]},
        }
        self.commit(".gitignore", "node_modules/\n")
        self.commit(".oxlintrc.json", json.dumps(config))

    def test_a_plugin_installed_under_node_modules_is_loaded_not_archived(self):
        self.install_rules_plugin("tools")
        installed = self.repo / "tools/node_modules/@navhur/oxlint-rules"
        installed.mkdir(parents=True)
        (installed / "pbp.mjs").write_text((RUN.parent.parent / "oxlint-rules/pbp.mjs").read_text())
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 11, cyclomatic 6", result.stdout)

    def test_a_plugin_missing_from_node_modules_is_reported_not_measured(self):
        self.install_rules_plugin("tools")
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertIn("tools/node_modules/@navhur/oxlint-rules is not installed", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_a_complexity_exempt_path_is_listed_but_not_measured(self):
        (self.repo / "fixtures").mkdir()
        self.commit(".gitattributes", "fixtures/** complexity-exempt\nfixtures/true.py complexity-exempt=true\n")
        self.commit("fixtures/probe.py", OVER_THE_LIMIT)
        self.commit("fixtures/true.py", OVER_THE_LIMIT)
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Exempt by .gitattributes complexity-exempt: fixtures/probe.py, fixtures/true.py", result.stdout)
        self.assertNotIn("cognitive 10", result.stdout)
        self.assertIn("nested: cognitive 11, cyclomatic 6", result.stdout)

    def test_no_base_commit_skips(self):
        self.base = "0" * 40
        result = self.run_action()
        self.assertEqual(result.returncode, 0)
        self.assertIn("nothing to compare", result.stdout)


if __name__ == "__main__":
    unittest.main()
