from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent / "run.sh"


def run(commands: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "COMMANDS": commands}
    return subprocess.run(["bash", str(RUN)], env=env, capture_output=True, text=True, timeout=60)


class RunParallelTest(unittest.TestCase):
    def test_all_pass(self) -> None:
        result = run("one=echo first\ntwo=echo second\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("::group::one (exit 0, ", result.stdout)
        self.assertIn("first", result.stdout)
        self.assertIn("::group::two (exit 0, ", result.stdout)
        self.assertNotIn("::error", result.stdout)

    def test_partial_failure_runs_every_lane(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            marker = Path(scratch) / "ran"
            result = run(f"bad=echo oops >&2; exit 3\nslow=sleep 1; touch {marker}\n")
            self.assertTrue(marker.exists())
        self.assertEqual(result.returncode, 1)
        self.assertIn("::group::bad (exit 3, ", result.stdout)
        self.assertIn("oops", result.stdout)
        self.assertIn("::error title=bad failed::exit 3; expand its group above for the output", result.stdout)
        self.assertIn("::group::slow (exit 0, ", result.stdout)

    def test_lanes_run_in_parallel(self) -> None:
        result = run("a=sleep 2\nb=sleep 2\nc=sleep 2\n")
        self.assertEqual(result.returncode, 0)
        for name in "abc":
            self.assertRegex(result.stdout, rf"::group::{name} \(exit 0, [23]s\)")

    def test_blank_and_comment_lines_ignored(self) -> None:
        result = run("\n# a comment\n   \n  # indented comment\nonly=echo hi\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.count("::group::"), 1)

    def test_command_may_contain_equals(self) -> None:
        result = run("env=X=1; echo value=$X")
        self.assertEqual(result.returncode, 0)
        self.assertIn("value=1", result.stdout)

    def test_malformed_line(self) -> None:
        result = run("ok=true\nno separator here\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("malformed line", result.stdout)
        self.assertNotIn("::group::", result.stdout)

    def test_empty_name(self) -> None:
        self.assertEqual(run("=echo nameless").returncode, 2)

    def test_no_commands(self) -> None:
        self.assertEqual(run("# nothing\n").returncode, 2)


if __name__ == "__main__":
    unittest.main()
