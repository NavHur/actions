from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("nested_conditional.py")


def run(source: str) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "sample.py")
        path.write_text(source)
        return subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)


class NestedConditionalTest(unittest.TestCase):
    def test_single_conditional_passes(self) -> None:
        result = run("x = 1 if a else 2\ny = 3 if b else 4\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout, "")

    def test_nested_in_else_fails_at_inner_line(self) -> None:
        result = run("x = (\n    1 if a\n    else (2 if b else 3)\n)\n")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stdout, r"sample\.py:3:11: conditional expression nested")

    def test_nested_in_condition_fails(self) -> None:
        result = run("x = 1 if (a if b else c) else 2\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("sample.py:1:11:", result.stdout)

    def test_each_nested_conditional_reported(self) -> None:
        result = run("x = 1 if a else 2 if b else 3 if c else 4\n")
        self.assertEqual(len(result.stdout.splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
