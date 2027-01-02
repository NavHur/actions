from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ACTION = HERE / "action.yml"
INSTALL_GUARD = HERE / "install_guard.sh"
BINARIES = HERE.parent / "complexity" / "binaries.json"
CI_CACHE = HERE.parent / "ci-cache" / "ci_cache.py"
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
# Records the release URL and copies the matching fixture (FIXTURE_GODOT or FIXTURE_GUARD) to the requested path.
STUB_CURL = (
    'dest=""; url=""\n'
    "while (($#)); do\n"
    "  if [[ $1 == -o ]]; then dest=$2; shift 2; continue; fi\n"
    "  url=$1; shift\n"
    "done\n"
    'printf "%s\\n" "$url" >> "$RUNNER_TEMP/download-urls"\n'
    'if [[ $url == *godot-guard* ]]; then exec cp "$FIXTURE_GUARD" "$dest"; fi\n'
    'exec cp "$FIXTURE_GODOT" "$dest"\n'
)
GODOT_SUMS = {
    "x86_64": "c7ff14fd28472c8d4f193043de30278dcf7e5241a1dcf7566b02e27addaa33ba",
    "arm64": "8f527179cd4ae58b402fa265fe817dc505e5b6b14574f309efe57113be562ac1",
}


def run_step(script: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Runs a step's script as Actions does (bash -e -o pipefail), with the stub curl first on PATH."""
    bin_dir = cwd / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "curl").write_text("#!/usr/bin/env bash\n" + STUB_CURL)
    (bin_dir / "curl").chmod(0o755)
    full_env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "RUNNER_TEMP": str(cwd),
        "GITHUB_PATH": str(cwd / "github_path"),
        "GITHUB_OUTPUT": str(cwd / "github_output"),
        **env,
    }
    command = ["bash", "-e", "-o", "pipefail", "-c", script]
    return subprocess.run(command, cwd=cwd, env=full_env, capture_output=True, text=True, timeout=60)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_guard_fixture(cwd: Path, pinned_digest: str | None = None) -> tuple[Path, Path]:
    fixture = cwd / "guard-fixture.tar.gz"
    with tarfile.open(fixture, "w:gz") as archive:
        info = tarfile.TarInfo("godot-guard")
        info.size = len(b"#!/bin/sh\n")
        archive.addfile(info, io.BytesIO(b"#!/bin/sh\n"))
    target = "x86_64-unknown-linux-gnu"
    binaries = cwd / "binaries.json"
    digest = pinned_digest or sha256(fixture)
    binaries.write_text(json.dumps({"binaries": {"godot-guard": {"tag": "v9.8.7", "sha256": {target: digest}}}}))
    return fixture, binaries


class SetupGodotTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ACTION.read_text()
        self.action = yaml.safe_load(self.text)
        self.steps = self.action["runs"]["steps"]

    def test_inputs_and_outputs(self) -> None:
        defaults = {name: spec.get("default") for name, spec in self.action["inputs"].items()}
        self.assertEqual(
            defaults,
            {
                "godot-version": "4.7.1-stable",
                "install-godot": "true",
                "restore-import-cache": "true",
            },
        )
        self.assertEqual(set(self.action["outputs"]), {"import-cache-hit", "import-cache-key"})

    def test_every_use_pinned_with_version_comment(self) -> None:
        uses = [step["uses"] for step in self.steps if "uses" in step]
        self.assertEqual(len(uses), 2)
        for use in uses:
            self.assertRegex(use, PINNED)
            self.assertRegex(self.text, re.escape(use) + r" # v\d+\.\d+\.\d+")

    def test_godot_checksums_for_both_arches(self) -> None:
        for arch, digest in GODOT_SUMS.items():
            self.assertIn(f"[4.7.1-stable/{arch}]={digest}", self.text)

    def test_binaries_json_pins_both_linux_targets(self) -> None:
        entry = json.loads(BINARIES.read_text())["binaries"]["godot-guard"]
        self.assertRegex(entry["tag"], r"^v\d+\.\d+\.\d+$")
        for target in ("aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu"):
            self.assertRegex(entry["sha256"][target], r"^[0-9a-f]{64}$")

    def step_running(self, needle: str) -> str:
        return next(step["run"] for step in self.steps if needle in step.get("run", ""))

    def godot_download(
        self, cwd: Path, pin_fixture: bool, restore_import_cache: str = "false"
    ) -> subprocess.CompletedProcess[str]:
        """Downloads a Godot fixture zip alongside godot-guard; pin_fixture swaps the x86_64 checksum."""
        fixture = cwd / "fixture.zip"
        with zipfile.ZipFile(fixture, "w") as archive:
            # A bare ZipInfo has a fixed date, so every call builds a zip with the same checksum.
            archive.writestr(zipfile.ZipInfo("Godot_v4.7.1-stable_linux.x86_64"), "#!/bin/sh\n")
        guard_fixture, binaries = make_guard_fixture(cwd)
        script = self.step_running("godot-builds")
        if pin_fixture:
            script = script.replace(GODOT_SUMS["x86_64"], sha256(fixture))
        env = {
            "VERSION": "4.7.1-stable",
            "GODOT_ARCH": "x86_64",
            "ZIPS": str(cwd / "godot-zip"),
            "DEST": str(cwd / "godot-bin"),
            "TARGET": "x86_64-unknown-linux-gnu",
            "BINARIES": str(binaries),
            "INSTALL_GUARD": str(INSTALL_GUARD),
            "CI_CACHE": str(CI_CACHE),
            "FLEET_CI_STATE": str(cwd / "fleet-ci"),
            "RESTORE_IMPORT_CACHE": restore_import_cache,
            "FIXTURE_GODOT": str(fixture),
            "FIXTURE_GUARD": str(guard_fixture),
        }
        return run_step(script, cwd, env)

    def test_godot_download_with_matching_checksum_installs(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            result = self.godot_download(cwd, pin_fixture=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.access(cwd / "godot-bin" / "godot", os.X_OK))
            self.assertTrue(os.access(cwd / ".venv" / "bin" / "godot-guard", os.X_OK))

    def test_godot_download_with_mismatched_checksum_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            result = self.godot_download(cwd, pin_fixture=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("FAILED", result.stdout)
            self.assertFalse((cwd / "godot-bin" / "godot").exists())

    def cached_zip(self, cwd: Path) -> Path:
        cached = cwd / "godot-zip" / "Godot_v4.7.1-stable_linux.x86_64.zip"
        cached.parent.mkdir()
        return cached

    def test_a_cached_godot_with_another_checksum_is_downloaded_again(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            with zipfile.ZipFile(self.cached_zip(cwd), "w") as archive:
                archive.writestr("Godot_v4.7.1-stable_linux.x86_64", "#!/bin/sh\necho planted\n")
            result = self.godot_download(cwd, pin_fixture=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((cwd / "godot-bin" / "godot").read_text(), "#!/bin/sh\n")

    def test_a_cached_godot_with_its_checksum_is_not_downloaded(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            first = self.godot_download(cwd, pin_fixture=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            (cwd / "download-urls").unlink()
            result = self.godot_download(cwd, pin_fixture=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            urls = (cwd / "download-urls").read_text().splitlines()
            self.assertFalse(any("godot-builds" in url for url in urls))

    def test_the_cache_holds_what_the_install_step_verifies(self) -> None:
        cache = next(step for step in self.steps if step.get("uses", "").startswith("actions/cache@"))
        install = next(step for step in self.steps if "godot-builds" in step.get("run", ""))
        self.assertEqual(cache["with"]["path"], install["env"]["ZIPS"])
        self.assertEqual(install["if"], cache["if"])  # a cache hit must not skip the check

    def guard_install(self, cwd: Path, pinned_digest: str | None = None) -> subprocess.CompletedProcess[str]:
        fixture, binaries = make_guard_fixture(cwd, pinned_digest=pinned_digest)
        env = {
            "TARGET": "x86_64-unknown-linux-gnu",
            "BINARIES": str(binaries),
            "INSTALL_GUARD": str(INSTALL_GUARD),
            "FIXTURE_GUARD": str(fixture),
        }
        guard_only = next(step["run"] for step in self.steps if step.get("if") == "inputs.install-godot != 'true'")
        return run_step(guard_only, cwd, env)

    def test_guard_default_version_comes_from_binaries_json(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            result = self.guard_install(cwd)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.access(cwd / ".venv" / "bin" / "godot-guard", os.X_OK))
            self.assertEqual(
                (cwd / "download-urls").read_text().strip(),
                "https://github.com/NavHur/godot-guard/releases/download/v9.8.7/godot-guard-x86_64-unknown-linux-gnu.tar.gz",
            )

    def test_a_committed_json_module_does_not_choose_the_guard(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            (cwd / "json.py").write_text("raise SystemExit('imported the checkout')\n")
            result = self.guard_install(cwd)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_guard_mismatched_checksum_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            result = self.guard_install(cwd, pinned_digest="0" * 64)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("FAILED", result.stdout)
            self.assertFalse((cwd / ".venv" / "bin" / "godot-guard").exists())

    def test_import_cache_only_with_godot(self) -> None:
        by_id = {step["id"]: step for step in self.steps if "id" in step}
        self.assertEqual(by_id["import-key"]["if"], "inputs.install-godot == 'true'")
        self.assertIn("inputs.install-godot == 'true'", by_id["import-cache"]["if"])
        self.assertIn("inputs.restore-import-cache == 'true'", by_id["import-cache"]["if"])


if __name__ == "__main__":
    unittest.main()
