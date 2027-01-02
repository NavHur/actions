"""Shallow and partial clone support in ensure_base.py, end to end with file-size and complexity.

Run from the repository root: python3 -m unittest discover -s checks -p "test_ensure_base.py"
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ACTIONS = Path(__file__).resolve().parents[1]
ENSURE_BASE = ACTIONS / "checks" / "ensure_base.py"
FILE_SIZE = ACTIONS / "file-size" / "file_size.py"
OVERSIZED = "x" * 20_001 + "\n"


def git(cwd: Path, *args: str) -> str:
    command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
    return subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True).stdout


def commit_files(repo: Path, files: dict[str, str], message: str = "change") -> str:
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD").strip()


class EnsureBase(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.remote = self.scratch / "remote.git"
        git(self.scratch, "init", "--bare", "-q", str(self.remote))
        git(self.remote, "config", "uploadpack.allowFilter", "true")
        git(self.remote, "config", "uploadpack.allowAnySHA1InWant", "true")
        self.seed = self.scratch / "seed"
        git(self.scratch, "clone", "-q", f"file://{self.remote}", str(self.seed))
        # Commit an untouched historical large asset that a partial clone should never fetch.
        self.old_asset = commit_files(self.seed, {"assets/huge.bin": "0" * 50_000, "keep.txt": "base\n"}, "init")
        self.asset_oid = git(self.seed, "rev-parse", f"{self.old_asset}:assets/huge.bin").strip()
        git(self.seed, "rm", "-q", "assets/huge.bin")
        self.base = commit_files(self.seed, {"existing.txt": OVERSIZED}, "remove huge asset and add existing")
        git(self.seed, "push", "-q", "origin", "HEAD:refs/heads/main")

    def shallow_clone(self, ref: str, name: str = "clone") -> Path:
        clone = self.scratch / name
        git(self.scratch, "clone", "-q", "--depth=1", "--no-tags", "--branch", ref, f"file://{self.remote}", str(clone))
        return clone

    def run_ensure(self, repo: Path, base: str, **extra_env: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "BASE": base, **extra_env}
        env.pop("GITHUB_REF", None)
        env.update(extra_env)
        return subprocess.run(
            ["python3", "-I", str(ENSURE_BASE)], cwd=repo, env=env, capture_output=True, text=True, check=False
        )

    def test_shallow_pr_merge_commit_fetches_base_and_runs_file_size(self) -> None:
        git(self.seed, "checkout", "-qb", "feature")
        pr_head = commit_files(self.seed, {"existing.txt": OVERSIZED + "more\n"}, "grow file")
        git(self.seed, "checkout", "-q", "main")
        git(self.seed, "merge", "--no-ff", "-qm", "merge pr", pr_head)
        git(self.seed, "push", "-q", "origin", "HEAD:refs/heads/pr-merge")

        clone = self.shallow_clone("pr-merge")
        self.assertNotEqual(
            subprocess.run(["git", "merge-base", self.base, "HEAD"], cwd=clone, capture_output=True).returncode, 0
        )
        result = self.run_ensure(clone, self.base, GITHUB_REF="refs/heads/pr-merge")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(clone, "merge-base", self.base, "HEAD").strip(), self.base)

        # Untouched historical blob was never fetched; changed old blob was pre-fetched for offline checks.
        git(clone, "remote", "remove", "origin")
        check = subprocess.run(
            ["python3", str(FILE_SIZE), "check", "--base", self.base], cwd=clone, capture_output=True, text=True
        )
        self.assertEqual(check.returncode, 1, check.stdout + check.stderr)
        self.assertIn("existing.txt: 20,007 bytes, was 20,002", check.stdout)
        self.assertNotEqual(
            subprocess.run(["git", "cat-file", "-e", self.asset_oid], cwd=clone, capture_output=True).returncode, 0
        )

    def test_shallow_multi_commit_branch_deepens_to_merge_base(self) -> None:
        for i in range(10):
            commit_files(self.seed, {f"step_{i}.txt": f"{i}\n"}, f"step {i}")
        git(self.seed, "push", "-q", "origin", "HEAD:refs/heads/many")

        clone = self.shallow_clone("many")
        result = self.run_ensure(clone, self.base, GITHUB_REF="refs/heads/many")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(clone, "merge-base", self.base, "HEAD").strip(), self.base)

        git(clone, "remote", "remove", "origin")
        check = subprocess.run(
            ["python3", str(FILE_SIZE), "check", "--base", self.base], cwd=clone, capture_output=True, text=True
        )
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_full_clone_makes_no_network_calls(self) -> None:
        full = self.scratch / "full"
        git(self.scratch, "clone", "-q", f"file://{self.remote}", str(full))
        commit_files(full, {"a.txt": "hi\n"}, "local")
        git(full, "remote", "set-url", "origin", "file:///nonexistent/repo.git")
        result = self.run_ensure(full, self.base)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
