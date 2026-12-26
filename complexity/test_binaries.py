"""Installing a pinned binary over an older one, with a stand-in for `gh release download`.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_binaries.py"
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from binaries import TARGETS

BINARIES = Path(__file__).resolve().parent / "binaries.py"


class Install(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.home = self.scratch / "home"
        self.release = self.scratch / "release.tar.gz"
        with tarfile.open(self.release, "w:gz") as archive:
            member = tarfile.TarInfo("tool")
            member.size = len(b"new")
            archive.addfile(member, io.BytesIO(b"new"))
        gh = self.scratch / "bin/gh"
        gh.parent.mkdir()
        # The arguments after --output are the destination and --clobber.
        gh.write_text(f'#!/bin/sh\nwhile [ "$1" != --output ]; do shift; done\nexec cp "{self.release}" "$2"\n')
        gh.chmod(0o755)
        self.link = self.home / ".local/bin/tool"
        self.link.parent.mkdir(parents=True)
        self.link.write_text("old")

    def install(self, sha256: str) -> subprocess.CompletedProcess:
        entry = {"repo": "NavHur/tool", "tag": "v2", "sha256": dict.fromkeys(TARGETS.values(), sha256)}
        manifest = self.scratch / "binaries.json"
        manifest.write_text(json.dumps({"binaries": {"tool": entry}}))
        env = {**os.environ, "HOME": str(self.home), "PATH": f"{self.scratch / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        command = [sys.executable, str(BINARIES), str(manifest), str(self.scratch / "backup"), "--apply"]
        return subprocess.run(command, env=env, capture_output=True, text=True, check=False)

    def released_sha256(self) -> str:
        return hashlib.sha256(self.release.read_bytes()).hexdigest()

    def assert_old_binary_stays(self):
        self.assertFalse(self.link.is_symlink())
        self.assertEqual(self.link.read_text(), "old")
        self.assertFalse((self.home / ".local/share/fleet/bin/tool").exists())

    def test_the_new_binary_replaces_the_old_one_which_is_backed_up(self):
        result = self.install(self.released_sha256())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.link.read_text(), "new")
        self.assertEqual((self.scratch / "backup/.local/bin/tool").read_text(), "old")

    def test_a_wrong_checksum_is_refused_and_installs_nothing(self):
        result = self.install("0" * 64)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"sha256 {self.released_sha256()} does not match binaries.json", result.stderr)
        self.assert_old_binary_stays()

    def test_a_failed_download_leaves_the_old_binary(self):
        sha256 = self.released_sha256()
        self.release.unlink()
        result = self.install(sha256)
        self.assertEqual(result.returncode, 1)
        self.assertIn("gh release download failed", result.stderr)
        self.assert_old_binary_stays()


if __name__ == "__main__":
    unittest.main()
