from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ACTION = HERE / "action.yml"
BINARIES = HERE.parent / "complexity" / "binaries.json"
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
GODOT_SUMS = {
    "x86_64": "c7ff14fd28472c8d4f193043de30278dcf7e5241a1dcf7566b02e27addaa33ba",
    "arm64": "8f527179cd4ae58b402fa265fe817dc505e5b6b14574f309efe57113be562ac1",
}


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
                "godot-guard-version": "0.7.1",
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

    def test_godot_guard_default_matches_binaries_json(self) -> None:
        entry = json.loads(BINARIES.read_text())["binaries"]["godot-guard"]
        self.assertEqual(entry["tag"], "v" + self.action["inputs"]["godot-guard-version"]["default"])
        for target in ("aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu"):
            self.assertRegex(entry["sha256"][target], r"^[0-9a-f]{64}$")

    def test_import_cache_only_with_godot(self) -> None:
        by_id = {step["id"]: step for step in self.steps if "id" in step}
        for step_id in ("import-key", "import-cache"):
            condition = by_id[step_id]["if"]
            self.assertIn("inputs.install-godot == 'true'", condition)
            self.assertIn("inputs.restore-import-cache == 'true'", condition)


if __name__ == "__main__":
    unittest.main()
