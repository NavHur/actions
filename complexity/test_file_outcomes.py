"""File outcomes in, report lines and exit status out, without running an analyzer.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_file_outcomes.py"
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from js_skill import SCRIPTS

sys.path.insert(0, str(SCRIPTS))

from js_diagnostics import scoring_failure
from measure_complexity import external_analysis
from measured_function import (
    Analysis,
    FileOutcome,
    Function,
    Measurement,
    Outcome,
    read_outcomes,
    unmeasured_outcomes,
)


def scored(path: str, cognitive: int) -> Function:
    return Function(path, "f", 1, 2, cognitive=cognitive, cyclomatic=1)


def measurement(outcomes: list[FileOutcome], functions: list[Function] | None = None) -> Measurement:
    files = [outcome.path for outcome in outcomes]
    found = Measurement({"python": files})
    found.add(files, Analysis(outcomes, functions or []))
    found.changed = found.functions
    return found


class FileOutcomes(unittest.TestCase):
    def test_a_file_with_a_function_is_scored_and_one_without_is_unscored(self):
        function = scored("a.py", 1)
        found = measurement(read_outcomes(["a.py", "b.py"], [function]), [function])
        self.assertEqual((found.paths(Outcome.SCORED), found.paths(Outcome.UNSCORED)), (["a.py"], ["b.py"]))
        self.assertEqual((found.unmeasured, found.unparsed, found.notes), ([], [], []))

    def test_only_an_unmeasured_file_or_an_excess_fails(self):
        cases = {
            Outcome.SCORED: False,
            Outcome.UNSCORED: False,
            Outcome.UNPARSED: False,
            Outcome.UNMEASURED: True,
        }
        for outcome, fails in cases.items():
            with self.subTest(outcome=outcome):
                reason = "why" if outcome in (Outcome.UNPARSED, Outcome.UNMEASURED) else ""
                self.assertIs(measurement([FileOutcome("a.py", outcome, reason)]).fails(), fails)
        excess = [scored("a.py", 9)]
        self.assertTrue(measurement(read_outcomes(["a.py"], excess), excess).fails())

    def test_only_an_unparsed_or_unmeasured_file_has_a_reason(self):
        for outcome, reason in (
            (Outcome.SCORED, "why"),
            (Outcome.UNSCORED, "why"),
            (Outcome.UNPARSED, ""),
            (Outcome.UNMEASURED, ""),
        ):
            with self.subTest(outcome=outcome), self.assertRaises(ValueError):
                FileOutcome("a.py", outcome, reason)

    def test_an_excess_in_an_untouched_function_passes(self):
        function = scored("a.py", 9)
        found = measurement(read_outcomes(["a.py"], [function]), [function])
        found.changed = []
        self.assertFalse(found.fails())

    def test_scores_do_not_make_an_unmeasured_file_pass(self):
        found = measurement(unmeasured_outcomes(["a.py"], "crashed"), [scored("a.py", 1)])
        self.assertEqual(found.paths(Outcome.SCORED), [])
        self.assertTrue(found.fails())

    def test_a_file_the_analyzer_leaves_out_is_unmeasured(self):
        found = Measurement({"python": ["a.py", "b.py"]})
        found.add(["a.py", "b.py"], Analysis(read_outcomes(["a.py"], [])))
        self.assertEqual(found.unmeasured, ["b.py"])
        self.assertEqual(found.notes, ["the analyzer's answer left out b.py; 1 file(s) not measured"])

    def test_two_outcomes_for_one_file_or_one_for_another_file_are_refused(self):
        for paths in (["a.py", "a.py"], ["a.py", "other.py"]):
            with self.subTest(paths=paths), self.assertRaisesRegex(ValueError, paths[1]):
                Measurement({}).add(["a.py"], Analysis(read_outcomes(paths, [])))

    def test_each_outcome_without_scores_has_a_line_naming_its_files(self):
        found = measurement(
            [
                *unmeasured_outcomes(["b.py", "a.py"], "no analyzer"),
                FileOutcome("c.py", Outcome.UNPARSED, "c.py: does not parse (line 1)"),
                FileOutcome("d.py", Outcome.UNSCORED),
                FileOutcome("e.py", Outcome.SCORED),
            ]
        )
        incomplete, unparsed, unscored = found.outcome_lines()
        self.assertEqual(incomplete, "INCOMPLETE: 2 changed file(s) not measured (a.py, b.py); see the coverage notes.")
        self.assertTrue(unparsed.startswith("UNPARSED: 1 changed file(s) do not parse (c.py);"), unparsed)
        self.assertTrue(unscored.startswith("UNSCORED: 1 changed file(s) got no scores (d.py);"), unscored)

    def test_files_with_one_reason_share_a_note_after_the_configuration_notes(self):
        found = measurement(
            [
                *unmeasured_outcomes(["a.py", "b.py"], "no analyzer"),
                FileOutcome("c.py", Outcome.UNPARSED, "c.py: does not parse (line 1)"),
            ]
        )
        found.config_notes.append("ruff.toml: repository cyclomatic max 10")
        self.assertEqual(
            found.notes,
            [
                "ruff.toml: repository cyclomatic max 10",
                "no analyzer; 2 file(s) not measured",
                "c.py: does not parse (line 1); not measured",
            ],
        )


class AnalyzerAnswers(unittest.TestCase):
    def test_an_external_report_gives_each_file_its_outcome(self):
        function = {"name": "f", "line": 1, "end_line": 2, "cognitive": 3, "cyclomatic": 4}
        report = {"/t/a.py": [function], "/t/b.py": [], "/t/c.py": {"error": "line 1"}}
        analysis = external_analysis(report, Path("/t"))
        self.assertEqual(
            {outcome.path: outcome.outcome for outcome in analysis.outcomes},
            {"a.py": Outcome.SCORED, "b.py": Outcome.UNSCORED, "c.py": Outcome.UNPARSED},
        )
        self.assertEqual([(f.path, f.cognitive, f.cyclomatic) for f in analysis.functions], [("a.py", 3, 4)])

    def test_a_crash_makes_a_file_unmeasured_and_names_every_crash(self):
        crashes = [f"Error running JS plugin: {name}" for name in ("one", "two")]
        outcome = scoring_failure("a.js", [*crashes, "Expected `}`"], "config")
        self.assertIs(outcome.outcome, Outcome.UNMEASURED)
        self.assertEqual(outcome.reason, f"config: a lint rule crashed on a.js: {'; '.join(crashes)}")
        self.assertIs(scoring_failure("a.js", ["Expected `}`"], "config").outcome, Outcome.UNPARSED)


if __name__ == "__main__":
    unittest.main()
