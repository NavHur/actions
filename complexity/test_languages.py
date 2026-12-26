"""Every language the measurer scores: its file names, its repository limits, and its analyzer's failures.

Downloads the pinned releases, so it needs network and GH_TOKEN.
run.sh uses a scratch HOME, so a signed-in gh alone is not enough: GH_TOKEN="$(gh auth token)".
Run from the repository root: python3 -m unittest discover -s complexity -p "test_languages.py"
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from js_skill import SCRIPTS
from scratch_repo import AT_THE_LIMIT, JS_OVER_THE_LIMIT, OVER_THE_LIMIT, ScratchRepo

PHP_OVER_THE_LIMIT = """\
<?php
function nested($a) {
    if ($a) { if ($a) { if ($a) { if ($a) { return 1; } } } }
    return 0;
}
"""  # cognitive 10: 1 + 2 + 3 + 4, as in the Rust and GDScript functions below
RUST_OVER_THE_LIMIT = """\
fn nested(a: bool) -> i32 {
    if a { if a { if a { if a { return 1; } } } }
    0
}
"""
GDSCRIPT_AT_THE_LIMIT = """\
func nested(a):
\tif a:
\t\tif a:
\t\t\tif a:
\t\t\t\treturn 1
\treturn 0
"""
GDSCRIPT_OVER_THE_LIMIT = GDSCRIPT_AT_THE_LIMIT.replace("\t\t\t\treturn 1", "\t\t\t\tif a:\n\t\t\t\t\treturn 1")
SCRIPT_TAG = f"<script>\n{JS_OVER_THE_LIMIT}</script>\n"
OVER_THE_LIMIT_BY_SUFFIX = {
    **dict.fromkeys((".js", ".jsx", ".ts", ".tsx", ".mjs", ".mts", ".cts"), JS_OVER_THE_LIMIT),
    ".cjs": JS_OVER_THE_LIMIT.removeprefix("export "),  # not a module
    ".svelte": SCRIPT_TAG,
    ".vue": SCRIPT_TAG,
    ".astro": f"---\n{JS_OVER_THE_LIMIT}---\n",
    ".py": OVER_THE_LIMIT,
    ".pyw": OVER_THE_LIMIT,
    ".php": PHP_OVER_THE_LIMIT,
    ".rs": RUST_OVER_THE_LIMIT,
    ".gd": GDSCRIPT_OVER_THE_LIMIT,
}


class Languages(ScratchRepo):
    def commit_all(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def assert_over(self, paths: list[str]) -> None:
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        summary = result.stdout.split("Result:", 1)[1]
        over = {line.split(":", 1)[0].strip() for line in summary.splitlines() if " nested: cognitive " in line}
        self.assertEqual(over, set(paths), result.stdout)

    def test_an_over_limit_function_fails_in_every_file_type(self):
        files = {f"over{suffix}": text for suffix, text in OVER_THE_LIMIT_BY_SUFFIX.items()}
        self.commit_all(files)
        self.assert_over(list(files))

    def test_a_script_without_a_suffix_is_python_when_its_shebang_says_so(self):
        python = {
            "env": "#!/usr/bin/env python3\n",
            "direct": "#!/usr/bin/python3.12 -I\n",
            "uv": "#!/usr/bin/env -S uv run --script\n",
        }
        other = {"shell": "#!/bin/sh\n# python3\n", "plain": "", "late": "\n#!/usr/bin/env python3\n"}
        self.commit_all({name: shebang + OVER_THE_LIMIT for name, shebang in (python | other).items()})
        (self.repo / "env").write_text("the measured commit's shebang counts, not this one's\n")
        self.assert_over(list(python))

    def test_an_uncommitted_script_without_a_suffix_is_measured(self):
        (self.repo / "tool").write_text("#!/usr/bin/env python3\n" + OVER_THE_LIMIT)
        self.assertIn("1 changed source files (1 python)", self.measure_working_tree().stdout)

    def test_a_python_repository_limit_applies(self):
        self.commit_all({"ruff.toml": "[lint.mccabe]\nmax-complexity = 3\n", "at.py": AT_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ruff.toml: repository cyclomatic max 3", result.stdout)
        self.assertIn("nested: cyclomatic 4 > 3", result.stdout)

    def test_a_godot_guard_limit_applies_to_a_file_named_like_an_option(self):
        self.commit_all({".godot-guard.yml": "limits: {cognitive: 5}\n", "--at.gd": GDSCRIPT_AT_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(".godot-guard.yml: repository cognitive max 5", result.stdout)
        self.assertIn("--at.gd:1 nested: cognitive 6 > 5 [lint: error]", result.stdout)

    def test_a_godot_guard_limit_applies_when_its_rule_is_off(self):
        config = "limits: {cognitive: 5}\nrules: {cognitive-complexity: off}\n"
        self.commit_all({".godot-guard.yml": config, "at.gd": GDSCRIPT_AT_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("at.gd:1 nested: cognitive 6 > 5", result.stdout)

    def measure_working_tree(self, **env: str) -> subprocess.CompletedProcess:
        command = [sys.executable, str(SCRIPTS / "measure_complexity.py"), self.base, "--check"]
        env = {**os.environ, "HOST_CHECK_ACTIVE": "1", **env}
        return subprocess.run(command, cwd=self.repo, env=env, capture_output=True, text=True, check=False)

    def test_a_crashing_analyzer_fails_the_check(self):
        crashing = self.scratch / "crashing"
        # The measurer first asks a godot-guard to score /dev/null, to learn whether it can score at all.
        crashing.write_text(
            '#!/bin/sh\ncase "$*" in *" /dev/null") echo "{}"; exit;; esac\necho "boom" >&2\nexit 101\n'
        )
        crashing.chmod(0o755)
        for suffix in (".py", ".php", ".rs", ".gd"):
            with self.subTest(suffix=suffix):
                source = self.repo / f"a{suffix}"
                source.write_text(OVER_THE_LIMIT_BY_SUFFIX[suffix])
                result = self.measure_working_tree(PBP_COMPLEXITY=str(crashing), PBP_GODOT_GUARD=str(crashing))
                source.unlink()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("analyzer failed (boom)", result.stdout)
                self.assertIn(f"INCOMPLETE: 1 changed file(s) not measured (a{suffix})", result.stdout)


if __name__ == "__main__":
    unittest.main()
