"""Dependabot covers every folder that pins an action or holds a lockfile."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
LOCKFILES = {"Cargo.lock": "cargo", "pnpm-lock.yaml": "npm"}


def tracked(*patterns: str) -> list[PurePosixPath]:
    command = ["git", "ls-files", "-z", "--", *patterns]
    listed = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return [PurePosixPath(path) for path in listed.split("\0") if path]


def folder(path: PurePosixPath) -> str:
    return "/" if path.parent == PurePosixPath(".") else f"/{path.parent}"


def pins_an_action(path: PurePosixPath) -> bool:
    steps = yaml.safe_load((ROOT / path).read_text())["runs"]["steps"]
    return any("uses" in step for step in steps)


class Dependabot(unittest.TestCase):
    def setUp(self) -> None:
        updates = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())["updates"]
        self.covered = {
            (update["package-ecosystem"], directory)
            for update in updates
            for directory in update.get("directories") or [update["directory"]]
        }

    def test_covers_every_composite_action_that_pins_another(self) -> None:
        actions = {("github-actions", folder(path)) for path in tracked("*/action.yml") if pins_an_action(path)}
        self.assertTrue(actions)
        self.assertLessEqual(actions | {("github-actions", "/")}, self.covered)

    def test_covers_every_lockfile(self) -> None:
        lockfiles = {(LOCKFILES[path.name], folder(path)) for path in tracked(*(f"*{name}" for name in LOCKFILES))}
        self.assertTrue(lockfiles)
        self.assertLessEqual(lockfiles, self.covered)


if __name__ == "__main__":
    unittest.main()
