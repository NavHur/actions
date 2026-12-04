from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("nested_conditional.py")


def run(source: bytes) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "sample.py")
        path.write_bytes(source)
        return subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)


class NestedConditionalTest(unittest.TestCase):
    def test_single_conditional_passes(self) -> None:
        result = run(b"x = 1 if a else 2\ny = 3 if b else 4\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout, "")

    def test_nested_in_else_fails_at_inner_line(self) -> None:
        result = run(b"x = (\n    1 if a\n    else (2 if b else 3)\n)\n")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"sample\.py:3:11: conditional expression nested")

    def test_nested_in_condition_fails(self) -> None:
        result = run(b"x = 1 if (a if b else c) else 2\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("sample.py:1:11:", result.stdout)

    def test_each_nested_conditional_reported(self) -> None:
        result = run(b"x = 1 if a else 2 if b else 3 if c else 4\n")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(result.stdout.splitlines()), 2)

    def test_lambda_comprehension_and_call_separate_conditionals(self) -> None:
        source = (
            b"f = (lambda v: 1 if v else 2) if c else None\n"
            b"g = [x if x else 0 for x in xs] if xs else []\n"
            b"h = k(a if b else d) if c else e\n"
        )
        result = run(source)
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_utf8_bom_passes(self) -> None:
        result = run(b"\xef\xbb\xbfx = 1 if a else 2\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_latin1_source_passes(self) -> None:
        result = run(b"# coding: latin-1\n# caf\xe9\nx = 1 if a else 2\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_latin1_coding_cookie_with_non_ascii_passes(self) -> None:
        result = run(b"# coding: latin-1; caf\xe9\nx = 1 if a else 2\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_default_mode_checks_tracked_python_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
            clean = Path(tmp, "valid café file.py")
            clean.write_text("x = 1 if a else 2\n")
            subprocess.run(["git", "add", "--", clean.name], cwd=tmp, check=True)
            result = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")

            nested = Path(tmp, "nested file.py")
            nested.write_text("x = 1 if a else 2 if b else 3\n")
            subprocess.run(["git", "add", "--", nested.name], cwd=tmp, check=True)
            result = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(
                result.stdout,
                "nested file.py:1:17: conditional expression nested inside another; use an if statement or a named helper\n",
            )


if __name__ == "__main__":
    unittest.main()
