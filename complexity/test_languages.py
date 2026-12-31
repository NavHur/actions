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
from codecs import BOM_UTF8
from unittest import mock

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

    def test_a_file_in_an_encoding_its_language_reads_is_measured(self):
        latin1 = b"caf\xe9\n"
        files = {
            "mark.py": BOM_UTF8 + OVER_THE_LIMIT.encode(),
            "mark.rs": BOM_UTF8 + RUST_OVER_THE_LIMIT.encode(),
            "mark.gd": BOM_UTF8 + GDSCRIPT_OVER_THE_LIMIT.encode(),
            "latin1.py": b"# coding: latin-1\n# " + latin1 + OVER_THE_LIMIT.encode(),
            "latin1.php": PHP_OVER_THE_LIMIT.encode() + b"// " + latin1,
        }
        for path, content in files.items():
            (self.repo / path).write_bytes(content)
        self.commit_all({})
        self.assert_over(list(files))

    def commit_latin1_names(self, files: dict[str, str]) -> None:
        """Commit files under names ending in a Latin-1 byte, through the index, beside whatever is staged."""
        for suffix, text in files.items():
            (self.repo / "source").write_text(text)
            blob = self.git("hash-object", "-w", "source").strip()
            name = os.fsdecode(b"caf\xe9" + suffix.encode())
            self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
        (self.repo / "source").unlink()
        self.git("commit", "-qm", "latin-1 names")

    @unittest.skipIf(sys.platform == "darwin", "macOS refuses to create a file whose name is not UTF-8")
    def test_a_file_whose_name_is_not_utf8_is_measured_and_printed(self):
        suffixes = (".py", ".php", ".rs", ".gd", ".js")
        (self.repo / ".gitattributes").write_text("*.pyw complexity-exempt\n")
        (self.repo / "plain.py").write_text(OVER_THE_LIMIT)
        self.git("add", "-A")
        self.commit_latin1_names({s: OVER_THE_LIMIT_BY_SUFFIX[s] for s in (*suffixes, ".pyw")})
        # A strict stdout, as under en_US.UTF-8.
        with mock.patch.dict(os.environ, {"PYTHONIOENCODING": "utf-8:strict"}):
            self.assert_over(["plain.py", *(f"caf\\udce9{s}" for s in suffixes)])

    @unittest.skipIf(sys.platform == "darwin", "macOS refuses to create a file whose name is not UTF-8")
    def test_godot_guard_reads_a_file_whose_name_is_not_utf8(self):
        (self.repo / ".godot-guard.yml").write_text("limits: {cognitive: 5}\n")
        self.git("add", "-A")
        self.commit_latin1_names({".gd": GDSCRIPT_AT_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("caf\\udce9.gd:1 nested: cognitive 6 > 5 [lint: error]", result.stdout)

    @unittest.skipIf(sys.platform == "darwin", "macOS refuses to create a file whose name is not UTF-8")
    def test_the_repositorys_oxlint_config_judges_a_file_whose_name_is_not_utf8(self):
        (self.repo / ".oxlintrc.json").write_text('{"rules": {"complexity": ["error", {"max": 2}]}}')
        self.git("add", "-A")
        self.commit_latin1_names({".js": JS_OVER_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("caf\\udce9.js:1 nested: cognitive 11 > 6", result.stdout)
        self.assertIn("[lint: error]", result.stdout)

    def test_a_file_godot_guard_cannot_parse_is_not_said_to_pass_its_lint(self):
        (self.repo / "mark.gd").write_bytes(BOM_UTF8 + GDSCRIPT_OVER_THE_LIMIT.encode())
        self.commit_all({".godot-guard.yml": "limits: {cognitive: 5}\n"})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("mark.gd:1 nested: cognitive 10 > 5 [not lint-checked]", result.stdout)

    def test_a_script_without_a_suffix_is_python_when_its_shebang_says_so(self):
        python = {
            "env": "#!/usr/bin/env python3\n",
            "direct": "#!/usr/bin/python3.12 -I\n",
            "uv": "#!/usr/bin/env -S uv run --script\n",
            "spaced": "#! /usr/bin/env -S uv  run --script\n",
            "quiet": "#!/usr/bin/env -S uv --quiet run --script\n",
            "threaded": "#!/usr/bin/python3.13t\n",
            "pypy": "#!/usr/bin/env pypy3\n",
            "assigned": "#!/usr/bin/env -S PYTHONUTF8=1 python3\n",
            "quoted": '#!/usr/bin/env -S "python3"\n',
            "argv0": "#!/usr/bin/env -S --argv0 py python3\n",
            "comment": "#!/usr/bin/env -S python3 -I # don't import local modules\n",
            "separator": "#!/usr/bin/env -S python3\\_-I\n",
            "separated-comment": "#!/usr/bin/env -S python3\\_# don't\n",
            "stop": "#!/usr/bin/env -S python3\\c\n",
            "stopped-quote": "#!/usr/bin/env -S python3 -I \\c don't\n",
        }
        other = {
            "shell": "#!/bin/sh\n# python3\n",
            "plain": "",
            "late": "\n#!/usr/bin/env python3\n",
            "node": "#!/usr/bin/env -S node --title=python\n",
            "bash": "#!/usr/bin/env -S bash -e # python3\n",
            "argument": "#!/bin/sh /usr/bin/python3\n",
            "unset": "#!/usr/bin/env -S -u python3 sh\n",
        }
        self.commit_all({name: shebang + OVER_THE_LIMIT for name, shebang in (python | other).items()})
        (self.repo / "env").write_text("the measured commit's shebang counts, not this one's\n")
        self.assert_over(list(python))

    def test_an_uncommitted_script_without_a_suffix_is_measured(self):
        (self.repo / "tool").write_text("#!/usr/bin/env python3\n" + OVER_THE_LIMIT)
        result = self.measure_working_tree()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tool:2 nested: cognitive 10", result.stdout)

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_an_unreadable_script_without_a_suffix_fails_the_check(self):
        script = self.repo / "tool"
        script.write_text("#!/usr/bin/env python3\n" + OVER_THE_LIMIT)
        script.chmod(0)
        result = self.measure_working_tree()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertRegex(result.stderr, "PermissionError: .*tool")

    def test_a_python_repository_limit_applies(self):
        self.commit_all({"ruff.toml": "[lint.mccabe]\nmax-complexity = 3\n", "at.py": AT_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ruff.toml: repository cyclomatic max 3", result.stdout)
        self.assertIn("nested: cyclomatic 4 > 3", result.stdout)

    def test_a_complexipy_repository_limit_applies(self):
        config = "[tool.complexipy]\nmax-complexity-allowed = 5\n"
        self.commit_all({"pyproject.toml": config, "at.py": AT_THE_LIMIT})
        result = self.run_action()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("pyproject.toml: repository cognitive max 5", result.stdout)
        self.assertIn("nested: cognitive 6 > 5", result.stdout)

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
