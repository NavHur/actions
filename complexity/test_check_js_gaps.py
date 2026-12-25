"""`measure_complexity.py --check` on JS files a config scopes out, a rule crashes on, or oxlint cannot read.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

import json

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
