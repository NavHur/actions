from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

ACTION = Path(__file__).resolve().parent / "action.yml"
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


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


if __name__ == "__main__":
    unittest.main()
