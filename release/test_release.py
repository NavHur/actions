"""The release workflows' own steps, run in a scratch repository with a stand-in for `gh`.

Run from the repository root: python3 -m unittest discover -s release -p "test_*.py"
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TAG = "pbp-complexity-v1.2.3"
# A release kept as release.json (its assets' states and its notes) with the assets' bytes in assets/.
GH = """\
#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
home = pathlib.Path(os.environ["FAKE_GH"])
state, assets = home / "release.json", home / "assets"
command, args = sys.argv[1:3], sys.argv[3:]
def option(name):
    return args[args.index(name) + 1]
if sys.argv[1] == "api":
    print((home / "tag_sha").read_text())
    sys.exit()
if command == ["release", "create"]:
    state.write_text(json.dumps({"body": "", "assets": {}}))
    sys.exit()
if not state.exists():
    sys.exit("release not found")
release = json.loads(state.read_text())
if command == ["release", "view"]:
    release["assets"] = [{"name": name, "state": value} for name, value in release["assets"].items()]
    print(json.dumps(release))
    sys.exit()
if command == ["release", "download"]:
    name = option("--pattern")
    target = pathlib.Path(option("--output")) if "--output" in args else pathlib.Path(option("--dir"), name)
    if target.exists() and "--clobber" not in args:
        sys.exit(f"{target} already exists (use `--clobber` to overwrite file)")
    shutil.copy(assets / name, target)
elif command == ["release", "delete-asset"]:
    del release["assets"][args[1]]
elif command == ["release", "upload"]:
    for path in map(pathlib.Path, args[1:]):
        if path.name in release["assets"]:
            sys.exit(f"asset under the same name already exists: {path.name}")
        shutil.copy(path, assets)
        release["assets"][path.name] = "uploaded"
elif command == ["release", "edit"]:
    release["body"] = pathlib.Path(option("--notes-file")).read_text().strip()
else:
    sys.exit(f"unexpected gh command: {sys.argv[1:]}")
state.write_text(json.dumps(release))
"""


def job(workflow: str, name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())["jobs"][name]


def step(workflow: str, job_name: str, prefix: str) -> dict:
    [found] = [s for s in job(workflow, job_name)["steps"] if s.get("name", "").startswith(prefix)]
    return found


class ScratchCheckout(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.repo = self.scratch / "repo"
        shutil.copytree(ROOT / "release", self.repo / "release")

    def run_step(self, step: dict, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-e", "-c", step["run"]],
            cwd=self.repo,
            env={**os.environ, **env},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )


class VerifyTag(ScratchCheckout):
    RELEASES = (
        ("pbp-complexity-v", step("release-pbp-complexity.yml", "verify", "The tag names")),
        ("oxlint-rules-v", step("publish-oxlint-rules.yml", "test", "The tag names")),
    )
    # Each package's committed version, in RELEASES order. They differ so that reading the other manifest fails.
    VERSIONS = ("1.2.3", "4.5.6")

    def setUp(self):
        super().setUp()
        cargo, oxlint = self.VERSIONS
        (self.repo / "Cargo.toml").write_text(f'[workspace.package]\nversion = "{cargo}"\n')
        (self.repo / "oxlint-rules").mkdir()
        (self.repo / "oxlint-rules/package.json").write_text(json.dumps({"version": oxlint}))
        self.git("init", "-q")
        self.on_main = self.commit()
        self.git("update-ref", "refs/remotes/origin/main", self.on_main)
        self.off_main = self.commit()

    def git(self, *args: str) -> str:
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(command, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self) -> str:
        self.git("commit", "-q", "--allow-empty", "-m", "change")
        return self.git("rev-parse", "HEAD").strip()

    def assert_answers(self, tagged: tuple[str, str], commit: str, status: int, message: str) -> None:
        """Tags each release with its `tagged` version. `{own}` in `message` is the version its manifest holds."""
        for (prefix, verify), version, own in zip(self.RELEASES, tagged, self.VERSIONS, strict=True):
            with self.subTest(prefix=prefix):
                result = self.run_step(verify, TAG=prefix + version, GITHUB_SHA=commit)
                self.assertEqual(result.returncode, status, result.stdout)
                self.assertIn(message.format(own=own), result.stdout)

    def test_the_committed_version_on_main_passes(self):
        self.assert_answers(self.VERSIONS, self.on_main, 0, "")

    def test_the_other_packages_version_is_refused(self):
        self.assert_answers(self.VERSIONS[::-1], self.on_main, 1, "'s version {own}")

    def test_a_commit_off_main_is_refused(self):
        self.assert_answers(self.VERSIONS, self.off_main, 1, f"points to {self.off_main}, which is not on main")


class PublishBinaries(ScratchCheckout):
    ARCHIVES = ("pbp-complexity-a.tar.gz", "pbp-complexity-b.tar.gz")

    def setUp(self):
        super().setUp()
        self.gh = self.scratch / "gh-state"
        (self.gh / "assets").mkdir(parents=True)
        (self.gh / "tag_sha").write_text("built")
        binary = self.scratch / "bin/gh"
        binary.parent.mkdir()
        binary.write_text(GH)
        binary.chmod(0o755)

    def publish(self, build: str) -> subprocess.CompletedProcess:
        dist = self.repo / "dist"
        if dist.exists():
            shutil.rmtree(dist)
        dist.mkdir()
        for name in self.ARCHIVES:
            (dist / name).write_text(f"{name} from {build}")
        path = f"{self.scratch / 'bin'}{os.pathsep}{os.environ['PATH']}"
        publish = step("release-pbp-complexity.yml", "publish", "Attach the binaries")
        return self.run_step(
            publish, PATH=path, FAKE_GH=str(self.gh), TAG=TAG, GITHUB_SHA="built", GH_REPO="NavHur/actions"
        )

    def publish_first(self) -> None:
        result = self.publish("first")
        self.assertEqual(result.returncode, 0, result.stdout)

    def release(self) -> dict:
        return json.loads((self.gh / "release.json").read_text())

    def save_release(self, release: dict) -> None:
        (self.gh / "release.json").write_text(json.dumps(release))

    def asset_contents(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in (self.gh / "assets").iterdir()}

    def assert_published(self, builds: dict[str, str]) -> None:
        """The release holds each archive from the named build, and its checksums and notes agree with them."""
        contents = {name: f"{name} from {build}" for name, build in builds.items()}
        sums = "".join(f"{hashlib.sha256(text.encode()).hexdigest()}  {name}\n" for name, text in contents.items())
        contents["SHA256SUMS"] = sums
        self.assertEqual(self.asset_contents(), contents)
        self.assertEqual(self.release(), {"body": sums.strip(), "assets": dict.fromkeys(contents, "uploaded")})

    def test_a_first_run_publishes_every_archive_and_its_checksum(self):
        result = self.publish("first")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assert_published(dict.fromkeys(self.ARCHIVES, "first"))

    def test_a_rerun_keeps_what_is_published(self):
        self.publish_first()
        result = self.publish("rebuild")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assert_published(dict.fromkeys(self.ARCHIVES, "first"))

    def test_a_rerun_finishes_an_interrupted_upload(self):
        kept, interrupted = self.ARCHIVES
        (self.gh / "assets" / kept).write_text(f"{kept} from first")
        state = {"body": "", "assets": {kept: "uploaded", interrupted: "starter"}}
        self.save_release(state)
        result = self.publish("rebuild")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assert_published({kept: "first", interrupted: "rebuild"})

    def test_archives_that_cannot_match_the_release_notes_are_refused(self):
        self.publish_first()
        release = self.release()
        del release["assets"][self.ARCHIVES[1]]
        self.save_release(release)
        result = self.publish("rebuild")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("cannot satisfy existing release notes", result.stdout)
        self.assertEqual(self.release(), release)

    def test_a_rerun_writes_the_notes_that_match_the_published_checksums(self):
        self.publish_first()
        self.save_release(self.release() | {"body": ""})
        result = self.publish("rebuild")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assert_published(dict.fromkeys(self.ARCHIVES, "first"))

    def test_archives_that_cannot_match_the_published_checksums_are_refused(self):
        self.publish_first()
        release = self.release()
        release["body"] = ""
        del release["assets"][self.ARCHIVES[1]]
        self.save_release(release)
        assets = self.asset_contents()
        result = self.publish("rebuild")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("--- published-sums", result.stdout)
        self.assertEqual(self.release(), release)
        self.assertEqual(self.asset_contents(), assets)

    def test_a_tag_moved_since_the_build_publishes_nothing(self):
        (self.gh / "tag_sha").write_text("moved")
        result = self.publish("first")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(f"{TAG} now points to moved, not the built built", result.stdout)
        self.assertFalse((self.gh / "release.json").exists())


class Order(unittest.TestCase):
    def test_binaries_are_built_after_the_tag_is_verified_and_published_after_that(self):
        self.assertEqual(job("release-pbp-complexity.yml", "build")["needs"], "verify")
        self.assertEqual(job("release-pbp-complexity.yml", "publish")["needs"], "build")

    def test_publish_checks_out_the_script_before_it_downloads_the_archives(self):
        # Checkout cleans the workspace, so running it after the download would delete dist/.
        checkout, download, publish = job("release-pbp-complexity.yml", "publish")["steps"]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertNotIn("ref", checkout.get("with", {}))
        self.assertTrue(download["uses"].startswith("actions/download-artifact@"))
        self.assertEqual(publish["run"], "bash release/publish_binaries.sh")


if __name__ == "__main__":
    unittest.main()
