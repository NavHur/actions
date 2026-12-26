"""`measure_complexity.py --check` on JS files a repository rule crashes on or oxlint cannot read.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

from test_check_js import JavaScriptCheckFixture

CRASHING_PLUGIN = """\
export default {
  meta: { name: "local" },
  rules: {
    "cognitive-complexity": {
      meta: { schema: false },
      create: () => ({ Program() { throw new Error("boom"); } }),
    },
  },
};
"""
# Accepts no `max` but 0, so the repository's own options stop its lint.
ZERO_ONLY_PLUGIN = CRASHING_PLUGIN.replace(
    "schema: false", 'schema: [{ type: "object", properties: { max: { enum: [0] } } }]'
)
SPAN = {"offset": 0, "length": 28, "line": 1}
NESTED = "function deep(a) {\n" + "  if (a) {\n" * 5 + "    return 1;\n" + "  }\n" * 5 + "  return 0;\n}\n"
CASES = "\n".join(f"    case {n}: return {n};" for n in range(20))
CYCLOMATIC_21 = f"function flat(a) {{\n  switch (a) {{\n{CASES}\n  }}\n}}\n"


class CheckJavaScriptGaps(JavaScriptCheckFixture):
    def configure(self, config: dict) -> None:
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))

    def configure_plugin(self, source: str) -> None:
        (self.repo / "plugin.mjs").write_text(source)
        rules = {"local/cognitive-complexity": ["error", {"max": 3}]}
        self.configure({"jsPlugins": [{"name": "local", "specifier": "./plugin.mjs"}], "rules": rules})
        self.git("add", ".")
        self.git("commit", "-qm", "plugin")

    def test_a_crashing_repository_rule_leaves_its_file_unmeasured(self):
        self.configure_plugin(CRASHING_PLUGIN)
        (self.repo / "a.js").write_text("function f(a) { return a ? 1 : 0; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)
        self.assertIn("Error: boom", result.stdout)
        self.assertIn("L1-1 f: cognitive 1", result.stdout)
        self.assertNotIn("lint passes", result.stdout)
        self.assertNotIn("UNPARSED", result.stdout)

    def test_rejected_rule_options_leave_only_their_group_unmeasured(self):
        self.configure_plugin(ZERO_ONLY_PLUGIN)
        (self.repo / "b.js").write_text("function f(a) { return a ? 1 : 0; }\n")
        (self.repo / "z").mkdir()
        (self.repo / "z/.oxlintrc.json").write_text("{}")
        (self.repo / "z/c.js").write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout)
        self.assertIn("Options validation failed", result.stdout)
        self.assertIn("L1-1 f: cognitive 1", result.stdout)
        self.assertIn("z/c.js:1 flat: cyclomatic 21 > 16", result.stdout)

    def test_an_override_without_files_leaves_only_its_group_unmeasured(self):
        self.configure({"overrides": [{"rules": {"complexity": "off"}}]})
        (self.repo / "app").mkdir()
        (self.repo / "app/.oxlintrc.json").write_text("{}")
        for name in ("b.js", "app/c.js"):
            (self.repo / name).write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout)
        self.assertIn("app/c.js:1 flat: cyclomatic 21 > 16", result.stdout)

    def test_a_config_that_cannot_be_read_as_one_keeps_every_score(self):
        (self.repo / "app").mkdir()
        (self.repo / "app/.oxlintrc.json").write_text("{}")
        for name in ("b.js", "app/c.js"):
            (self.repo / name).write_text(CYCLOMATIC_21)
        rule = {"complexity": "error"}
        for text, reason in (
            ("", "invalid JSON"),
            ("[]", "the config is not an object"),
            ('{"rules": null}', "`rules` is not an object"),
            ('{"overrides": {}}', "`overrides` is not a list"),
            ('{"overrides": [3]}', "an override is not an object"),
            ('{"overrides": [{"rules": []}]}', "`rules` is not an object"),
            (json.dumps({"rules": rule, "jsPlugins": None}), "`jsPlugins` is not a list"),
            (json.dumps({"rules": rule, "jsPlugins": [3]}), "a `jsPlugins` entry"),
            (json.dumps({"rules": rule, "jsPlugins": [{"specifier": 3}]}), "a `jsPlugins` entry"),
            (json.dumps({"rules": rule, "jsPlugins": [{"name": [], "specifier": "x"}]}), "a `jsPlugins` entry"),
        ):
            with self.subTest(text=text):
                (self.repo / ".oxlintrc.json").write_text(text)
                result = self.check()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(reason, result.stdout)
                self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout)
                self.assertIn("b.js:1 flat: cyclomatic 21 > 16", result.stdout)
                self.assertIn("app/c.js:1 flat: cyclomatic 21 > 16", result.stdout)

    def test_a_config_deleted_from_the_working_tree_is_not_read(self):
        self.configure({"rules": {"complexity": ["error", {"max": 1}]}})
        self.git("add", ".")
        self.git("commit", "-qm", "config")
        (self.repo / ".oxlintrc.json").unlink()
        (self.repo / "b.js").write_text("function f() { return 0; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Config: (no .oxlintrc.json)", result.stdout)

    def test_files_without_functions_are_listed_and_pass(self):
        (self.repo / "constants.js").write_text("export const LIMIT = 6;\n")
        (self.repo / "constants.py").write_text("LIMIT = 6\n")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("UNSCORED: 2 changed file(s) got no scores (constants.js, constants.py);", result.stdout)

    def test_files_oxlint_itself_skips_are_unmeasured(self):
        for name in ("a.js", "one.min.js", "b.js", "two.min.js", "c.js"):
            (self.repo / name).write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 2 changed file(s) not measured (one.min.js, two.min.js)", result.stdout)
        self.assertIn("oxlint itself skipped one.min.js, two.min.js (as it does *.min.js); mark", result.stdout)

    def test_symlinks_hold_no_code_in_any_revision(self):
        (self.repo / "package").mkdir()
        (self.repo / "package/b.js").write_text("function f(a) { return a; }\n")
        (self.repo / "chart.js").symlink_to("package", target_is_directory=True)
        (self.repo / "link.js").symlink_to("a.js")
        untracked = self.check()
        self.git("add", ".")
        self.git("commit", "-qm", "links")
        for revision in (("HEAD~1",), ("HEAD~1", "HEAD"), ("EMPTY", "HEAD")):
            with self.subTest(revision=revision):
                result = self.check(*revision)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("link.js", result.stdout)
                self.assertNotIn("chart.js", result.stdout)
        self.assertEqual(untracked.returncode, 0, untracked.stdout + untracked.stderr)
        self.assertNotIn("link.js", untracked.stdout)

    def test_a_rejected_built_in_option_keeps_the_scores_and_the_other_languages(self):
        self.configure({"rules": {"complexity": ["error", {"max": "ten"}]}})
        (self.repo / "b.js").write_text("function f(a) { return a ? 1 : 0; }\n")
        (self.repo / "c.py").write_text("LIMIT = 6\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout)
        self.assertIn("the repository's own lint failed after scoring: oxlint did not return JSON", result.stdout)
        self.assertIn("L1-1 f: cognitive", result.stdout)
        self.assertIn("UNSCORED: 1 changed file(s) got no scores (c.py);", result.stdout)

    def fake_oxlint(self, diagnostics: list[dict], extra_files_read: int = 0) -> Path:
        """Scripts of a skill whose oxlint answers every run with `diagnostics`."""
        skill = Path(tempfile.mkdtemp(prefix="pbp-fake-skill-"))
        self.addCleanup(shutil.rmtree, skill)
        shutil.copytree(self.skill / "scripts", skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(self.skill / "node_modules/@navhur", skill / "node_modules/@navhur")
        binary = skill / "node_modules/.bin/oxlint"
        binary.parent.mkdir()
        binary.write_text(
            f"#!{sys.executable}\nimport json, sys\n"
            f"print(json.dumps({{'diagnostics': {diagnostics!r}, "
            f"'number_of_files': len(sys.argv[5:]) + {extra_files_read}}}))\n"
        )
        binary.chmod(0o755)
        (self.repo / "b.js").write_text("function f(a) { return a; }\n")
        return skill / "scripts"

    def assert_group_unmeasured(self, scripts: Path, reason: str) -> str:
        result = self.check(scripts=scripts)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout, result.stderr)
        self.assertIn(reason, result.stdout)
        return result.stdout

    def test_a_count_of_more_files_than_given_leaves_the_group_unmeasured(self):
        self.assert_group_unmeasured(self.fake_oxlint([], extra_files_read=1), "oxlint reports reading 2 of 1 file(s)")

    def test_an_error_in_a_file_oxlint_was_not_given_leaves_the_group_unmeasured(self):
        error = {"severity": "error", "message": "boom", "filename": "/outside/x.js"}
        self.assert_group_unmeasured(self.fake_oxlint([error]), "outside/x.js, not given to it: boom")

    def test_an_unusable_score_leaves_the_group_unmeasured(self):
        score = {"code": "eslint(complexity)", "message": "complexity of 1", "labels": [{"span": SPAN}]}
        for broken, reason in (
            ({**score, "filename": "../outside/x.js"}, "outside/x.js, not given to it"),
            ({**score, "filename": "b.js", "message": "function `complexity of 1` is odd"}, "no cyclomatic score"),
            ({**score, "filename": "b.js", "labels": []}, "gave no position in b.js"),
        ):
            with self.subTest(reason=reason):
                self.assert_group_unmeasured(self.fake_oxlint([broken]), reason)

    def test_an_error_naming_no_file_gives_the_group_up_without_partial_notes(self):
        crash = {"severity": "error", "message": "Error running JS plugin: boom", "filename": "b.js"}
        scripts = self.fake_oxlint([crash, {"severity": "error", "message": "mystery"}])
        output = self.assert_group_unmeasured(scripts, "(no .oxlintrc.json): mystery; 1 file(s) not measured")
        self.assertNotIn("a lint rule crashed", output)

    def test_a_scoring_rule_that_crashes_leaves_its_file_unmeasured(self):
        crash = {"severity": "error", "message": "Error running JS plugin: boom", "filename": "b.js"}
        self.assert_group_unmeasured(self.fake_oxlint([crash]), "a lint rule crashed on b.js: Error running JS plugin")

    def test_a_file_that_is_not_utf8_is_listed_as_unparsed(self):
        (self.repo / "latin1.js").write_bytes(b"// \xe9\nfunction f() {}\n")
        (self.repo / "b.js").write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertIn("UNPARSED: 1 changed file(s) do not parse (latin1.js);", result.stdout, result.stderr)
        self.assertIn("b.js:1 flat: cyclomatic 21 > 16", result.stdout)


GODOT_GUARD_WITH_BROKEN_CHECK = """\
import json, sys
if sys.argv[1] == "--version":
    print("godot-guard 0.8.0")
elif sys.argv[1] == "complexity":
    score = {"name": "f", "line": 1, "end_line": 2, "cognitive": 1, "cyclomatic": 1}
    print(json.dumps({path: [score] for path in sys.argv[3:] if path.endswith(".gd")}))
else:
    sys.exit("broken config")
"""


class CheckGDScriptGaps(JavaScriptCheckFixture):
    def test_scores_stay_when_the_repository_limits_cannot_be_read(self):
        guard = self.repo / ".venv/bin/godot-guard"
        guard.parent.mkdir(parents=True)
        guard.write_text(f"#!{sys.executable}\n{GODOT_GUARD_WITH_BROKEN_CHECK}")
        guard.chmod(0o755)
        (self.repo / ".gitignore").write_text(".venv\n")
        (self.repo / "b.gd").write_text("func f():\n\treturn 0\n")
        with mock.patch.dict(os.environ, {"PBP_GODOT_GUARD": ""}):
            without_config = self.check()
            (self.repo / ".godot-guard.yml").write_text("limits: {}\n")
            result = self.check()
        self.assertEqual(without_config.returncode, 0, without_config.stdout + without_config.stderr)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.gd)", result.stdout)
        self.assertIn("no godot-guard verdicts on .godot-guard.yml", result.stdout)
        self.assertIn("L1-2 f: cognitive 1", result.stdout)
