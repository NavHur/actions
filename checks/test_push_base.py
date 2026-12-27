"""The commit each check compares a push with, by running the actions' own steps against a stand-in GitHub API.

Run from the repository root: python3 -m unittest discover -s checks -p "test_push_base.py"
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml

ACTIONS = Path(__file__).resolve().parents[1]
OVERSIZED = "x" * 20_001 + "\n"  # over file-size's 20,000-byte cap
BASE_FIELDS = ("pull_request.base.sha", "merge_group.base_sha", "before")  # each is empty in the other events
BASE_EXPRESSION = f"${{{{ {' || '.join(f'github.event.{field}' for field in BASE_FIELDS)} }}}}"
PRINT_BASE = 'echo "base=$BASE"\n'


class RunsApi(HTTPServer):
    """A GitHub API that lists the `passing` commits as workflow runs, or answers with another `status`."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), RunsHandler)
        self.passing: list[str] = []
        self.status = 200
        self.error_headers: dict[str, str] = {}
        self.error_message = "Resource not accessible by integration"
        self.requests: list[tuple[str, dict[str, list[str]], str]] = []


class RunsHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        api, url = self.server, urlsplit(self.path)
        assert isinstance(api, RunsApi)
        query = parse_qs(url.query)
        api.requests.append((url.path, query, self.headers["Authorization"]))
        self.send_response(api.status)
        for name, value in api.error_headers.items():
            self.send_header(name, value)
        self.end_headers()
        size, page = int(query["per_page"][0]), int(query.get("page", ["1"])[0])
        runs = [{"head_sha": commit} for commit in api.passing[(page - 1) * size : page * size]]
        body = {"workflow_runs": runs} if api.status == 200 else {"message": api.error_message}
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, format: str, *args: object) -> None:
        pass


class PushBase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.passed, self.failed, self.head = (self.commit(name) for name in ("passed", "failed", "head"))
        self.api = RunsApi()
        self.api.passing = [self.passed]
        threading.Thread(target=self.api.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.api.shutdown)

    def git(self, *args: str) -> str:
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(command, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self, name: str, text: str = "small\n") -> str:
        (self.repo / f"{name}.txt").write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", name)
        return self.head_commit()

    def head_commit(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def merge(self, pull_request: str, main: str) -> None:
        """Check out the commit GitHub makes to test a pull request, whose first parent is the base branch."""
        self.git("checkout", "-q", main)
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request", pull_request)

    def run_step(self, action: str, base: str, script: Path | None = None, **env: str) -> subprocess.CompletedProcess:
        """Run the action's step as Actions does, with `script` in place of its run.sh when given."""
        [step] = yaml.safe_load((ACTIONS / action / "action.yml").read_text())["runs"]["steps"]
        values = {
            BASE_EXPRESSION: base,
            "${{ github.token }}": "job-token",
            "${{ github.action_path }}": str(ACTIONS / action),
            "${{ inputs.scope }}": "diff",
        }
        step_env = dict(step["env"])
        for name, value in step_env.items():
            for expression, result in values.items():
                value = value.replace(expression, result)
            step_env[name] = value
        if script:
            step_env["RUN"] = str(script)
        github = {
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF_TYPE": "branch",
            "GITHUB_REF_NAME": "main",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": self.head_commit(),
            "GITHUB_REPOSITORY": "NavHur/example",
            "GITHUB_WORKFLOW_REF": "NavHur/example/.github/workflows/test.yml@refs/heads/main",
            "GITHUB_API_URL": f"http://127.0.0.1:{self.api.server_port}",
        }
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", step["run"]],
            cwd=self.repo,
            env={**os.environ, **github, **step_env, **env},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def assert_base(self, expected: str, base: str | None = None, **env: str) -> str:
        """Every action hands its run.sh `expected` as BASE."""
        script = self.scratch / "print-base.sh"
        script.write_text(PRINT_BASE)
        output = ""
        for action in ("checks", "complexity", "file-size"):
            with self.subTest(action=action):
                result = self.run_step(action, self.failed if base is None else base, script, **env)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"base={expected}\n", result.stdout)
                output += result.stdout
        return output

    def test_a_violation_in_a_push_that_failed_fails_the_next_push(self):
        violating = self.commit("big", OVERSIZED)
        self.commit("unrelated")
        self.api.passing = [self.head]
        result = self.run_step("file-size", violating)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("big.txt: 20,002 bytes, new", result.stdout)

    def test_a_push_is_compared_with_the_last_passing_push_of_its_workflow_and_branch(self):
        self.assert_base(self.passed)
        path, query, authorization = self.api.requests[0]
        self.assertEqual(path, "/repos/NavHur/example/actions/workflows/test.yml/runs")
        self.assertEqual(
            {name: query[name] for name in ("branch", "event", "status")},
            {"branch": ["main"], "event": ["push"], "status": ["success"]},
        )
        self.assertEqual(authorization, "Bearer job-token")
        self.assertEqual(len(self.api.requests), 3)  # one page for each action

    def test_the_newest_of_two_passing_ancestors_is_chosen(self):
        self.commit("newest")
        self.api.passing = [self.failed, self.passed]
        self.assert_base(self.failed, base=self.head)

    def test_a_passing_ancestor_on_the_second_page_is_found(self):
        self.git("checkout", "-q", self.failed)
        self.api.passing = [self.head] * 100 + [self.passed]
        self.assert_base(self.passed)

    def test_a_passing_ancestor_past_githubs_search_cap_keeps_the_replaced_commit_and_warns(self):
        self.api.passing = [self.head] * 1000 + [self.passed]
        output = self.assert_base(self.failed)
        self.assertIn("::warning title=push base::", output)
        self.assertIn(f"replaced commit {self.failed}", output)
        self.assertEqual(max(int(query["page"][0]) for _, query, _ in self.api.requests), 10)

    def test_an_at_sign_in_the_workflow_and_branch_names_is_kept(self):
        self.assert_base(
            self.passed,
            GITHUB_REF_NAME="release@v2",
            GITHUB_REF="refs/heads/release@v2",
            GITHUB_WORKFLOW_REF="NavHur/example/.github/workflows/check@v2.yml@refs/heads/release@v2",
        )
        path, query, _ = self.api.requests[0]
        self.assertEqual(path, "/repos/NavHur/example/actions/workflows/check%40v2.yml/runs")
        self.assertEqual(query["branch"], ["release@v2"])

    def test_a_rerun_skips_its_own_commit_and_the_ones_after_it(self):
        self.git("checkout", "-q", self.failed)
        self.api.passing = [self.head, self.failed, self.passed]
        self.assert_base(self.passed)

    def test_a_passing_commit_that_a_force_push_dropped_is_skipped(self):
        self.api.passing = ["d" * 40, self.passed]
        self.assert_base(self.passed)

    def test_a_git_failure_fails_the_step_with_gits_message(self):
        (self.repo / ".git" / "objects" / self.failed[:2] / self.failed[2:]).unlink()
        result = self.run_step("file-size", self.failed)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("git merge-base --is-ancestor", result.stdout)
        self.assertIn(f"Could not read {self.failed}", result.stdout)

    def test_no_available_passing_ancestor_keeps_the_replaced_commit_and_warns(self):
        for passing in ([], ["d" * 40]):
            with self.subTest(passing=passing):
                self.api.passing = passing
                output = self.assert_base(self.failed)
                self.assertIn("::warning title=push base::", output)
                self.assertIn("earlier failures may be skipped", output)
                self.assertIn("`fetch-depth: 0`", output)

    def test_a_token_that_cannot_read_runs_keeps_the_replaced_commit_and_warns(self):
        for status in (403, 404):
            self.api.status = status
            output = self.assert_base(self.failed)
            self.assertIn("::warning title=push base::", output)
            self.assertIn("`actions: read`", output)

    def test_a_404_keeps_the_replaced_commit_even_with_no_requests_remaining(self):
        self.api.status, self.api.error_headers = 404, {"x-ratelimit-remaining": "0"}
        self.assertIn("::warning title=push base::", self.assert_base(self.failed))

    def test_an_api_failure_fails_the_step(self):
        self.api.status = 500
        result = self.run_step("file-size", self.failed)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("HTTP Error 500", result.stdout)

    def test_a_rate_limited_403_fails_the_step(self):
        self.api.status = 403
        for headers, message in (
            ({"x-ratelimit-remaining": "0"}, "Forbidden"),
            ({"retry-after": "60"}, "Forbidden"),
            ({}, "You have exceeded a secondary rate limit."),
        ):
            with self.subTest(headers=headers, message=message):
                self.api.error_headers, self.api.error_message = headers, message
                result = self.run_step("file-size", self.failed)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("HTTP Error 403", result.stdout)

    def test_a_pull_request_is_compared_with_the_commit_it_was_merged_onto(self):
        self.git("checkout", "-q", self.failed)
        self.merge(self.commit("change"), main=self.head)
        self.assert_base(self.head, base=self.failed, GITHUB_EVENT_NAME="pull_request")
        self.assertEqual(self.api.requests, [])

    def test_a_file_that_grew_on_the_base_branch_does_not_fail_a_pull_request(self):
        grown = self.commit("grew-on-main", OVERSIZED)
        self.git("checkout", "-q", self.head)
        self.merge(self.commit("change"), main=grown)
        result = self.run_step("file-size", self.head, GITHUB_EVENT_NAME="pull_request")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_pull_request_cannot_grow_a_file_back_to_its_size_before_the_base_branch_shrank_it(self):
        old = self.commit("big", OVERSIZED * 2)
        shrunk = self.commit("big", OVERSIZED)
        self.merge(self.commit("big", OVERSIZED * 2), main=shrunk)
        result = self.run_step("file-size", old, GITHUB_EVENT_NAME="pull_request")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("big.txt: 40,004 bytes, was 20,002", result.stdout)

    def test_a_checkout_of_a_pull_requests_own_merge_commit_keeps_its_base(self):
        self.git("checkout", "-q", self.failed)
        self.merge(self.head, main=self.commit("change"))
        self.assert_base(self.failed, GITHUB_EVENT_NAME="pull_request", GITHUB_SHA="d" * 40)

    def test_a_pull_request_without_the_runs_commit_keeps_its_base(self):
        env = {name: value for name, value in os.environ.items() if name != "GITHUB_SHA"}
        result = subprocess.run(
            [sys.executable, str(ACTIONS / "checks" / "push_base.py")],
            cwd=self.repo,
            env={**env, "GITHUB_EVENT_NAME": "pull_request", "BASE": self.failed},
            capture_output=True,
            text=True,
        )
        self.assertEqual((result.returncode, result.stdout), (0, f"{self.failed}\n"), result.stderr)

    def test_other_events_keep_their_base_and_ask_nothing(self):
        self.assert_base(self.failed, GITHUB_EVENT_NAME="pull_request")
        self.assert_base(self.failed, GITHUB_EVENT_NAME="merge_group")
        self.assert_base(self.failed, GITHUB_REF_TYPE="tag")
        self.assert_base("", base="", GITHUB_EVENT_NAME="workflow_dispatch")
        self.assert_base("0" * 40, base="0" * 40)
        self.assertEqual(self.api.requests, [])


if __name__ == "__main__":
    unittest.main()
