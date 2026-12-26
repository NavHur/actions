"""`measure_complexity.py --check` scores JS that a disable comment or `ignorePatterns` hides from the repository's lint.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js_hidden.py"
"""

from __future__ import annotations

import json

from test_check_js import JavaScriptCheckFixture
from test_check_js_gaps import CYCLOMATIC_21

LINT_ERRORS = {"complexity": ["error", {"max": 18}]}
PASSES_LINT = "flat: cyclomatic 21 > 16 [lint passes]"


class CheckHiddenJavaScript(JavaScriptCheckFixture):
    def configure(self, **config) -> None:
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))

    def assert_fails_with(self, *lines: str) -> str:
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)
        for line in lines:
            self.assertIn(line, result.stdout)
        return result.stdout

    def test_functions_under_disable_comments_are_scored_and_still_pass_lint(self):
        self.configure(rules=LINT_ERRORS)
        header, body = CYCLOMATIC_21.split("\n", 1)
        hidden = {
            "blanket.js": f"/* eslint-disable */\n{CYCLOMATIC_21}",
            "named.js": f"/* oxlint-disable complexity */\n{CYCLOMATIC_21}",
            "next.js": f"// eslint-disable-next-line complexity\n{CYCLOMATIC_21}",
            "same.js": f"{header} // oxlint-disable-line complexity\n{body}",
            "tight.js": f"//eslint-disable-next-line complexity\n{CYCLOMATIC_21}",
            "wrapped.js": f"/*\n\toxlint-disable\n*/\n{CYCLOMATIC_21}",
            "html.cjs": f"<!-- eslint-disable\n{CYCLOMATIC_21}",
            "close.cjs": f"--> eslint-disable\n{CYCLOMATIC_21}",
            "nbsp-line.js": f"//\u00a0eslint-disable-next-line complexity\n{CYCLOMATIC_21}",
            "nbsp-block.js": f"/*\u00a0eslint-disable */\n{CYCLOMATIC_21}",
        }
        for name, text in hidden.items():
            (self.repo / name).write_text(text)
        (self.repo / "plain.js").write_text(CYCLOMATIC_21)
        self.assert_fails_with(
            f"blanket.js:2 {PASSES_LINT}",
            f"named.js:2 {PASSES_LINT}",
            f"next.js:2 {PASSES_LINT}",
            f"same.js:1 {PASSES_LINT}",
            f"tight.js:2 {PASSES_LINT}",
            f"wrapped.js:4 {PASSES_LINT}",
            f"html.cjs:2 {PASSES_LINT}",
            f"close.cjs:2 {PASSES_LINT}",
            f"nbsp-line.js:2 {PASSES_LINT}",
            f"nbsp-block.js:2 {PASSES_LINT}",
            "plain.js:1 flat: cyclomatic 21 > 16 [lint: error]",
        )
        for name, text in hidden.items():
            self.assertEqual((self.repo / name).read_text(), text)

    def test_a_plugin_that_imports_a_path_naming_a_directive_still_loads(self):
        self.configure(jsPlugins=["./plugin.mjs"], rules=LINT_ERRORS)
        (self.repo / "rules").mkdir()
        (self.repo / "rules/no-eslint-disable.mjs").write_text("export default { create() { return {}; } };\n")
        (self.repo / "plugin.mjs").write_text(
            'import rule from "./rules/no-eslint-disable.mjs";\n'
            'export default { meta: { name: "local" }, rules: { "no-directive": rule } };\n'
        )
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_a_read_only_file_with_a_disable_comment_is_scored(self):
        file = self.repo / "generated.js"
        file.write_text(f"/* eslint-disable */\n{CYCLOMATIC_21}")
        file.chmod(0o444)
        self.assert_fails_with("generated.js:2 flat: cyclomatic 21 > 16")

    def test_ignored_files_are_scored_but_not_said_to_pass_lint(self):
        self.configure(rules=LINT_ERRORS, ignorePatterns=["hidden*"])
        for name in ("hidden1.js", "b.js", "hidden2.js"):
            (self.repo / name).write_text(CYCLOMATIC_21)
        output = self.assert_fails_with(
            "hidden1.js:1 flat: cyclomatic 21 > 16 [not lint-checked]",
            "hidden2.js:1 flat: cyclomatic 21 > 16 [not lint-checked]",
            "b.js:1 flat: cyclomatic 21 > 16 [lint: error]",
        )
        self.assertNotIn("[lint passes]", output)

    def test_an_ignored_file_within_the_limits_passes(self):
        self.configure(rules=LINT_ERRORS, ignorePatterns=["hidden.js"])
        (self.repo / "hidden.js").write_text("function f(a) { return a; }\n")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 functions over threshold among 1 changed functions", result.stdout)

    def test_complexity_exempt_still_leaves_a_hidden_file_out(self):
        (self.repo / ".gitattributes").write_text("generated.js complexity-exempt\n")
        (self.repo / "generated.js").write_text(f"/* eslint-disable */\n{CYCLOMATIC_21}")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("complexity-exempt: generated.js", result.stdout)
