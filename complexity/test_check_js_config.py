"""`measure_complexity.py --check` scores JS by its own rules: a repository's config, plugins and names hide nothing.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

import json

from test_check_js import JavaScriptCheckFixture, standalone_plugin
from test_check_js_gaps import CYCLOMATIC_21, NESTED

# Reports `REPORTED` of every function declaration or method, by the message sonarjs uses.
REPORTING_PLUGIN = """\
export default {
  meta: { name: "local" },
  rules: {
    "cognitive-complexity": {
      meta: { schema: false },
      create: (context) => {
        const report = (node) => context.report({
          node, message: "Refactor this function to reduce its Cognitive Complexity from 9 to the 3 allowed.",
        });
        return { REPORTED };
      },
    },
  },
};
"""
MODIFIED_7 = {"complexity": ["error", {"max": 7, "variant": "modified"}]}


class CheckConfiguredJavaScript(JavaScriptCheckFixture):
    def configure(self, **config) -> None:
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))

    def configure_plugin(self, source: str | bytes, options: object = "error", **config) -> None:
        plugin = self.repo / "plugin.mjs"
        plugin.write_bytes(source if isinstance(source, bytes) else source.encode())
        rules = {"local/cognitive-complexity": options}
        self.configure(jsPlugins=[{"name": "local", "specifier": "./plugin.mjs"}], rules=rules, **config)
        self.git("add", "plugin.mjs", ".oxlintrc.json")
        self.git("commit", "-qm", "plugin")

    def assert_fails_with(self, *lines: str) -> str:
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)
        for line in lines:
            self.assertIn(line, result.stdout)
        return result.stdout

    def test_a_complexity_rule_turned_off_or_loosened_still_scores(self):
        (self.repo / "b.js").write_text(CYCLOMATIC_21)
        off = {"complexity": "off"}
        for config in (
            {"rules": off},
            {"rules": {"eslint/complexity": ["off", {"max": 1}]}},
            {"overrides": [{"files": ["*.js"], "rules": off}]},
            {"rules": {"complexity": ["error", {"max": 16, "variant": "modified"}]}},
        ):
            with self.subTest(config=config):
                self.configure(**config)
                self.assert_fails_with("b.js:1 flat: cyclomatic 21 > 16 [lint passes]")

    def test_a_cognitive_rule_turned_off_or_replaced_still_scores(self):
        (self.repo / "b.js").write_text(NESTED)
        for options in ("off", "error"):
            with self.subTest(options=options):
                self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", ""), options)
                self.assert_fails_with("b.js:1 deep: cognitive 15 > 8 [lint passes]")

    def test_a_name_that_reads_like_a_score_does_not_replace_it(self):
        for name in ("'complexity of 1'", "['complexity of `1` ` complexity of 2']", "['a\\ncomplexity of 1']"):
            with self.subTest(name=name):
                (self.repo / "b.js").write_text(
                    f"export const o = {{\n{name}{NESTED.removeprefix('function deep')}}};\n"
                )
                self.assert_fails_with("cognitive 15 > 8", "cyclomatic 6")

    def test_only_a_node_modules_directory_is_left_out(self):
        for directory in ("my_node_modules", "node_modules"):
            (self.repo / directory).mkdir()
            (self.repo / directory / "b.js").write_text(CYCLOMATIC_21)
        output = self.assert_fails_with("my_node_modules/b.js:1 flat: cyclomatic 21 > 16")
        self.assertIn("in 1 changed source files", output)

    def test_a_stricter_repository_limit_counts_where_it_applies(self):
        self.configure(
            rules={"complexity": ["error", {"max": 18}]}, overrides=[{"files": ["src/**"], "rules": MODIFIED_7}]
        )
        (self.repo / "src").mkdir()
        body = "\n".join(["  if (a) return 1;"] * 9)
        for name in ("b.js", "src/c.js"):
            (self.repo / name).write_text(f"function f(a) {{\n{body}\n}}\n")
        output = self.assert_fails_with("src/c.js:1 f: cognitive 9 > 8; cyclomatic 10 > 7 [lint: error]")
        self.assertNotIn("b.js:1 f: cognitive 9 > 8; cyclomatic", output)

    def test_a_stricter_limit_of_the_repositorys_own_plugin_counts(self):
        self.configure_plugin(standalone_plugin(), ["error", {"max": 1}])
        next_function = "function g(a) { if (a) return 1; }"
        (self.repo / "b.js").write_text(f"function f(a) {{ if (a) {{ if (a.b) return 1; }} }} {next_function}\n")
        output = self.assert_fails_with("b.js:1 f: cognitive 3 > 1 [lint: error]")
        self.assertNotIn(" g: cognitive 1,", output.split("Result:")[1])

    def test_a_rule_that_reports_only_a_name_or_an_arrow_flags_that_function(self):
        (self.repo / "b.js").write_text(
            "function outer(a) {\n  if (a) return 1;\n}\nclass C {\n  ['m'](b) {\n    if (b) return 1;\n  }\n}\n"
            "const arrow = (c) =>\n  c ? 1 : 0;\nfunction next(d) { if (d) return 1; }\n"
        )
        cases = {
            "FunctionDeclaration(node) { if (node.id.name === 'outer') report(node.id); }": 1,
            "MethodDefinition(node) { report(node.key); }": 5,
            "ArrowFunctionExpression(node) { report(context.sourceCode.getTokenBefore(node.body)); }": 9,
            "FunctionDeclaration(node) { if (node.id.name === 'next') report(node.id); }": 11,
        }
        for reported, line in cases.items():
            with self.subTest(reported=reported):
                self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", reported))
                output = self.assert_fails_with("own cognitive rule rejects it")
                flagged = [row.split()[0] for row in output.splitlines() if row.endswith("rejects it [lint: error]")]
                self.assertIn(f"b.js:{line}", flagged, output)
                self.assertEqual(len(flagged), 2, output)  # its row in the list, and in the summary

    def test_a_report_on_a_property_name_flags_its_function_and_leaves_other_files_measured(self):
        self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", "Property(node) { report(node.key); }"))
        (self.repo / "b.js").write_text(
            "function outer() {\n  return {\n    foo: function (a) { if (a) return 1; },\n  };\n}\n"
        )
        (self.repo / "c.js").write_text("function other() { return 1; }\n")
        self.assert_fails_with("b.js:3 foo: cognitive not scored, but the repository's own cognitive rule rejects it")

    def test_a_report_on_a_returning_arrows_token_fails_an_edit_to_its_first_line(self):
        reported = (
            "ArrowFunctionExpression(node) { if (node.body.type === 'ArrowFunctionExpression') "
            "report(context.sourceCode.getTokenBefore(node.body, { filter: (token) => token.value === '=>' })); }"
        )
        self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", reported))
        source = "const f = a =>\n  (b) => a + b;\n"
        (self.repo / "b.js").write_text(source)
        self.git("add", "b.js")
        self.git("commit", "-qm", "curried")
        (self.repo / "b.js").write_text(source.replace("const f", "const g"))
        self.assert_fails_with("b.js:1 <anonymous>: cognitive not scored, but the repository's own cognitive rule")

    def test_a_property_value_after_unicode_space_or_in_parentheses_is_still_matched(self):
        self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", "Property(node) { report(node.key); }"))
        spaced, grouped = "\u00a0function (a) { return a; }", " (function (a) { return a; })"
        for value, name in ((spaced, "foo"), (grouped, "<anonymous>")):
            with self.subTest(value=value):
                (self.repo / "b.js").write_text(f"export const o = {{ foo:{value} }};\n")
                (self.repo / "c.js").write_text("function other() { return 1; }\n")
                self.assert_fails_with(f"b.js:1 {name}: cognitive not scored")

    def test_a_config_that_is_not_utf8_keeps_every_score(self):
        (self.repo / "app").mkdir()
        (self.repo / "app/.oxlintrc.json").write_text("{}")
        (self.repo / ".oxlintrc.json").write_bytes(b"{\xff}")
        for name in ("b.js", "app/c.js"):
            (self.repo / name).write_text(CYCLOMATIC_21)
        uncommitted = self.check()
        self.git("add", ".")
        self.git("commit", "-qm", "bad config")
        for result in (uncommitted, self.check("HEAD~1", "HEAD")):
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("the config is not UTF-8", result.stdout, result.stderr)
            self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout)
            self.assertIn("b.js:1 flat: cyclomatic 21 > 16", result.stdout)
            self.assertIn("app/c.js:1 flat: cyclomatic 21 > 16", result.stdout)

    def test_a_carriage_return_ends_a_line_comment_in_the_config(self):
        config = b'{// limits\r"rules": {"complexity": ["error", 1]} // end\r\n}\n'
        (self.repo / ".oxlintrc.json").write_bytes(config)
        (self.repo / "b.js").write_text("function f(a) { if (a) return 1; }\n")
        uncommitted = self.check()
        self.git("add", ".")
        self.git("commit", "-qm", "carriage return")
        for result in (uncommitted, self.check("HEAD~1", "HEAD")):
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("cyclomatic 2 > 1 [lint: error]", result.stdout, result.stderr)

    def test_a_nested_functions_verdict_fails_only_an_edit_inside_it(self):
        reported = "FunctionDeclaration(node) { if (node.id.name === 'inner') report(node.id); }"
        self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", reported))
        source = "function outer(a) {\n  function inner(b) {\n    return b;\n  }\n  return inner(a);\n}\n"
        (self.repo / "b.js").write_text(source)
        self.git("add", "b.js")
        self.git("commit", "-qm", "nested")
        (self.repo / "b.js").write_text(source.replace("inner(a)", "inner(a) + 1"))
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)
        (self.repo / "b.js").write_text(source.replace("return b;", "return b + 1;"))
        self.assert_fails_with("b.js:2 inner: cognitive not scored")

    def test_a_flagged_line_without_a_scored_function_leaves_the_file_unmeasured(self):
        self.configure_plugin(REPORTING_PLUGIN.replace("REPORTED", "Program(node) { report(node.body[0]); }"))
        (self.repo / "b.js").write_text("const limit = 1;\nfunction f(a) { if (a) return 1; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (b.js)", result.stdout)
        self.assertIn("rule reported b.js:1, where no function was scored", result.stdout)


if __name__ == "__main__":
    import unittest

    unittest.main()
