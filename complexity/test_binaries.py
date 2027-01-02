"""Installing pinned binaries directly over HTTPS and via `gh release download` fallback.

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
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from binaries import TARGETS

BINARIES = Path(__file__).resolve().parent / "binaries.py"


class ReleaseServer(HTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), ReleaseHandler)
        self.assets: dict[str, bytes] = {}
        self.requests: list[str] = []


class ReleaseHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        server = self.server
        assert isinstance(server, ReleaseServer)
        server.requests.append(self.path)
        data = server.assets.get(self.path)
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


def make_archive(name: str, body: bytes) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        member = tarfile.TarInfo(name)
        member.size = len(body)
        archive.addfile(member, io.BytesIO(body))
    return buf.getvalue()


class Install(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.home = self.scratch / "home"
        self.release = self.scratch / "release.tar.gz"
        self.release.write_bytes(make_archive("tool", b"new"))
        gh = self.scratch / "bin/gh"
        gh.parent.mkdir()
        # The arguments after --output are the destination and --clobber.
        gh.write_text(f'#!/bin/sh\nwhile [ "$1" != --output ]; do shift; done\nexec cp "{self.release}" "$2"\n')
        gh.chmod(0o755)
        self.link = self.home / ".local/bin/tool"
        self.link.parent.mkdir(parents=True)
        self.link.write_text("old")
        self.server = ReleaseServer()
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def install(
        self, sha256: str, extra_binaries: dict[str, dict] | None = None, extra_args: list[str] | None = None
    ) -> subprocess.CompletedProcess:
        entry = {"repo": "NavHur/tool", "tag": "v2", "sha256": dict.fromkeys(TARGETS.values(), sha256)}
        manifest_data = {"binaries": {"tool": entry, **(extra_binaries or {})}}
        manifest = self.scratch / "binaries.json"
        manifest.write_text(json.dumps(manifest_data))
        env = {
            **os.environ,
            "HOME": str(self.home),
            "PATH": f"{self.scratch / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_SERVER_URL": f"http://127.0.0.1:{self.server.server_port}",
        }
        command = [
            sys.executable,
            str(BINARIES),
            str(manifest),
            str(self.scratch / "backup"),
            "--apply",
            *(extra_args or []),
        ]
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

    def test_direct_https_download_installs_without_calling_gh(self):
        data = self.release.read_bytes()
        self.release.unlink()  # gh fallback would fail if called
        for target in TARGETS.values():
            self.server.assets[f"/NavHur/tool/releases/download/v2/tool-{target}.tar.gz"] = data
        result = self.install(hashlib.sha256(data).hexdigest())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.link.read_text(), "new")
        self.assertEqual(len(self.server.requests), 1)

    def test_only_flag_installs_only_the_requested_binaries(self):
        other_data = make_archive("other", b"other-bin")
        for target in TARGETS.values():
            self.server.assets[f"/NavHur/other/releases/download/v1/other-{target}.tar.gz"] = other_data
        other_entry = {
            "repo": "NavHur/other",
            "tag": "v1",
            "sha256": dict.fromkeys(TARGETS.values(), hashlib.sha256(other_data).hexdigest()),
        }
        result = self.install(
            self.released_sha256(), extra_binaries={"other": other_entry}, extra_args=["--only", "other"]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.home / ".local/bin/other").read_text(), "other-bin")
        self.assert_old_binary_stays()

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
