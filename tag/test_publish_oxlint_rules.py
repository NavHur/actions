"""The npm publish workflow keeps its publishing token away from dependency, build and test code."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
PUBLISH = WORKFLOWS / "publish-oxlint-rules.yml"
TRUSTED_ACTIONS = {"actions/checkout", "actions/setup-node"}
# npm's own code, at an exact version, with no lifecycle scripts.
TRUSTED_COMMANDS = re.compile(
    r"npm install --global --ignore-scripts npm@\d+\.\d+\.\d+|npm publish --ignore-scripts --provenance --access public"
)


def jobs(workflow: Path) -> dict[str, dict]:
    return yaml.safe_load(workflow.read_text())["jobs"]


def can_publish(job: dict) -> bool:
    return job.get("permissions", {}).get("id-token") == "write"


def untrusted(step: dict) -> str | None:
    """The action or command in `step` that may not run beside the publishing token."""
    if "uses" in step:
        return None if step["uses"].split("@")[0] in TRUSTED_ACTIONS else step["uses"]
    return None if TRUSTED_COMMANDS.fullmatch(step["run"].strip()) else step["run"]


class PublishOxlintRules(unittest.TestCase):
    def setUp(self) -> None:
        self.jobs = jobs(PUBLISH)
        self.publishers = {name: job for name, job in self.jobs.items() if can_publish(job)}

    def test_only_checkout_node_and_npm_run_beside_the_publishing_token(self) -> None:
        self.assertNotIn("id-token", yaml.safe_load(PUBLISH.read_text())["permissions"])
        self.assertEqual(list(self.publishers), ["publish"])
        found = [found for step in self.publishers["publish"]["steps"] if (found := untrusted(step))]
        self.assertEqual(found, [])

    def test_publishing_waits_for_the_tests(self) -> None:
        needed = self.jobs[self.publishers["publish"]["needs"]]
        commands = [step.get("run", "") for step in needed["steps"]]
        self.assertIn("make parity rules max-props plugin-typecheck", commands)

    def test_pnpm_is_pinned_to_an_exact_version(self) -> None:
        versions = {
            f"{workflow.name}: {step['with']['version']}"
            for workflow in WORKFLOWS.glob("*.yml")
            for job in jobs(workflow).values()
            for step in job["steps"]
            if step.get("uses", "").startswith("pnpm/action-setup@")
        }
        self.assertEqual(len(versions), 2)
        for version in versions:
            self.assertRegex(version, r": \d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
