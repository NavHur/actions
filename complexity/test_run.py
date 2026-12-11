"""The complexity action end to end: run.sh in a scratch NavHur repository, with the pinned binaries.

Downloads the pinned releases, so it needs network and GH_TOKEN (or a signed-in gh).
Run from the repository root: python3 -m unittest discover -s complexity -p "test_*.py"
"""

from __future__ import annotations

import json
import os
import shutil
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
PLUGIN_DIR = "tools/node_modules/@navhur/oxlint-rules"
PLUGIN_ENTRY = f"{PLUGIN_DIR}/pbp.mjs"
FIXTURE_PLUGIN = """\
export default {
  meta: { name: "pbp" },
  rules: {
    "cognitive-complexity": {
      meta: { schema: [{ type: "object", properties: { max: { type: "integer" } } }] },
      create(context) {
        return {
          FunctionDeclaration(node) {
            const max = context.options[0].max;
            if (max < 23) context.report({
              node,
              message: "Function `" + node.id.name + "` has cognitive complexity 23, above the limit of " + max,
            });
          },
        };
      },
    },
  },
};
"""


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

    def commit_rules_plugin_config(self, plugins: dict[str, str]) -> None:
        """Commit a config that loads the pbp rules from an installed package, as consumers of @navhur/oxlint-rules do."""
        config = {
            "jsPlugins": [{"name": name, "specifier": f"./{entry}"} for name, entry in plugins.items()],
            "rules": {f"{name}/cognitive-complexity": ["error", {"max": 6}] for name in plugins},
        }
        self.commit(".gitignore", "node_modules/\n")
        self.commit(".oxlintrc.json", json.dumps(config))

    def test_a_plugin_installed_under_node_modules_is_loaded_not_archived(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        entry = self.repo / PLUGIN_ENTRY
        entry.parent.mkdir(parents=True)
        entry.write_text(FIXTURE_PLUGIN)
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)

    def test_a_plugin_missing_from_node_modules_is_reported_not_measured(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        self.commit("over.js", JS_OVER_THE_LIMIT)
        self.assert_plugin_not_measured(f"{PLUGIN_DIR} is not installed")

    def test_a_plugin_with_only_its_package_directory_installed_is_not_measured(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        (self.repo / PLUGIN_DIR).mkdir(parents=True)
        self.commit("over.js", JS_OVER_THE_LIMIT)
        self.assert_plugin_not_measured(f"{PLUGIN_DIR} is not installed")

    def commit_plugin_symlink(self) -> Path:
        entry = self.repo / PLUGIN_ENTRY
        entry.parent.mkdir(parents=True)
        entry.symlink_to("../../actual-rules/pbp.mjs")
        self.git("add", "-f", PLUGIN_ENTRY)
        self.git("commit", "-qm", "commit the plugin symlink")
        target = entry.resolve()
        target.parent.mkdir(parents=True)
        target.write_text(FIXTURE_PLUGIN)
        return target

    def test_a_committed_symlink_to_an_installed_plugin_is_loaded(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        target = self.commit_plugin_symlink()
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)

        target.unlink()
        self.assert_plugin_not_measured(f"{PLUGIN_DIR} is not installed")

    def test_a_committed_symlink_to_a_committed_plugin_is_loaded_from_head(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        target = self.commit_plugin_symlink()
        self.git("add", "-f", str(target.relative_to(self.repo)))
        self.git("commit", "-qm", "commit the linked plugin")
        self.commit("over.js", JS_OVER_THE_LIMIT)
        target.unlink()
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)

    def test_a_committed_plugin_through_a_directory_symlink_is_loaded_from_head(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        entry = self.repo / PLUGIN_ENTRY
        target = entry.parent / "real/impl.mjs"
        target.parent.mkdir(parents=True)
        target.write_text(FIXTURE_PLUGIN)
        entry.symlink_to("linked/impl.mjs")
        (entry.parent / "linked").symlink_to("real", target_is_directory=True)
        self.git("add", "-f", PLUGIN_DIR)
        self.git("commit", "-qm", "commit the plugin through a directory symlink")
        self.commit("over.js", JS_OVER_THE_LIMIT)
        target.write_text(FIXTURE_PLUGIN.replace("23", "24"))
        for installed in (True, False):
            with self.subTest(installed=installed):
                if not installed:
                    target.unlink()
                result = self.run_action()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)

    def test_a_committed_directory_link_preserves_the_plugin_package(self):
        self.commit_rules_plugin_config({"pbp": f"{PLUGIN_DIR}/src/pbp.mjs"})
        package = self.repo / "packages/rules"
        (package / "src").mkdir(parents=True)
        (package / "src/pbp.mjs").write_text('export { default } from "../shared.mjs";')
        shared = package / "shared.mjs"
        shared.write_text(FIXTURE_PLUGIN)
        link = self.repo / PLUGIN_DIR
        link.parent.mkdir(parents=True)
        link.symlink_to("../../../packages/rules", target_is_directory=True)
        self.git("add", "-f", PLUGIN_DIR, "packages/rules")
        self.git("commit", "-qm", "commit the linked plugin package")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.commit("over.js", JS_OVER_THE_LIMIT)
        shared.write_text(FIXTURE_PLUGIN.replace("23", "24"))
        for installed in (True, False):
            with self.subTest(installed=installed):
                if not installed:
                    shared.unlink()
                result = self.run_action()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)

    def test_an_installed_plugin_symlink_is_loaded_beside_an_archived_plugin(self):
        sibling = f"{PLUGIN_DIR}/sibling.mjs"
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY, "other": sibling})
        self.commit_plugin_symlink()
        (self.repo / sibling).write_text(FIXTURE_PLUGIN.replace('name: "pbp"', 'name: "other"'))
        self.git("add", "-f", sibling)
        self.git("commit", "-qm", "commit a sibling plugin")
        self.commit("over.js", JS_OVER_THE_LIMIT)
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)

    def test_an_installed_plugin_through_a_directory_link_beside_an_archived_plugin(self):
        installed_entry = f"{PLUGIN_DIR}/installed/other.mjs"
        self.commit_rules_plugin_config({"pbp": f"{PLUGIN_DIR}/src/pbp.mjs", "other": installed_entry})
        self.commit(".gitignore", "node_modules/\npackages/live/\n")
        package = self.repo / "packages/rules"
        (package / "src").mkdir(parents=True)
        revision_entry = package / "src/pbp.mjs"
        revision_entry.write_text(FIXTURE_PLUGIN)
        (package / "installed").symlink_to("../live/cache/../modules", target_is_directory=True)
        link = self.repo / PLUGIN_DIR
        link.parent.mkdir(parents=True)
        link.symlink_to("../../../packages/rules", target_is_directory=True)
        self.git("add", "-f", PLUGIN_DIR, "packages/rules")
        self.git("commit", "-qm", "commit the linked plugin package")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.commit("over.js", JS_OVER_THE_LIMIT)
        live_install = self.repo / "packages/live"
        live_entry = live_install / "modules/other.mjs"
        (live_install / "cache").mkdir(parents=True)
        live_entry.parent.mkdir()
        live_entry.write_text(FIXTURE_PLUGIN.replace('name: "pbp"', 'name: "other"'))
        revision_entry.unlink()

        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            "nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout, result.stderr
        )
        self.assertFalse(revision_entry.exists())
        live_entry.unlink()
        self.assert_plugin_not_measured(f"{PLUGIN_DIR}/installed is not installed")

    def test_missing_plugin_directories_are_reported_once_each(self):
        other_dir = "tools/node_modules/other-rules"
        self.commit_rules_plugin_config(
            {
                "pbp": PLUGIN_ENTRY,
                "sibling": f"{PLUGIN_DIR}/sibling.mjs",
                "other": f"{other_dir}/index.mjs",
            }
        )
        self.commit("over.js", JS_OVER_THE_LIMIT)
        self.assert_plugin_not_measured(f"{PLUGIN_DIR}, {other_dir} are not installed")

    def test_an_installed_plugin_is_resolved_in_working_tree_mode(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        entry = self.repo / PLUGIN_ENTRY
        entry.parent.mkdir(parents=True)
        entry.write_text(FIXTURE_PLUGIN)
        (self.repo / "over.js").write_text(JS_OVER_THE_LIMIT)  # uncommitted: no HEAD argument
        skill = self.scratch / "skill"
        shutil.copytree(RUN.parent / "skill", skill)
        subprocess.run(["python3", str(RUN.parent / "oxlint.py"), str(skill)], check=True, capture_output=True)
        command = ["python3", str(skill / "scripts" / "measure_complexity.py"), self.base, "--check", "--over-only"]
        env = {
            **os.environ,
            "TMPDIR": str(self.scratch),
            "PBP_OXLINT_PLUGIN": str(RUN.parent.parent / "oxlint-rules" / "pbp.mjs"),
        }

        def measure() -> subprocess.CompletedProcess:
            return subprocess.run(command, cwd=self.repo, env=env, capture_output=True, text=True)

        result = measure()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)
        entry.unlink()
        result = measure()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PLUGIN_DIR} is not installed (run the package manager's install);", result.stdout)

    def assert_plugin_not_measured(self, note: str):
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f".oxlintrc.json: {note} (run the package manager's install);", result.stdout)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (over.js)", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_a_committed_plugin_under_node_modules_is_loaded_from_head(self):
        self.commit_rules_plugin_config({"pbp": PLUGIN_ENTRY})
        entry = self.repo / PLUGIN_ENTRY
        entry.parent.mkdir(parents=True)
        entry.write_text(FIXTURE_PLUGIN)
        self.git("add", "-f", PLUGIN_ENTRY)
        self.git("commit", "-qm", "commit the rules plugin")
        # The subdirectory config is measured first and uses a live plugin from the same node_modules.
        live_entry = entry.with_name("live.mjs")
        live_entry.write_text(FIXTURE_PLUGIN.replace("23", "24"))
        (self.repo / "apps").mkdir()
        self.commit(
            "apps/.oxlintrc.json",
            json.dumps(
                {
                    "jsPlugins": [{"name": "pbp", "specifier": f"../{PLUGIN_DIR}/{live_entry.name}"}],
                    "rules": {"pbp/cognitive-complexity": ["error", {"max": 6}]},
                }
            ),
        )
        self.commit("apps/over.js", JS_OVER_THE_LIMIT.replace("nested", "installed"))
        self.commit("over.js", JS_OVER_THE_LIMIT)
        entry.unlink()
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 23, cyclomatic 6  OVER: cognitive 23 > 6 [lint: error]", result.stdout)
        self.assertIn("installed: cognitive 24, cyclomatic 6  OVER: cognitive 24 > 6 [lint: error]", result.stdout)
        self.assertFalse(entry.exists())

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
