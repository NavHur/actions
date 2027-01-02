"""The Test workflow's job layout."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/test.yml"


class Jobs(unittest.TestCase):
    def test_the_crate_and_parity_build_in_separate_jobs(self) -> None:
        # Run in one job, their cold builds add up to more than 2 minutes.
        jobs = re.split(r"(?m)^  (?=[\w-]+:$)", WORKFLOW.read_text().split("\njobs:\n")[1])
        targets = [set(re.findall(r"(?m)^      - run: make (rust|parity)$", job)) for job in jobs]
        self.assertEqual(sorted(sorted(found) for found in targets if found), [["parity"], ["rust"]])


if __name__ == "__main__":
    unittest.main()
