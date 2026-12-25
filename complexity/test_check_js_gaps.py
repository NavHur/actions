"""`measure_complexity.py --check` on JS files a config scopes out, a rule crashes on, or oxlint cannot read.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

import json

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
