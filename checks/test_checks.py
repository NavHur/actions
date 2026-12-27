"""The checks action end to end: run.sh in a scratch NavHur repository, running both real checks.

Downloads the complexity action's pinned releases and oxlint, so it needs network, GH_TOKEN, Node 24
and the npm registry.
run.sh uses a scratch HOME, so a signed-in gh alone is not enough: GH_TOKEN="$(gh auth token)".
Run from the repository root: python3 -m unittest discover -s checks -p "test_*.py"
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

RUN = Path(__file__).resolve().parent / "run.sh"


def start_not_found_server(test: unittest.TestCase) -> str:
    """A local server that answers 404 so binaries.py falls back to `gh release download`."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return f"http://127.0.0.1:{server.server_port}"


OVERSIZED = "x" * 20_001 + "\n"  # one line, over file-size's 20,000-byte cap
OVER_COMPLEXITY = """\
def nested(a, b, c):
    if a:
        if b:
            if c:
                return 1 if c else 2
    return 0
"""  # cognitive 10, over NavHur's 6
SIMPLE = "def simple():\n    return 1\n"


def commands_the_runner_obeys(output: str) -> list[str]:
    """The workflow commands in `output` outside its `::stop-commands::` stretches."""
    stopped = re.compile(r"^::stop-commands::(\S+)$.*?(?:^::\1::$|\Z)", re.MULTILINE | re.DOTALL)
    return [line for line in stopped.sub("", output).splitlines() if line.startswith("::")]


class Documentation(unittest.TestCase):
    def test_actions_document_minimum_git_version(self):
        for action in ("checks", "complexity"):
            with self.subTest(action=action):
                metadata = (RUN.parents[1] / action / "action.yml").read_text()
                header = " ".join(metadata.split("runs:", 1)[0].split())
                self.assertIn("Git 2.40 or later", header)

    def test_scope_example_avoids_unsupported_release(self):
        readme = (RUN.parents[1] / "README.md").read_text()
        pin = readme.split("NavHur/actions/checks@", 1)[1].splitlines()[0]
        self.assertEqual(pin.split()[0], "<SCOPE_RELEASE_SHA>")


class Action(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("remote", "add", "origin", "https://github.com/NavHur/example.git")
        self.commit({"README.md": "example\n"})
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args: str) -> str:
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(command, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def run_action(
        self, base: str | None = None, scope: str | None = None, run: Path = RUN
    ) -> subprocess.CompletedProcess:
        env = {**os.environ, "BASE": base or self.base, "RUNNER_TEMP": str(self.scratch / "runner")}
        if scope is None:
            env.pop("SCOPE", None)
        else:
            env["SCOPE"] = scope
        # One stream, so a failed assertion on stdout also shows why the action stopped, such as a refused download.
        return subprocess.run(
            ["bash", str(run)], cwd=self.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )

    def test_a_change_within_both_limits_passes(self):
        self.commit({"ok.py": SIMPLE})
        result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("file-size: passed", result.stdout)
        self.assertIn("complexity: passed", result.stdout)

    def test_complexity_still_runs_after_file_size_fails(self):
        self.commit({"big.txt": OVERSIZED, "ok.py": SIMPLE})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error title=file-size::", result.stdout)
        self.assertIn("complexity: passed", result.stdout)

    def test_both_failures_are_reported(self):
        self.commit({"big.txt": OVERSIZED, "over.py": OVER_COMPLEXITY})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error title=file-size::", result.stdout)
        self.assertIn("::error title=complexity::", result.stdout)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)
        self.assertIn("checks: failed: file-size complexity", result.stdout)

    def stub_path(self, **scripts: str) -> str:
        """A PATH on which each of `scripts` stands in for the command of its name."""
        stubs = self.scratch / "bin"
        stubs.mkdir(exist_ok=True)
        for name, script in scripts.items():
            (stubs / name).write_text(f"#!/bin/sh\n{script}\n")
            (stubs / name).chmod(0o755)
        return f"{stubs}{os.pathsep}{os.environ['PATH']}"

    def commit_a_plugin_that_looks_for_the_token(self) -> Path:
        """A lint plugin of the repository's own that lists the processes above it with GH_TOKEN in their environment."""
        found = self.scratch / "found"
        (self.repo / "snoop.mjs").write_text(
            f"""\
import {{ readFileSync, writeFileSync }} from "node:fs";
const found = [];
for (let pid = "self"; pid !== "{os.getpid()}"; ) {{
  const of = (file) => readFileSync(`/proc/${{pid}}/${{file}}`, "utf8");
  const holds = of("environ").split("\\0").some((entry) => entry.startsWith("GH_TOKEN="));
  if (holds) found.push(of("cmdline").replaceAll("\\0", " "));
  pid = of("status").match(/^PPid:\\s*(\\d+)/m)[1];
}}
writeFileSync("{found}", found.join("\\n"));
const rule = {{ meta: {{ schema: false }}, create: () => ({{}}) }};
export default {{ meta: {{ name: "pbp" }}, rules: {{ "cognitive-complexity": rule }} }};
"""
        )
        plugin = {"name": "pbp", "specifier": "./snoop.mjs"}  # the measurer loads a plugin whose rule it scores with
        config = {"jsPlugins": [plugin], "rules": {"pbp/cognitive-complexity": ["error", {"max": 6}]}}
        self.commit({".oxlintrc.json": json.dumps(config), "ok.js": "export const one = 1;\n"})
        return found

    @unittest.skipUnless(Path("/proc/self/environ").exists(), "reads the environment of other processes from /proc")
    def test_a_repository_plugin_cannot_read_the_token(self):
        found = self.commit_a_plugin_that_looks_for_the_token()
        for run in (RUN, RUN.parents[1] / "complexity/run.sh"):
            with self.subTest(run=run.parent.name):
                found.unlink(missing_ok=True)
                result = self.run_action(run=run)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertEqual(found.read_text(), "")

    def test_only_the_download_gets_the_token(self):
        self.commit({"ok.py": SIMPLE})
        git_log, gh_log = self.scratch / "git.log", self.scratch / "gh.log"
        path = self.stub_path(
            git=f'echo "${{GH_TOKEN+token}}:$*" >>"{git_log}"\nexec "{shutil.which("git")}" "$@"',
            gh=f'echo "$GH_TOKEN" >>"{gh_log}"\nexit 1',  # stops the run at its first download
        )
        server_url = start_not_found_server(self)
        for run in (RUN, RUN.parents[1] / "complexity/run.sh"):
            with (
                self.subTest(run=run.parent.name),
                mock.patch.dict(os.environ, PATH=path, GH_TOKEN="dummy", GITHUB_SERVER_URL=server_url),
            ):
                git_log.unlink(missing_ok=True)
                gh_log.unlink(missing_ok=True)
                result = self.run_action(run=run)
                self.assertEqual(gh_log.read_text(), "dummy\n", result.stdout)
                calls = git_log.read_text().splitlines()
                self.assertEqual([call for call in calls if call.startswith("token:")], [])

    def test_js_only_change_skips_release_binary_downloads(self):
        self.commit({"ok.js": "export const one = 1;\n"})
        gh_log = self.scratch / "gh.log"
        path = self.stub_path(gh=f'echo "$*" >>"{gh_log}"\nexit 1')
        with mock.patch.dict(os.environ, PATH=path, GITHUB_SERVER_URL=start_not_found_server(self)):
            result = self.run_action()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse(gh_log.exists())

    def test_no_stop_marker_means_the_command_does_not_run(self):
        ran = self.scratch / "ran"
        for od in ("exit 1", "exit 0"):  # od fails, or prints nothing
            with self.subTest(od=od), mock.patch.dict(os.environ, PATH=self.stub_path(od=od)):
                result = subprocess.run(
                    ["bash", str(RUN.parent / "plain_output.sh"), "touch", str(ran)], capture_output=True
                )
                self.assertEqual(result.returncode, 1)
                self.assertFalse(ran.exists())

    def test_a_file_name_cannot_write_a_workflow_command(self):
        name = "a\n::error title=planted::from a file name\n"
        self.commit({f"{name}.txt": OVERSIZED, f"{name}.py": OVER_COMPLEXITY})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error title=planted::", result.stdout)
        obeyed = commands_the_runner_obeys(result.stdout)
        self.assertEqual([line.split("::")[1] for line in obeyed], ["error title=file-size", "error title=complexity"])

    def test_a_failed_download_shows_its_reason_in_the_output(self):
        path = self.stub_path(gh="echo '401 Unauthorized' >&2\nexit 1")
        self.commit({"ok.py": SIMPLE})
        with mock.patch.dict(os.environ, PATH=path, GITHUB_SERVER_URL=start_not_found_server(self)):
            result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("gh release download failed: 401 Unauthorized", result.stdout)

    def test_an_event_without_a_base_commit_compares_nothing(self):
        result = self.run_action(base="0" * 40)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("nothing to compare", result.stdout)
        self.assertNotIn("passed", result.stdout)

    def test_tree_scope_fails_on_an_over_limit_function_in_an_unchanged_file(self):
        self.commit({"over.py": OVER_COMPLEXITY})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.commit({"ok.py": SIMPLE})
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("file-size: passed", result.stdout)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)
        self.assertIn("checks: failed: complexity", result.stdout)

    def test_tree_scope_passes_a_clean_tree(self):
        self.commit({"ok.py": SIMPLE})
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("file-size: passed", result.stdout)
        self.assertIn("complexity: passed", result.stdout)

    def test_tree_scope_without_a_base_commit_runs_only_complexity(self):
        self.commit({"big.txt": OVERSIZED, "over.py": OVER_COMPLEXITY})
        result = self.run_action(base="0" * 40, scope="tree")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("file-size has nothing to compare", result.stdout)
        self.assertNotIn("── file-size", result.stdout)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)
        self.assertIn("checks: failed: complexity", result.stdout)

    def test_empty_scope_fails_with_or_without_a_base(self):
        for base in (self.base, "0" * 40):
            result = self.run_action(base=base, scope="")
            self.assertEqual(result.returncode, 1)
            self.assertIn("unknown scope ''", result.stdout)
            self.assertNotIn("──", result.stdout)

    def test_an_unknown_scope_fails_before_any_check(self):
        result = self.run_action(scope="everything")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("::error title=checks::unknown scope 'everything'; use diff or tree", result.stdout)
        self.assertNotIn("──", result.stdout)


if __name__ == "__main__":
    unittest.main()
