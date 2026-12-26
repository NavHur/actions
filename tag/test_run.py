"""Exercise the tag workflow's script against a scratch repository and bare origin."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

RUN = Path(__file__).resolve().parent / "run.sh"
WORKFLOW = RUN.parent.parent / ".github/workflows/tag.yml"


class Action(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("init", "--bare", "-q", str(self.scratch / "origin"))
        self.git("remote", "add", "origin", str(self.scratch / "origin"))
        self.base = self.commit()

    def git(self, *args: str, input: str | None = None) -> str:
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(command, cwd=self.repo, input=input, check=True, capture_output=True, text=True).stdout

    def commit(self, message: str = "test commit") -> str:
        self.git("commit", "--allow-empty", "-qm", message)
        return self.git("rev-parse", "HEAD").strip()

    def tag(self, *names: str) -> None:
        for name in names:
            self.git("tag", name)
        self.git("push", "-q", "origin", "--tags")

    def remote_tags(self) -> dict[str, str]:
        return {
            ref: sha
            for sha, ref in (line.split() for line in self.git("ls-remote", "--tags", "--refs", "origin").splitlines())
        }

    def run_action(self, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(RUN)], cwd=self.repo, env={**os.environ, **env}, capture_output=True, text=True
        )

    def assert_published(self, version: str, head: str) -> None:
        before = self.remote_tags()
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.remote_tags(), {**before, f"refs/tags/{version}": head})

    def test_bumps_highest_numeric_patch_and_rerun_is_a_noop(self):
        self.tag("v1.0.9", "v1.0.10")
        head = self.commit()
        self.assert_published("v1.0.11", head)
        before = self.remote_tags()
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("HEAD is already tagged: v1.0.11", result.stdout)
        self.assertEqual(self.remote_tags(), before)

    def test_manual_major_bump_ignores_prerelease_and_mirrored_tags(self):
        self.tag("v1.0.10", "v2.0.0", "v2.0.0-rc.1")
        head = self.commit()
        self.tag("pbp-complexity-v9.0.0")
        self.assert_published("v2.0.1", head)

    def test_ignores_noncanonical_numeric_and_suffixed_tags(self):
        self.tag("v1.2.3", "v3.0.01", "v3.00.0", "v03.0.0", "v4.0.0+build", "v5x.0.0")
        self.assert_published("v1.2.4", self.commit())

    def test_already_tagged_prerelease_is_skipped(self):
        self.tag("v2.0.0-rc.1")
        before = self.remote_tags()
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("HEAD is already tagged: v2.0.0-rc.1", result.stdout)
        self.assertEqual(self.remote_tags(), before)

    def test_requires_a_stable_baseline(self):
        self.tag("v2.0.0-rc.1", "pbp-complexity-v1.0.0")
        self.commit()
        before = self.remote_tags()
        result = self.run_action()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("no vX.Y.Z tag to bump", result.stdout)
        self.assertEqual(self.remote_tags(), before)

    def test_stale_or_divergent_untagged_commit_is_not_released(self):
        self.tag("v1.0.0")
        older = self.commit()
        self.assert_published("v1.0.1", self.commit())
        before = self.remote_tags()
        self.git("checkout", "--detach", older)
        divergent = self.commit("divergent commit")
        for head in (older, divergent):
            with self.subTest(head=head):
                self.git("checkout", "--detach", head)
                result = self.run_action()
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("ancestor of HEAD", result.stdout)
                self.assertEqual(self.remote_tags(), before)
        # An already-tagged old commit remains a successful no-op.
        self.git("checkout", "--detach", self.base)
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.remote_tags(), before)

    def test_failed_head_tag_lookup_does_not_publish_another_tag(self):
        self.tag("v1.0.0")
        real_git = shutil.which("git")
        assert real_git is not None
        shim = self.scratch / "git"
        shim.write_text(
            "#!/usr/bin/env bash\n"
            'if [[ "$1" == tag && "$2" == --points-at ]]; then\n'
            '  echo "injected points-at failure" >&2\n'
            "  exit 128\n"
            "fi\n"
            f'exec {shlex.quote(real_git)} "$@"\n'
        )
        shim.chmod(0o755)
        before = self.remote_tags()
        result = self.run_action(PATH=f"{self.scratch}:{os.environ['PATH']}")
        self.assertEqual(result.returncode, 128, result.stdout + result.stderr)
        self.assertIn("injected points-at failure", result.stderr)
        self.assertEqual(self.remote_tags(), before)

    def test_long_tag_history_does_not_break_either_lookup(self):
        # A packed history large enough to overflow a pipe if grep -q or head exits early.
        refs = "".join(f"create refs/tags/v1.0.{patch} {self.base}\n" for patch in range(20_000))
        self.git("update-ref", "--stdin", input=refs)
        self.git("pack-refs", "--all")
        self.assert_published("v1.0.20000", self.commit())
        before = self.remote_tags()
        self.git("checkout", "--detach", self.base)
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("HEAD is already tagged:", result.stdout)
        self.assertEqual(self.remote_tags(), before)


class Workflow(unittest.TestCase):
    def test_pending_runs_queue_instead_of_replacing_each_other(self):
        self.assertRegex(WORKFLOW.read_text(), r"(?m)^concurrency:\n(?:  [^\n]*\n)*  queue: max\s*$")

    def test_tags_the_commit_that_test_passed_on_main(self):
        workflow = yaml.safe_load(WORKFLOW.read_text())
        # YAML 1.1 reads the key `on` as true.
        self.assertEqual(workflow[True]["workflow_run"]["workflows"], ["Test"])
        self.assertEqual(workflow[True]["workflow_run"]["branches"], ["main"])
        checkout, tag = workflow["jobs"]["tag"]["steps"]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        # Without a ref, a workflow_run job checks out the newest main, which Test may not have passed.
        self.assertEqual(checkout["with"]["ref"], "${{ github.event.workflow_run.head_sha }}")
        self.assertEqual(tag["run"], "bash tag/run.sh")

    def test_tags_only_after_a_passing_main_push_test(self):
        # workflow_run also fires for pull request Test runs, a fork's branch named main included, and Tag holds a
        # write token, so the job must require a successful push run.
        self.assertRegex(
            WORKFLOW.read_text(),
            r"(?m)^    if: github\.event\.workflow_run\.conclusion == 'success'"
            r" && github\.event\.workflow_run\.event == 'push'$",
        )


if __name__ == "__main__":
    unittest.main()
