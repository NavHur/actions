"""How the repository's lint verdicts are matched to scored functions, and what they then report.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_js_diagnostics.py"
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

from js_skill import SCRIPTS

sys.path.insert(0, str(SCRIPTS))

import js_diagnostics  # noqa: E402


def report(tree: Path, source: str, reported: str, metric: str, score: int, **fields) -> dict:
    """oxlint's diagnostic on the first match of the pattern `reported` in `source`."""
    found = re.search(reported, source)
    assert found, (reported, source)
    start, end = (len(source[:at].encode()) for at in found.span())  # oxlint counts bytes
    code, message = {
        "cognitive": ("pbp(cognitive-complexity)", f"cognitive complexity {score}, above the limit of 0."),
        "cyclomatic": ("eslint(complexity)", f"complexity {score}. Maximum allowed is 0."),
    }[metric]
    span = {"offset": start, "length": end - start, "line": source[: found.start()].count("\n") + 1}
    return {
        "filename": str(tree / "a.js"),
        "code": code,
        "message": message,
        "severity": "error",
        "labels": [{"span": span}],
        **fields,
    }


class Verdicts(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tree = Path(scratch.name)

    def scored(self, source: str, *spans: tuple[str, str, int]) -> list:
        (self.tree / "a.js").write_text(source)
        diagnostics = [report(self.tree, source, pattern, metric, score) for pattern, metric, score in spans]
        return js_diagnostics.collect(diagnostics, self.tree, ["a.js"])

    def judge(self, source: str, functions: list, *verdicts: tuple) -> None:
        diagnostics = [
            report(
                self.tree,
                source,
                pattern,
                metric,
                9,
                severity=severity,
                message=f"cognitive complexity from 9 to the {maximum} allowed",
            )
            for pattern, metric, severity, maximum in verdicts
        ]
        found = js_diagnostics.findings(diagnostics, self.tree, ["a.js"])
        pairs = [(js_diagnostics.judged_function(f, functions, self.tree), f) for f in found]
        js_diagnostics.apply_verdicts(functions, pairs)

    def test_a_nested_functions_verdict_stays_on_it_without_a_score_of_its_own(self):
        source = "function outer(a) {\n  function inner(b) { return b; }\n  return inner(a);\n}\n"
        outer_span, inner_span = r"(?s)function outer.*\}", r"function inner[^}]*\}"
        outer, inner = self.scored(
            source, (outer_span, "cyclomatic", 1), (inner_span, "cyclomatic", 1), (outer_span, "cognitive", 2)
        )
        self.judge(source, [outer, inner], ("inner", "cognitive", "error", 1))
        self.assertIsNone(inner.cognitive)
        self.assertEqual(outer.over(), [])
        self.assertEqual(inner.over(), ["cognitive not scored, but the repository's own cognitive rule rejects it"])
        self.assertEqual(inner.lint_tag(), " [lint: error]")

    def test_two_rules_on_one_metric_keep_the_stronger_level_and_the_lower_maximum(self):
        source = "function f() {}\n"
        span = r"function f\(\) \{\}"
        strict, loose = (span, "cognitive", "error", 1), (span, "cognitive", "warning", 2)
        for verdicts in ((strict, loose), (loose, strict)):
            with self.subTest(verdicts=verdicts):
                [function] = self.scored(source, (span, "cognitive", 3))
                self.judge(source, [function], *verdicts)
                self.assertEqual(function.lint, {"cognitive": ("error", 1)})

    def test_functions_are_in_source_order_whatever_their_metrics(self):
        source = "function f() {}\nfunction g() {}\n"
        functions = self.scored(
            source, (r"function g\(\) \{\}", "cognitive", 1), (r"function f\(\) \{\}", "cyclomatic", 1)
        )
        self.assertEqual([f.line for f in functions], [1, 2])

    def test_a_reported_name_matches_its_function_across_punctuation_and_comments(self):
        for key in ("foo: ", "foo /* a: b */ : ", "foo: // note\n", "foo:\n", "'foo': ", "[foo]: "):
            with self.subTest(key=key):
                self.assert_name_matches(
                    f"function outer() {{ return {{ {key}function () {{}} }}; }}\n", r"function \(\) \{\}"
                )
        for between in ("?", " /* note */ ", "\n", " // note\n"):
            with self.subTest(between=between):
                self.assert_name_matches(
                    f"class C {{ outer() {{ class D {{ foo{between}(a) {{}} }} }} }}\n", r"\(a\) \{\}"
                )

    def test_a_reported_name_matches_a_property_across_js_whitespace_and_grouping_parentheses(self):
        spaces = (("\u00a0", ""), ("\ufeff\u2003", ""), ("\u2028", ""))
        for opened, closed in (*spaces, (" (", ")"), ("\n(/* a */ (", "))")):
            with self.subTest(opened=opened):
                source = f"const o = {{ é: 1, foo:{opened}function () {{}}{closed} }};\n"
                self.assert_name_matches(source, r"function \(\) \{\}")
        self.assert_name_matches("const o = { foo: ((a) => a) };\n", r"\(a\) => a")

    def test_a_reported_name_matches_no_argument_or_later_statement_in_parentheses(self):
        calls = ("foo(function () {});\n", "foo /* note: callback */ (function () {});\n")
        statements = ("let foo\n(function () {});\n", "foo // a: b\n(function () {});\n", "foo\u2028function f() {}\n")
        for source in (*calls, *statements):
            with self.subTest(source=source):
                functions = self.scored(source, (r"function f? ?\(\) \{\}", "cyclomatic", 1))
                with self.assertRaisesRegex(js_diagnostics.GroupUnmeasurable, "where no function was scored"):
                    self.judge(source, functions, ("foo", "cognitive", "error", 1))

    def test_a_reported_arrow_token_flags_its_arrow_not_the_one_it_returns(self):
        source = "const f = a =>\n  (b) => a + b;\n"
        spans = (r"(?s)a =>.*b(?=;)", "cyclomatic", 1), (r"\(b\) => a \+ b", "cyclomatic", 1)
        outer, inner = self.scored(source, *spans)
        self.judge(source, [outer, inner], ("=>", "cognitive", "error", 1))
        self.assertEqual((list(outer.lint), inner.lint), (["cognitive"], {}))

    def assert_name_matches(self, source: str, function_span: str) -> None:
        [function] = self.scored(source, (function_span, "cyclomatic", 1))
        self.judge(source, [function], ("'?foo'?", "cognitive", "error", 1))
        self.assertEqual(list(function.lint), ["cognitive"])

    def test_a_report_on_the_previous_statement_matches_no_function(self):
        source = "const limit = 1\nfunction f() {}\n"
        functions = self.scored(source, (r"function f\(\) \{\}", "cyclomatic", 1))
        with self.assertRaisesRegex(js_diagnostics.GroupUnmeasurable, "where no function was scored"):
            self.judge(source, functions, ("limit = 1", "cognitive", "error", 1))


class OldOxlint(unittest.TestCase):
    """An oxlint without the `complexity` rule reports nothing and no error."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tree = Path(scratch.name)
        self.oxlint = self.tree / "oxlint"
        empty = json.dumps({"diagnostics": [], "number_of_files": 1, "number_of_rules": 0})
        self.oxlint.write_text(f"#!/bin/sh\necho '{empty}'\n")
        self.oxlint.chmod(0o755)
        (self.tree / "a.js").write_text("function f() {}\n")

    def tag(self, rules: dict, *overrides: dict) -> dict:
        config = self.tree / ".oxlintrc.json"
        config.write_text(json.dumps({"rules": rules, "overrides": [{"files": ["*"], "rules": o} for o in overrides]}))
        function = js_diagnostics.Function("a.js", "f", 1, 1, cyclomatic=1)
        return js_diagnostics.tag_with_oxlint([function], self.oxlint, config, self.tree)

    def test_a_config_that_turns_complexity_on_cannot_be_checked(self):
        for rules, overrides in (
            ({"complexity": ["error", {"max": 3}]}, []),
            ({"complexity": "off"}, [{"eslint/complexity": "warn"}]),
        ):
            with self.subTest(rules=rules, overrides=overrides):
                with self.assertRaisesRegex(js_diagnostics.GroupUnmeasurable, "ignores the `complexity` rule"):
                    self.tag(rules, *overrides)

    def test_a_config_without_complexity_on_is_still_checked(self):
        for rules in ({"complexity": "off"}, {"eslint/complexity": [0]}, {"local/cognitive-complexity": "error"}):
            with self.subTest(rules=rules):
                self.assertEqual(self.tag(rules, {"complexity": "allow"}), {})


if __name__ == "__main__":
    unittest.main()
