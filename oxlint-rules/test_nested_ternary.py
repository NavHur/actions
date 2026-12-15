"""no-nested-ternary reports a conditional anywhere inside another, up to the nearest function.

Run from the repository root with `make parity`, after `pnpm install --frozen-lockfile` in oxlint-rules/max-props.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OXLINT = HERE / "max-props" / "node_modules" / ".bin" / "oxlint"
CONFIG = {
    "categories": {"correctness": "off"},
    "jsPlugins": [{"name": "nested-conditional", "specifier": str(HERE / "nested-ternary.mjs")}],
    "rules": {"nested-conditional/no-nested-ternary": "error"},
}
SUFFIXES = ("js", "mjs", "cjs", "ts", "mts", "cts", "jsx", "tsx")
NESTED = "const x = flag ? a : other ? b : c;\n"
CLEAN = "const x = flag ? a : b;\n"


class NestedTernary(unittest.TestCase):
    def setUp(self):
        self.assertTrue(OXLINT.is_file(), f"no oxlint at {OXLINT}; run pnpm install in oxlint-rules/max-props")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)
        (self.dir / ".oxlintrc.json").write_text(json.dumps(CONFIG))

    def reported(self, sources: dict[str, str], options: dict | None = None) -> set[str]:
        """The files oxlint fails, each linted with only this rule on."""
        if options is not None:
            rule = ["error", options]
            config = {**CONFIG, "rules": {"nested-conditional/no-nested-ternary": rule}}
            (self.dir / ".oxlintrc.json").write_text(json.dumps(config))
        for name, source in sources.items():
            (self.dir / name).write_text(source)
        result = subprocess.run(
            [str(OXLINT), "-c", ".oxlintrc.json", "--format", "json", *sources],
            cwd=self.dir,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertIn(result.returncode, (0, 1), output)
        try:
            diagnostics = json.loads(result.stdout)["diagnostics"]
        except (json.JSONDecodeError, KeyError):
            self.fail(f"oxlint did not return diagnostics: {output}")
        self.assertEqual(result.returncode, int(bool(diagnostics)), output)
        for diagnostic in diagnostics:
            self.assertEqual(diagnostic.get("code"), "nested-conditional(no-nested-ternary)", output)
        return {diagnostic["filename"] for diagnostic in diagnostics}

    def test_parser_errors_are_not_rule_reports(self):
        with self.assertRaisesRegex(AssertionError, "Unexpected token"):
            self.reported({"bad.ts": "const x = ;"})

    def test_checks_all_three_children_of_a_conditional(self):
        reported = self.reported(
            {
                "condition.ts": "const x = (flag ? a : b) ? c : d;\n",
                "consequent.ts": "const x = flag ? (other ? a : b) : c;\n",
                "alternate.ts": NESTED,
                "clean.ts": CLEAN,
            }
        )
        self.assertEqual(reported, {"condition.ts", "consequent.ts", "alternate.ts"})

    def test_sees_a_conditional_through_typescript_type_wrappers(self):
        wrapped = {
            "as.ts": 'const x = a ? (b ? "x" : "y") as Mode : "z";\n',
            "satisfies.ts": "const x = a ? (b ? 1 : 2) satisfies number : 3;\n",
            "bang.ts": "const x = a ? (b ? 1 : 2)! : 3;\n",
            "assertion.ts": "const x = a ? <number>(b ? 1 : 2) : 3;\n",
        }
        self.assertEqual(self.reported(wrapped), set(wrapped))

    # The indirect forms slopsubs and nearwork caught on 2026-12-04; a function starts a new scope.
    def test_sees_a_conditional_inside_any_expression_up_to_a_function(self):
        nested = {
            "call.ts": "const x = a ? Number(b ? 1 : 2) : 3;\n",
            "call-alternate.ts": "const x = a ? 1 : Number(b ? 2 : 3);\n",
            "comparison.ts": "const x = (a ? b : c) === true ? 1 : 2;\n",
            "template.ts": "const x = a ? `${b ? 1 : 2}` : '3';\n",
        }
        separate = {
            "callback.ts": "const x = a ? items.map((y) => (y ? 1 : 2)) : [];\n",
            "iife.ts": "const x = a ? (() => (b ? 1 : 2))() : 3;\n",
            "siblings.ts": "const x = (a ? 1 : 2) + (b ? 3 : 4);\n",
        }
        self.assertEqual(self.reported({**nested, **separate}), set(nested))

    # leetwiz, LiteQuiz and slopsubs report a conditional nested in a function inside another.
    def test_across_functions_sees_a_conditional_inside_a_nested_function(self):
        across = {
            "arrow.ts": "const x = a ? () => (b ? 1 : 2) : null;\n",
            "callback.ts": "const x = a ? items.map((y) => (y ? 1 : 2)) : [];\n",
            "function.ts": "const x = a ? function () { return b ? 1 : 2; } : null;\n",
        }
        separate = {"siblings.ts": "const x = (a ? 1 : 2) + (b ? 3 : 4);\n", "clean.ts": CLEAN}
        sources = {**across, **separate}
        self.assertEqual(self.reported(sources, {"acrossFunctions": True}), set(across))
        self.assertEqual(self.reported(sources, {"acrossFunctions": False}), set())

    def test_checks_every_js_family_suffix(self):
        samples = {f"sample.{suffix}": NESTED for suffix in SUFFIXES}
        self.assertEqual(self.reported(samples), set(samples))
        self.assertEqual(self.reported({name: CLEAN for name in samples}), set())


if __name__ == "__main__":
    unittest.main()
