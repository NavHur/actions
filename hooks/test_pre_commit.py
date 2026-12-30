from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class PreCommitTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.git("init", "-q")
        # rustup may have no default toolchain.
        for config in ("ruff.toml", "rust-toolchain.toml"):
            shutil.copy(HERE.parent / config, self.root)

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def stage(self, name: str, staged: str, unstaged: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(staged)
        self.git("add", name)
        path.write_text(unstaged)

    def hook(self, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(HERE.parent / ".githooks" / "pre-commit")],
            cwd=self.root,
            env={**os.environ, "HOST_CHECK_ACTIVE": "1", **env},
            capture_output=True,
            text=True,
        )

    def test_unformatted_index_rejected_despite_formatted_worktree(self) -> None:
        self.stage("sample.py", "x=1\n", "x = 1\n")
        self.assertNotEqual(self.hook().returncode, 0)

    def test_formatted_index_accepted_despite_unformatted_worktree(self) -> None:
        self.stage("sample.py", "x = 1\n", "x=1\n")
        result = self.hook()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unformatted_rust_index_rejected(self) -> None:
        self.stage("lib.rs", "fn main(){}\n", "fn main() {}\n")
        result = self.hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rustfmt: lib.rs would be reformatted", result.stdout)

    def test_formatted_rust_index_accepted(self) -> None:
        # No other.rs exists, and `async` needs an edition later than rustfmt's default.
        self.stage("lib.rs", "mod other;\n\nasync fn run() {}\n", "async fn run(){}\n")
        result = self.hook()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_format_exclusion(self) -> None:
        self.stage("file-size/file_size.py", "x=1\n", "x=1\n")
        result = self.hook()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_queued_list_rejected(self) -> None:
        self.stage("sample.py", "x = 1\n", "x = 1\n")
        stub = self.root / "host-check"
        stub.write_text('#!/bin/sh\nrm "$5" || exit 2\nexec "$@"\n')
        stub.chmod(0o755)
        result = self.hook(HOST_CHECK_ACTIVE="0", PATH=f"{self.root}{os.pathsep}{os.environ['PATH']}")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
