from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RUN = Path(__file__).resolve().parent / "run.sh"


def run(commands: str, bin_dir: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "COMMANDS": commands}
    if bin_dir is not None:
        env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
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

    def test_a_failure_before_a_pipe_fails_the_lane(self) -> None:
        result = run("piped=false | cat\n")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error title=piped failed::exit 1", result.stdout)

    def test_lanes_run_in_parallel(self) -> None:
        # Each lane waits for the other's marker: run one after the other, the first lane gives up and fails.
        with tempfile.TemporaryDirectory() as scratch:
            a, b = Path(scratch) / "a", Path(scratch) / "b"
            wait_for = "for _ in $(seq 100); do [ -e {} ] && exit 0; sleep 0.05; done; exit 1"
            result = run(f"a=touch {a}; {wait_for.format(b)}\nb=touch {b}; {wait_for.format(a)}\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("::group::a (exit 0, ", result.stdout)
        self.assertIn("::group::b (exit 0, ", result.stdout)

    def test_output_without_trailing_newline_closes_group(self) -> None:
        for output, expected in (("last", "last\n"), (r"last\n", "last\n"), (r"last\0", "last\0\n"), ("", "")):
            with self.subTest(output=output):
                result = run(f"bare=printf '{output}'\n")
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout.partition("\n")[2], expected + "::endgroup::\n")

    def test_lane_without_result_fails(self) -> None:
        # The killed lane never writes its status; the passing lane before it must not lend it exit 0.
        result = run("ok=true\ndies=kill -9 $PPID\n")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::group::dies (exit unknown, lane exited 137 without a result", result.stdout)
        self.assertIn("::error title=dies failed::", result.stdout)

    def test_log_reader_failure_fails_lane_and_collects_others(self) -> None:
        for reader in ("cat", "tail"):
            with self.subTest(reader=reader), tempfile.TemporaryDirectory() as scratch:
                stub = Path(scratch) / reader
                original = shutil.which(reader)
                assert original is not None
                stub.write_text(
                    '#!/bin/sh\ncase "$*" in */0.log) exit 1;; esac\nexec ' + shlex.quote(original) + ' "$@"\n'
                )
                stub.chmod(0o755)
                result = run("bad=echo first\nok=echo second", Path(scratch))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("::error title=bad failed::exit log read failed", result.stdout)
                self.assertIn("second", result.stdout)
                self.assertEqual(result.stdout.count("::endgroup::"), 2)

    def test_unreadable_result_fails_passing_lane(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            lane_dir = root / "lanes"
            lane_dir.mkdir()
            (lane_dir / "0.status").symlink_to("/dev/null")
            stub = root / "mktemp"
            stub.write_text(f'#!/bin/sh\nprintf "%s\\n" "{lane_dir}"\n')
            stub.chmod(0o755)
            result = run("bad=echo first\nok=echo second", root)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("::error title=bad failed::exit unknown", result.stdout)
            self.assertIn("second", result.stdout)

    def test_incomplete_result_fails_passing_lane(self) -> None:
        for record in ("0", "0\n", "0 1"):
            with self.subTest(record=record), tempfile.TemporaryDirectory() as scratch:
                bash_env = Path(scratch) / "bash-env"
                # Replace only the first lane's result write, before the collector opens the file.
                bash_env.write_text(
                    "echo() {\n"
                    "  if [[ ${i:-} == 0 && $1 =~ ^0[[:space:]][0-9]+$ ]]; then\n"
                    f'    printf "%s" {shlex.quote(record)}\n'
                    "  else\n"
                    '    builtin echo "$@"\n'
                    "  fi\n"
                    "}\n"
                )
                with patch.dict(os.environ, {"BASH_ENV": str(bash_env)}):
                    result = run("bad=echo first\nok=echo second")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("::error title=bad failed::exit unknown", result.stdout)
                self.assertIn("second", result.stdout)

    def test_lane_name_is_escaped_in_annotation_title(self) -> None:
        result = run("a,b:c=exit 3")
        self.assertIn("::error title=a%2Cb%3Ac failed::exit 3;", result.stdout)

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

    def test_empty_command(self) -> None:
        for lane in ("test=", "test=  \t"):
            with self.subTest(lane=lane):
                result = run(f"ok=true\n{lane}\n")
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("lane without a command, expected name=command: test=", result.stdout)
                self.assertNotIn("::group::", result.stdout)

    def test_no_commands(self) -> None:
        self.assertEqual(run("# nothing\n").returncode, 2)


if __name__ == "__main__":
    unittest.main()
