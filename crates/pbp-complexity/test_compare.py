"""crates/pbp-complexity/compare.py compares the same corpus from any directory of the repository.

Run from the repository root: python3 -m unittest discover -s crates/pbp-complexity -p "test_*.py"
"""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "crates/pbp-complexity/compare.py"
CRATE = SCRIPT.parent


def tracked_count(pattern):
    return len(subprocess.check_output(["git", "ls-files", "-z", pattern], cwd=ROOT).decode().split("\0")) - 1


def compare_output(cwd, binary):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(binary), str(binary)], cwd=cwd, capture_output=True, text=True
    )
    return result.returncode, result.stdout


class CompareFromAnyDirectory(unittest.TestCase):
    def test_corpus_does_not_depend_on_the_working_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "fake"
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            binary.chmod(0o755)
            from_root = compare_output(ROOT, binary)
            from_crate = compare_output(CRATE, binary)
        php_files = tracked_count("*.php")
        self.assertGreater(php_files, 0)
        self.assertEqual(from_root[0], 0)
        self.assertIn(f"PASS php: {php_files} files", from_root[1])
        self.assertEqual(from_crate, from_root)

    def test_fails_outside_a_git_repository(self):
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "/bin/true", "/bin/true"],
                cwd=temp,
                capture_output=True,
                text=True,
                env={"GIT_CEILING_DIRECTORIES": str(Path(temp).parent), "PATH": "/usr/bin:/bin"},
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
