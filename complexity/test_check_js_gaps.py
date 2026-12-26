"""`measure_complexity.py --check` on JS files a config scopes out, a rule crashes on, or oxlint cannot read.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

import json
import os
import sys
from unittest import mock

from test_check_js import JavaScriptCheckFixture, standalone_plugin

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
ENFORCED_ONLY_PLUGIN = """\
export default {
  meta: { name: "local" },
  rules: {
    "cognitive-complexity": {
      meta: { schema: false },
      create: (context) => ({
        FunctionDeclaration(node) {
          if (context.options[0].max !== 0) throw new Error("boom-enforced");
          context.report({ node: node.id, message: "`f` has cognitive complexity 5, above the limit of 0." });
        },
      }),
    },
  },
};
"""
# Accepts only the scoring run's max of 0, so the repository's own options stop its second run.
ZERO_ONLY_PLUGIN = ENFORCED_ONLY_PLUGIN.replace(
    "schema: false", 'schema: [{ type: "object", properties: { max: { enum: [0] } } }]'
)
SONARJS_STAND_IN = """\
export default {
  meta: { name: "sonarjs" },
  rules: {
    "cognitive-complexity": {
      meta: { schema: [{ type: "integer" }] },
      create: (context) => ({
        FunctionDeclaration(node) {
          context.report({ node: node.id, message: "`deep` has cognitive complexity 15, above the limit of 0." });
        },
      }),
    },
  },
};
"""
NESTED = "function deep(a) {\n" + "  if (a) {\n" * 5 + "    return 1;\n" + "  }\n" * 5 + "  return 0;\n}\n"
CASES = "\n".join(f"    case {n}: return {n};" for n in range(20))
CYCLOMATIC_21 = f"function flat(a) {{\n  switch (a) {{\n{CASES}\n  }}\n}}\n"


class CheckJavaScriptGaps(JavaScriptCheckFixture):
    def configure(self, config: dict) -> None:
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))

    def test_an_override_leaves_its_excluded_files_measured(self):
        off = {"files": ["*.js"], "excludeFiles": ["b.js"], "rules": {"complexity": "off"}}
        self.configure({"rules": {"complexity": ["error", 18]}, "overrides": [off]})
        for name in ("b.js", "c.js"):
            (self.repo / name).write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("b.js:1 flat: cyclomatic 21 > 16 [lint: error]", result.stdout)
        self.assertNotIn("c.js:1 flat", result.stdout)

    def test_an_override_that_only_turns_complexity_off_keeps_the_default_elsewhere(self):
        self.configure({"overrides": [{"files": ["*.test.js"], "rules": {"complexity": "off"}}]})
        for name in ("b.js", "b.test.js"):
            (self.repo / name).write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("b.js:1 flat: cyclomatic 21 > 16", result.stdout)
        self.assertNotIn("b.test.js:1 flat", result.stdout)

    def test_an_override_that_only_turns_the_cognitive_rule_off_keeps_the_default_elsewhere(self):
        self.install_config()
        plugins = json.loads((self.repo / ".oxlintrc.json").read_text())["jsPlugins"]
        rules = {"pbp/cognitive-complexity": "off"}
        for name in ("b.js", "b.test.js"):
            (self.repo / name).write_text(NESTED)
        scopes = ({"files": ["*.test.js"]}, {"files": ["*.js"], "excludeFiles": ["b.js"]})
        for scope in scopes:
            with self.subTest(scope=scope):
                self.configure({"jsPlugins": plugins, "overrides": [{**scope, "rules": rules}]})
                result = self.check()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("b.js:1 deep: cognitive 15 > ", result.stdout)
                self.assertNotIn("b.test.js:1 deep", result.stdout)

    def test_a_cognitive_rule_set_only_in_overrides_scores_the_other_files(self):
        plugin = (self.skill / "node_modules/@navhur/oxlint-rules/pbp.mjs").as_posix()
        (self.repo / "src").mkdir()
        for name in ("b.js", "b.test.js", "src/c.js"):
            (self.repo / name).write_text(NESTED)
        off = {"files": ["*.test.js"], "rules": {"local/cognitive-complexity": "off"}}
        on = {"files": ["src/**"], "rules": {"local/cognitive-complexity": ["error", {"max": 6}]}}
        named = {"name": "local", "specifier": plugin}
        # The string entry registers its own name, `pbp`, which a default pbp plugin beside it would repeat.
        (self.repo / "own.mjs").write_bytes(standalone_plugin())
        for plugins in ([named], ["./own.mjs", named]):
            for overrides in ([off], [off, on], [on, off]):
                with self.subTest(plugins=len(plugins), overrides=overrides):
                    self.configure({"jsPlugins": plugins, "overrides": overrides})
                    result = self.check()
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn("b.js:1 deep: cognitive 15 > ", result.stdout)
                    self.assertIn("src/c.js:1 deep: cognitive 15 > ", result.stdout)
                    self.assertNotIn("b.test.js:1 deep", result.stdout)

    def configure_two_rules(self, overrides: list) -> None:
        for name in ("one", "two"):
            (self.repo / f"{name}.mjs").write_bytes(standalone_plugin())
        plugins = [{"name": name, "specifier": f"./{name}.mjs"} for name in ("one", "two")]
        self.configure({"jsPlugins": plugins, "overrides": overrides})

    def test_turning_off_another_cognitive_rule_keeps_the_one_an_earlier_override_enabled(self):
        on = {"files": ["src/**"], "rules": {"one/cognitive-complexity": ["error", {"max": 6}]}}
        off = {"files": ["src/legacy/**"], "rules": {"two/cognitive-complexity": "off"}}
        self.configure_two_rules([on, off])
        (self.repo / "src/legacy").mkdir(parents=True)
        (self.repo / "src/legacy/d.js").write_text(NESTED)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("src/legacy/d.js:1 deep: cognitive 15 > 6 [lint: error]", result.stdout)

    def test_an_earlier_off_override_does_not_choose_the_rule_for_other_files(self):
        off = {"files": ["*.test.js"], "rules": {"one/cognitive-complexity": "off"}}
        on = {"files": ["src/**"], "rules": {"two/cognitive-complexity": ["error", {"max": 6}]}}
        self.configure_two_rules([off, on])
        (self.repo / "b.js").write_text(NESTED)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("b.js:1 deep: cognitive 15 > ", result.stdout)
        self.assertIn("config sets `two/cognitive-complexity` only in overrides", result.stdout)

    def turn_off_aliased_rule(self, specifier: str) -> None:
        (self.repo / specifier).write_text(SONARJS_STAND_IN)
        off = {"files": ["*.test.js"], "rules": {"sonar/cognitive-complexity": "off"}}
        self.configure({"jsPlugins": [{"name": "sonar", "specifier": specifier}], "overrides": [off]})
        (self.repo / "b.js").write_text(NESTED)

    def test_an_aliased_sonarjs_rule_turned_off_still_scores_the_other_files(self):
        self.turn_off_aliased_rule("./eslint-plugin-sonarjs.mjs")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("b.js:1 deep: cognitive 15 > ", result.stdout)

    def test_rejected_rule_options_leave_only_their_group_unmeasured(self):
        self.turn_off_aliased_rule("./unrecognized.mjs")
        (self.repo / "z").mkdir()
        (self.repo / "z/.oxlintrc.json").write_text("{}")
        (self.repo / "z/c.js").write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 2 changed file(s) not measured (b.js, unrecognized.mjs)", result.stdout)
        self.assertIn("Options validation failed", result.stdout)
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

    def test_a_complexity_rule_off_and_on_in_overrides_keeps_the_default_elsewhere(self):
        off = {"files": ["*.test.js"], "rules": {"complexity": "off"}}
        on = {"files": ["src/**"], "rules": {"complexity": ["warn", {"max": 10}]}}
        self.configure({"overrides": [off, on]})
        (self.repo / "b.js").write_text(CYCLOMATIC_21)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("b.js:1 flat: cyclomatic 21 > 16", result.stdout)

    def test_a_rule_that_crashes_only_on_the_repository_options_fails_the_check(self):
        (self.repo / "plugin.mjs").write_text(ENFORCED_ONLY_PLUGIN)
        rules = {"local/cognitive-complexity": ["error", {"max": 3}]}
        self.configure({"jsPlugins": [{"name": "local", "specifier": "./plugin.mjs"}], "rules": rules})
        self.git("add", ".")
        self.git("commit", "-qm", "plugin")
        (self.repo / "a.js").write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)
        self.assertIn("boom-enforced", result.stdout)
        self.assertNotIn("lint passes", result.stdout)
        self.assertIn("L1-1 f: cognitive 5", result.stdout)

    def test_scores_survive_when_the_repository_options_are_rejected(self):
        (self.repo / "plugin.mjs").write_text(ZERO_ONLY_PLUGIN)
        rules = {"local/cognitive-complexity": ["error", {"max": 3}]}
        self.configure({"jsPlugins": [{"name": "local", "specifier": "./plugin.mjs"}], "rules": rules})
        self.git("add", ".")
        self.git("commit", "-qm", "plugin")
        (self.repo / "a.js").write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)
        self.assertIn("L1-1 f: cognitive 5", result.stdout)

    def test_files_without_scores_are_listed_and_pass(self):
        self.install_config()
        plugins = json.loads((self.repo / ".oxlintrc.json").read_text())["jsPlugins"]
        off = {"complexity": "off", "pbp/cognitive-complexity": "off"}
        (self.repo / "constants.js").write_text("export const LIMIT = 6;\n")
        (self.repo / "constants.py").write_text("LIMIT = 6\n")
        (self.repo / "b.test.js").write_text(CYCLOMATIC_21)
        for scope in ({"rules": off}, {"overrides": [{"files": ["*.test.js"], "rules": off}]}):
            with self.subTest(scope=scope):
                self.configure({"jsPlugins": plugins, **scope})
                result = self.check()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(
                    "UNSCORED: 3 changed file(s) got no scores (b.test.js, constants.js, constants.py);", result.stdout
                )

    def test_files_that_ignore_patterns_hide_are_unmeasured(self):
        self.configure({"ignorePatterns": ["hidden*"]})
        for name in ("a.js", "b.js", "hidden1.js", "c.js", "hidden2.js"):
            (self.repo / name).write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 2 changed file(s) not measured (hidden1.js, hidden2.js)", result.stdout)
        self.assertIn("oxlint left out hidden1.js, hidden2.js: hidden by `ignorePatterns`", result.stdout)

    def test_a_minified_file_oxlint_skips_is_not_blamed_on_the_config_alone(self):
        (self.repo / "lib.min.js").write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (lib.min.js)", result.stdout)
        self.assertIn(
            "or skipped by oxlint itself (as *.min.js is); mark a deliberate one `complexity-exempt`", result.stdout
        )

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

    def fake_oxlint(self, diagnostics: list[dict], extra_files_read: int = 0) -> None:
        """A repository oxlint that answers every run with `diagnostics`."""
        binary = self.repo / "node_modules/.bin/oxlint"
        binary.parent.mkdir(parents=True)
        binary.write_text(
            f"#!{sys.executable}\nimport json, sys\n"
            f"print(json.dumps({{'diagnostics': {diagnostics!r}, "
            f"'number_of_files': len(sys.argv[5:]) + {extra_files_read}}}))\n"
        )
        binary.chmod(0o755)
        (self.repo / "b.js").write_text("function f(a) { return a; }\n")

    def assert_group_unmeasured(self, reason: str) -> str:
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout, result.stderr)
        self.assertIn(reason, result.stdout)
        return result.stdout

    def test_a_count_of_more_files_than_given_leaves_the_group_unmeasured(self):
        self.fake_oxlint([], extra_files_read=1)
        self.assert_group_unmeasured("oxlint reports reading 2 of 1 file(s)")

    def test_an_error_in_a_file_oxlint_was_not_given_leaves_the_group_unmeasured(self):
        self.fake_oxlint([{"severity": "error", "message": "boom", "filename": "/outside/x.js"}])
        self.assert_group_unmeasured("outside/x.js, not given to it: boom")

    def test_a_score_for_a_file_oxlint_was_not_given_leaves_the_group_unmeasured(self):
        score = {"message": "complexity of 1", "labels": [{"span": {}}], "filename": "../outside/x.js"}
        self.fake_oxlint([score])
        self.assert_group_unmeasured("outside/x.js, not given to it")

    def test_an_error_naming_no_file_gives_the_group_up_without_partial_notes(self):
        crash = {"severity": "error", "message": "Error running JS plugin: boom", "filename": "b.js"}
        self.fake_oxlint([crash, {"severity": "error", "message": "mystery"}])
        output = self.assert_group_unmeasured("(no .oxlintrc.json): mystery; 1 file(s) not measured")
        self.assertNotIn("a lint rule crashed", output)

    def test_a_crashing_rule_leaves_its_file_unmeasured(self):
        (self.repo / "plugin.mjs").write_text(CRASHING_PLUGIN)
        rules = {"local/cognitive-complexity": "error"}
        self.configure({"jsPlugins": [{"name": "local", "specifier": "./plugin.mjs"}], "rules": rules})
        self.git("add", ".")
        self.git("commit", "-qm", "plugin")
        (self.repo / "a.js").write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)
        self.assertIn("Error: boom", result.stdout)
        self.assertNotIn("UNPARSED", result.stdout)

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
