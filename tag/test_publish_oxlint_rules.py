"""The npm publish workflow keeps its publishing token away from dependency, build and test code."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
PUBLISH = WORKFLOWS / "publish-oxlint-rules.yml"
TRUSTED_ACTIONS = re.compile(r"actions/(checkout|setup-node)@[0-9a-f]{40}")
PUBLISH_COMMAND = "npm publish --ignore-scripts --provenance --access public"
# npm's own code, at an exact version, with no lifecycle scripts.
TRUSTED_COMMANDS = re.compile(rf"npm install --global --ignore-scripts npm@\d+\.\d+\.\d+|{re.escape(PUBLISH_COMMAND)}")


def jobs(workflow: Path) -> dict[str, dict]:
    return yaml.safe_load(workflow.read_text())["jobs"]


def can_publish(job: dict) -> bool:
    return job.get("permissions", {}).get("id-token") == "write"


def untrusted(step: dict) -> str | None:
    """The action or command in `step` that may not run beside the publishing token."""
    if "uses" in step:
        return None if TRUSTED_ACTIONS.fullmatch(step["uses"]) else step["uses"]
    return None if TRUSTED_COMMANDS.fullmatch(step["run"].strip()) else step["run"]


class PublishOxlintRules(unittest.TestCase):
    def setUp(self) -> None:
        self.jobs = jobs(PUBLISH)
        self.publishers = {name: job for name, job in self.jobs.items() if can_publish(job)}

    def test_only_checkout_node_and_npm_run_beside_the_publishing_token(self) -> None:
        self.assertEqual(yaml.safe_load(PUBLISH.read_text())["permissions"], {"contents": "read"})
        self.assertEqual(list(self.publishers), ["publish"])
        found = [found for step in self.publishers["publish"]["steps"] if (found := untrusted(step))]
        self.assertEqual(found, [])

    def test_publishes_the_package_once_from_the_tagged_commit(self) -> None:
        steps = self.publishers["publish"]["steps"]
        checkouts = [i for i, step in enumerate(steps) if step.get("uses", "").startswith("actions/checkout@")]
        publishes = [i for i, step in enumerate(steps) if step.get("run", "").strip() == PUBLISH_COMMAND]
        self.assertEqual((len(checkouts), len(publishes)), (1, 1))
        self.assertLess(checkouts[0], publishes[0])
        checkout = steps[checkouts[0]].get("with", {})
        self.assertNotIn("repository", checkout)
        self.assertIn(checkout.get("ref"), (None, "${{ github.sha }}"))
        self.assertEqual(steps[publishes[0]].get("working-directory"), "oxlint-rules")

    def test_publishing_waits_for_the_tests(self) -> None:
        needed = self.jobs[self.publishers["publish"]["needs"]]
        commands = [step.get("run", "") for step in needed["steps"]]
        self.assertIn("make parity rules max-props plugin-typecheck", commands)
        # Either key, on a job or a step, can skip a check or publish despite its failure.
        for job in (needed, self.publishers["publish"]):
            for part in (job, *job["steps"]):
                self.assertFalse({"if", "continue-on-error"} & part.keys(), part.get("name", part))

    def test_pnpm_is_pinned_to_an_exact_version(self) -> None:
        pins = {
            (workflow.name, str(step["with"]["version"]))
            for workflow in WORKFLOWS.glob("*.yml")
            for job in jobs(workflow).values()
            for step in job["steps"]
            if step.get("uses", "").startswith("pnpm/action-setup@")
        }
        self.assertLessEqual({"test.yml", PUBLISH.name}, {name for name, _ in pins})
        for name, version in pins:
            self.assertRegex(version, r"^\d+\.\d+\.\d+$", name)


if __name__ == "__main__":
    unittest.main()
