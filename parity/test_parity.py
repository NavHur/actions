"""The oxlint-rules cognitive-complexity rule and the pbp-complexity scorer agree on the same functions.

The probe fixtures hold the same functions in each language, so their scores cross-check: `pick` is cognitive 14
and cyclomatic 10 in TypeScript, Python, and PHP. Rust's probe spells `try` as let-else, so its pick scores 15;
crates/pbp-complexity/tests/rust.rs pins it. A missing analyzer fails the suite instead of skipping it.

Run from the repository root with `make parity`, which builds pbp-complexity and needs
`pnpm install --frozen-lockfile` in oxlint-rules/max-props for its oxlint.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PBP_COMPLEXITY = os.environ.get("PBP_COMPLEXITY") or str(ROOT / "target" / "release" / "pbp-complexity")
OXLINT = ROOT / "oxlint-rules" / "max-props" / "node_modules" / ".bin" / "oxlint"
PLUGIN = ROOT / "oxlint-rules" / "pbp.mjs"
SCORE = re.compile(r"[Cc]omplexity (?:of |from )?(\d+)")
PICK = (14, 10)


def scorer(language: str, fixture: str) -> dict[tuple[str, int], tuple[int | None, int]]:
    """Each function's (cognitive, cyclomatic), keyed by name and line, as pbp-complexity scores the fixture."""
    result = subprocess.run(
        [PBP_COMPLEXITY, language, str(FIXTURES / fixture)], capture_output=True, text=True, check=True
    )
    [functions] = json.loads(result.stdout).values()
    return {(f["name"], f["line"]): (f["cognitive"], f["cyclomatic"]) for f in functions}


def rule(fixture: str) -> dict[int, dict[str, int]]:
    """Each reported line's cognitive score from the plugin and cyclomatic score from oxlint's `complexity`."""
    config = {
        "categories": {"correctness": "off"},
        "jsPlugins": [str(PLUGIN)],
        "rules": {"pbp/cognitive-complexity": ["warn", {"max": 0}], "complexity": ["warn", {"max": 0}]},
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "config.json")
        path.write_text(json.dumps(config))
        result = subprocess.run(
            [str(OXLINT), "-c", str(path), "--format", "json", str(FIXTURES / fixture)], capture_output=True, text=True
        )
    rows: dict[int, dict[str, int]] = {}
    for diagnostic in json.loads(result.stdout)["diagnostics"]:
        line = diagnostic["labels"][0]["span"]["line"]
        metric = "cognitive" if "cognitive" in diagnostic["code"] else "cyclomatic"
        score = SCORE.search(diagnostic["message"])
        assert score, diagnostic["message"]
        rows.setdefault(line, {}).setdefault(metric, int(score.group(1)))
    return rows


class Analyzers(unittest.TestCase):
    def test_both_analyzers_are_installed(self):
        self.assertTrue(Path(PBP_COMPLEXITY).is_file(), f"no pbp-complexity at {PBP_COMPLEXITY}; run `make parity`")
        self.assertTrue(OXLINT.is_file(), f"no oxlint at {OXLINT}; run pnpm install in oxlint-rules/max-props")


class StandaloneMeasurer(unittest.TestCase):
    def test_measures_js_without_a_repository_cognitive_rule(self):
        self.assert_measures_js()

    def test_measures_js_with_the_canonical_repository_plugin(self):
        self.assert_measures_js(
            {
                "jsPlugins": [str(PLUGIN)],
                "rules": {"pbp/cognitive-complexity": ["error", {"max": 2}]},
            }
        )

    def assert_measures_js(self, config: dict | None = None):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "node_modules").symlink_to(OXLINT.parent.parent, target_is_directory=True)
            (repo / "sample.ts").write_text("export function pick(x: boolean) { if (x) return 1; return 0; }\n")
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "add", "sample.ts"], cwd=repo, check=True)
            if config is not None:
                (repo / ".oxlintrc.json").write_text(json.dumps(config))
                subprocess.run(["git", "add", ".oxlintrc.json"], cwd=repo, check=True)
            subprocess.run(
                ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qm", "sample"],
                cwd=repo,
                check=True,
            )
            measurer = ROOT / "complexity/skill/scripts/measure_complexity.py"
            env = {**os.environ, "HOST_CHECK_ACTIVE": "1"}
            env.pop("PBP_OXLINT_PLUGIN", None)
            result = subprocess.run(
                [sys.executable, str(measurer), "EMPTY", "HEAD", "--repo", str(repo), "--check"],
                env=env,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("pick: cognitive 1, cyclomatic 2", result.stdout)


class Pick(unittest.TestCase):
    """`pick` scores the same in every language: the rule and the scorer share one definition."""

    def test_typescript_rule(self):
        self.assertEqual(rule("probe.ts")[1], {"cognitive": PICK[0], "cyclomatic": PICK[1]})

    def test_python_scorer(self):
        self.assertEqual(scorer("python", "probe.py")[("pick", 1)], PICK)

    def test_php_scorer(self):
        self.assertEqual(scorer("php", "probe.php")[("pick", 2)], PICK)


class Rule(unittest.TestCase):
    def test_probe_scores(self):
        rows = rule("probe.ts")
        self.assertEqual(
            {line: row.get("cognitive", 0) for line, row in rows.items()},
            {
                1: 14,
                13: 2,
                14: 3,
                15: 3,
                16: 3,
                17: 7,
                18: 4,
                19: 4,
                20: 3,
                21: 2,
                22: 1,
                23: 11,
                24: 0,
                25: 2,
                26: 2,
            },
        )

    def test_svelte_script_blocks(self):
        self.assertEqual(rule("probe.svelte"), {4: {"cognitive": 5, "cyclomatic": 5}})


class Scorer(unittest.TestCase):
    def test_python_probe_scores(self):
        self.assertEqual(
            scorer("python", "probe.py"),
            {
                ("pick", 1): (14, 10),
                ("a1", 14): (2, 4),
                ("a2", 18): (3, 3),
                ("a5", 25): (7, 5),
                ("a8", 31): (3, 4),
                ("a9", 33): (2, 1),
                ("<lambda>", 34): (None, 2),
                ("a13", 36): (2, 2),
                ("a14", 38): (1, 2),
                ("K.m", 43): (2, 2),
            },
        )

    def test_php_probe_scores(self):
        self.assertEqual(
            scorer("php", "probe.php"),
            {
                ("pick", 2): (14, 10),
                ("a8", 14): (3, 4),
                ("a9", 15): (4, 1),
                ("<arrow>", 15): (None, 2),
                ("<closure>", 15): (None, 2),
                ("a10", 16): (1, 3),
                ("a12", 17): (0, 3),
                ("a13", 18): (2, 2),
                ("a15", 19): (3, 5),
                ("a16", 20): (10, 6),
                ("K::m", 23): (2, 2),
                ("K::s", 24): (2, 2),
            },
        )


class Recursion(unittest.TestCase):
    """The rule and the scorer resolve recursion alike: a parameter that shadows the function's name is not
    recursion, while a call through the class or the method's receiver is. PHP cannot shadow a function's name."""

    COGNITIVE = {"direct": 2, "shadowed": 0, "owner": 2, "walk": 2, "other": 0}

    def test_typescript_rule(self):
        rows = rule("recursion.ts")
        lines = {"direct": 1, "shadowed": 5, "owner": 9, "walk": 12, "other": 15}
        self.assertEqual({name: rows[line].get("cognitive", 0) for name, line in lines.items()}, self.COGNITIVE)

    def test_python_scorer(self):
        scores = scorer("python", "recursion.py")
        self.assertEqual({name.split(".")[-1]: score[0] for (name, _), score in scores.items()}, self.COGNITIVE)

    def test_php_scorer(self):
        scores = scorer("php", "recursion.php")
        expected = {name: score for name, score in self.COGNITIVE.items() if name != "shadowed"}
        self.assertEqual({name.split("::")[-1]: score[0] for (name, _), score in scores.items()}, expected)


if __name__ == "__main__":
    unittest.main()
