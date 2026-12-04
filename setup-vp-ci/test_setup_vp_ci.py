from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ACTION = Path(__file__).resolve().parent / "action.yml"
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


# Stub vp records each argument; node reads the fixture package version.
STUBS = {
    "vp": 'printf "%s\\n" "$@" >> "$CALLS"\n',
    "node": (
        """[[ $# == 2 && $1 == -p && $2 == "require('./node_modules/@playwright/test/package.json').version" ]] """
        "|| exit 1\n"
        """python3 -c 'import json; print(json.load(open("node_modules/@playwright/test/package.json"))["version"])'\n"""
    ),
}


def run_step(script: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Runs a step's script as Actions does (bash -e -o pipefail), with the stubs first on PATH."""
    bin_dir = cwd / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in STUBS.items():
        (bin_dir / name).write_text("#!/usr/bin/env bash\n" + body)
        (bin_dir / name).chmod(0o755)
    full_env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "CALLS": str(cwd / "calls"),
        "GITHUB_OUTPUT": str(cwd / "github_output"),
        **env,
    }
    command = ["bash", "-e", "-o", "pipefail", "-c", script]
    return subprocess.run(command, cwd=cwd, env=full_env, capture_output=True, text=True, timeout=60)


class SetupVpCiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ACTION.read_text()
        self.action = yaml.safe_load(self.text)

    def test_composite(self) -> None:
        self.assertEqual(self.action["runs"]["using"], "composite")

    def test_inputs_and_defaults(self) -> None:
        defaults = {name: spec.get("default") for name, spec in self.action["inputs"].items()}
        self.assertEqual(
            defaults,
            {
                "vp-version": "",
                "node-version": "",
                "node-version-file": "",
                "working-directory": ".",
                "cache": "false",
                "cache-toolchain": "true",
                "install-args": "--frozen-lockfile",
                "expose-cache-runtime": "false",
                "install-playwright": "false",
            },
        )

    def test_every_use_pinned_with_version_comment(self) -> None:
        uses = [step["uses"] for step in self.action["runs"]["steps"] if "uses" in step]
        self.assertEqual(len(uses), 3)
        for use in uses:
            self.assertRegex(use, PINNED)
            self.assertRegex(self.text, re.escape(use) + r" # v\d+\.\d+\.\d+")

    def test_setup_vp_skips_install(self) -> None:
        setup = self.action["runs"]["steps"][0]
        self.assertTrue(setup["uses"].startswith("voidzero-dev/setup-vp@"))
        self.assertIs(setup["with"]["run-install"], False)
        self.assertEqual(setup["with"]["working-directory"], "${{ inputs.working-directory }}")

    def step_running(self, needle: str) -> dict:
        return next(step for step in self.action["runs"]["steps"] if needle in step.get("run", ""))

    def test_install_runs_vp_install_with_split_args(self) -> None:
        step = self.step_running("vp install")
        self.assertNotIn("if", step)
        self.assertEqual(step["working-directory"], "${{ inputs.working-directory }}")
        self.assertEqual(step["env"]["INSTALL_ARGS"], "${{ inputs.install-args }}")
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            result = run_step(step["run"], cwd, {"INSTALL_ARGS": "--frozen-lockfile --prefer-offline"})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((cwd / "calls").read_text(), "install\n--frozen-lockfile\n--prefer-offline\n")

    def test_playwright_version_step_reads_installed_version(self) -> None:
        step = self.step_running("@playwright/test")
        self.assertEqual(step["if"], "inputs.install-playwright == 'true'")
        self.assertEqual(step["working-directory"], "${{ inputs.working-directory }}")
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            package = cwd / "node_modules/@playwright/test/package.json"
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({"version": "1.99.3"}))
            result = run_step(step["run"], cwd, {})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((cwd / "github_output").read_text(), "version=1.99.3\n")

    def test_playwright_installs_chromium_headless_shell(self) -> None:
        step = self.step_running("playwright install")
        self.assertEqual(step["working-directory"], "${{ inputs.working-directory }}")
        self.assertEqual(
            step["if"],
            "inputs.install-playwright == 'true' && (runner.arch == 'ARM64' || "
            "steps.playwright-cache.outputs.cache-hit != 'true')",
        )
        with tempfile.TemporaryDirectory() as scratch:
            cwd = Path(scratch)
            result = run_step(step["run"], cwd, {})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                (cwd / "calls").read_text(), "exec\nplaywright\ninstall\n--with-deps\n--only-shell\nchromium\n"
            )


if __name__ == "__main__":
    unittest.main()
