"""Which pbp plugin the measurer loads: PBP_OXLINT_PLUGIN, else the skill's package, else `oxlint-rules` beside it.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_plugin_lookup.py"
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from js_skill import SCRIPTS, installed_skill

# A `pbp` plugin that scores every function `SCORE`, so the report names which copy ran.
FIXTURE_PLUGIN = """\
export default {
  meta: { name: "pbp" },
  rules: {
    "cognitive-complexity": {
      meta: { schema: [{ type: "object", properties: { max: { type: "integer" } } }] },
      create: (context) => ({
        FunctionDeclaration(node) {
          context.report({ node, message: "Function `" + node.id.name + "` has cognitive complexity SCORE" });
        },
      }),
    },
  },
};
"""


class PluginLookup(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        base = Path(scratch.name).resolve()
        # base/skills/audit is the skill, so base/oxlint-rules is two levels above it.
        self.skill = base / "skills/audit"
        shutil.copytree(SCRIPTS, self.skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        self.override = self.plugin(base / "override/pbp.mjs", 25)
        self.package = self.plugin(self.skill / "node_modules/@navhur/oxlint-rules/pbp.mjs", 24)
        self.sibling = self.plugin(base / "oxlint-rules/pbp.mjs", 23)
        self.repo = base / "repo"
        self.repo.mkdir()
        (self.repo / "node_modules").symlink_to(installed_skill() / "node_modules", target_is_directory=True)
        (self.repo / ".gitignore").write_text("node_modules\n")
        for args in (["init", "-q"], ["add", ".gitignore"], ["commit", "-qm", "base"]):
            command = ["git", "-c", "user.email=test@example.com", "-c", "user.name=test", *args]
            subprocess.run(command, cwd=self.repo, check=True)
        (self.repo / "a.js").write_text("function f() {\n  return 0;\n}\n")

    def plugin(self, path: Path, score: int) -> Path:
        path.parent.mkdir(parents=True)
        path.write_text(FIXTURE_PLUGIN.replace("SCORE", str(score)))
        return path

    def measure(self, override: Path | str | None = None) -> str:
        env = {**os.environ, "HOST_CHECK_ACTIVE": "1"}
        env.pop("PBP_OXLINT_PLUGIN", None)
        if override is not None:
            env["PBP_OXLINT_PLUGIN"] = str(override)
        command = [sys.executable, str(self.skill / "scripts/measure_complexity.py"), "HEAD", "--repo", str(self.repo)]
        result = subprocess.run(command, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_the_override_wins_over_both_installed_copies(self):
        self.assertIn("f: cognitive 25", self.measure(self.override))

    def test_the_skills_package_wins_over_the_sibling_directory(self):
        self.assertIn("f: cognitive 24", self.measure())

    def test_the_sibling_directory_serves_a_skill_without_the_package(self):
        self.package.unlink()
        self.assertIn("f: cognitive 23", self.measure())

    def test_empty_override_disables_fallback(self):
        output = self.measure("")
        self.assertIn("PBP_OXLINT_PLUGIN is empty", output)
        self.assertIn("INCOMPLETE", output)
        self.assertNotIn("f: cognitive", output)

    def test_a_missing_override_is_reported_without_falling_back(self):
        self.override.unlink()
        output = self.measure(self.override)
        self.assertIn(f"PBP_OXLINT_PLUGIN names {self.override}, which is not a file", output)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", output)
        self.assertNotIn("f: cognitive", output)

    def test_a_config_naming_the_fallback_plugin_keeps_it_for_the_lint_pass(self):
        config = {"jsPlugins": [str(self.package)], "rules": {"pbp/cognitive-complexity": ["error", {"max": 6}]}}
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        self.assertRegex(self.measure(), r"f: cognitive 24.*\[lint: error\]")

    def test_both_places_are_named_when_neither_has_the_plugin(self):
        self.package.unlink()
        self.sibling.unlink()
        output = self.measure()
        self.assertIn(f"no fallback @navhur/oxlint-rules plugin at {self.package} or {self.sibling}", output)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", output)


if __name__ == "__main__":
    unittest.main()
