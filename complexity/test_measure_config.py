"""Characterize config selection, comment parsing, and diagnostic aggregation.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_measure_config.py"
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from js_skill import SCRIPTS, installed_skill

sys.path.insert(0, str(SCRIPTS))

import js_diagnostics
import measure_js
from js_plugin_paths import link_node_modules


class MeasureConfig(unittest.TestCase):
    def test_the_nearest_config_owns_only_its_directory(self):
        configs = [".oxlintrc.json", "app/.oxlintrc.json", "app/deep/.oxlintrc.json"]
        self.assertEqual(measure_js.owning_config("app/deep/a.ts", configs), configs[2])
        self.assertEqual(measure_js.owning_config("apple/a.ts", configs), configs[0])
        self.assertIsNone(measure_js.owning_config("other/a.ts", configs[1:]))

    def test_comments_and_commas_preserve_escaped_strings(self):
        source = r"""{/* block */ "url": "https://x/\"//", // comment
                     "values": [1, 2,],} // end"""
        self.assertEqual(json.loads(measure_js.strip_jsonc(source)), {"url": 'https://x/"//', "values": [1, 2]})

    def test_loose_rules_report_each_reason(self):
        limits = {"cognitive": 6, "cyclomatic": 18}
        self.assertEqual(measure_js.looser_than_limits("complexity", "off", limits), "turns it off")
        self.assertEqual(
            measure_js.looser_than_limits("complexity", "warn", limits), "level 'warn', no explicit max (rule default)"
        )
        self.assertEqual(measure_js.looser_than_limits("complexity", ["error", {"max": 19}], limits), "max 19 > 18")
        self.assertIsNone(measure_js.looser_than_limits("complexity", ["error", {"max": 18}], limits))

    def test_a_positional_sonarjs_threshold_stays_positional(self):
        config = {
            "overrides": [{"files": ["src/**"], "rules": {"sonarjs/cognitive-complexity": ["error", 15]}}],
            "jsPlugins": ["eslint-plugin-sonarjs"],
        }
        measured, enforced, _, notes = measure_js.measure_config(config, {"cognitive": 6, "cyclomatic": 18})
        assert enforced is not None
        self.assertEqual(
            measured["overrides"][0]["rules"],
            {"sonarjs/cognitive-complexity": ["warn", 0]},
        )
        self.assertEqual(measured["rules"]["sonarjs/cognitive-complexity"], ["warn", 0])
        self.assertEqual(measured["jsPlugins"], ["eslint-plugin-sonarjs"])
        self.assertEqual(enforced["overrides"][0]["rules"], {"sonarjs/cognitive-complexity": ["error", 15]})
        self.assertIn(
            "override ['src/**'] `sonarjs/cognitive-complexity` max 15 > 6; "
            "lint does not enforce Pedro's limit for those files",
            notes,
        )

    def test_overrides_and_repo_plugins_survive_the_measuring_pass(self):
        config = {
            "extends": ["./base.json"],
            "ignorePatterns": ["ignored/**"],
            "rules": {"local/cognitive-complexity": ["error", {"max": 6}]},
            "overrides": [{"files": ["*.js"], "rules": {"complexity": ["warn", {"max": 20}]}}],
            "jsPlugins": [
                {"name": "unrelated", "specifier": "./unused.mjs"},
                {"name": "local", "specifier": "./plugin/index.mjs"},
                "installed-plugin",
            ],
        }
        measured, enforced, paths, notes = measure_js.measure_config(config, {"cognitive": 6, "cyclomatic": 18})
        assert enforced is not None
        self.assertEqual(
            measured["rules"],
            {
                "local/cognitive-complexity": ["warn", {"max": 0}],
                "complexity": ["warn", {"max": 0, "variant": "classic"}],
            },
        )
        self.assertEqual(measured["overrides"][0]["rules"], {"complexity": ["warn", {"max": 0}]})
        self.assertEqual(enforced["rules"], config["rules"])
        self.assertEqual(enforced["jsPlugins"], config["jsPlugins"][1:])
        self.assertEqual(paths, ["./plugin/index.mjs", "installed-plugin"])
        self.assertEqual(
            notes,
            [
                "override ['*.js'] `complexity` level 'warn', max 20 > 18; "
                "lint does not enforce Pedro's limit for those files",
                "config has no top-level cyclomatic `complexity` rule; measured with oxlint classic `complexity`",
                "config uses `extends`; complexity rules defined in extended files were not copied",
            ],
        )

    def test_a_crash_is_not_listed_twice_when_the_group_gives_up(self):
        crash = {"severity": "error", "filename": "a.js", "message": "Error running JS plugin: boom"}
        into = measure_js.Measurement({})
        with self.assertRaises(measure_js.GroupUnmeasurable):
            js_diagnostics.note_parse_failures(
                [crash, {"severity": "error", "message": "mystery"}], Path("."), "c", into
            )
        self.assertEqual((into.unmeasured, into.notes), ([], []))

    def test_every_crash_on_a_file_is_noted_once(self):
        first, second = (
            {"severity": "error", "filename": "a.js", "message": f"Error running JS plugin: {name}"}
            for name in ("one", "two")
        )
        into = measure_js.Measurement({})
        js_diagnostics.note_parse_failures([first, second, first], Path("."), "c", into)
        self.assertEqual(into.unmeasured, ["a.js"])
        self.assertEqual(len(into.notes), 2)

    def test_collect_merges_metrics_at_the_same_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            (tree / "a.js").write_text("function f() {\nreturn 0;\n}")
            span = {"offset": 0, "length": 25, "line": 1}
            common = {"filename": str(tree / "a.js"), "labels": [{"span": span}], "severity": "warning"}
            diagnostics = [
                {
                    **common,
                    "code": "pbp(cognitive-complexity)",
                    "message": "Function `f` has cognitive complexity 3, above the limit of 0.",
                },
                {
                    **common,
                    "code": "eslint(complexity)",
                    "message": "Function `f` has complexity 4. Maximum allowed is 2.",
                },
                {**common, "code": "other", "message": "unrelated"},
            ]
            [function] = js_diagnostics.collect(diagnostics, tree).values()
            self.assertEqual((function.path, function.name, function.line, function.end_line), ("a.js", "f", 1, 3))
            self.assertEqual((function.cognitive, function.cyclomatic), (3, 4))
            self.assertEqual(function.lint, {"cognitive": ("warning", 0), "cyclomatic": ("warning", 2)})


class MissingOxlint(unittest.TestCase):
    """Without any oxlint, a changed JS file is reported as not measured, and --check fails on it."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        base = Path(
            scratch.name
        ).resolve()  # the script prints resolved paths; macOS temp dirs sit behind the /var symlink
        # A copy of the scripts beside no node_modules: this skill has no oxlint of its own.
        self.skill = base / "skill"
        shutil.copytree(SCRIPTS, self.skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        self.repo = base / "repo"
        self.repo.mkdir()
        for args in (
            ["init", "-q"],
            ["-c", "user.email=a@b", "-c", "user.name=n", "commit", "-q", "--allow-empty", "-m", "base"],
        ):
            subprocess.run(["git", *args], cwd=self.repo, check=True)
        (self.repo / "a.js").write_text("function f(a) {\n  return a;\n}\n")

    def measure(self, *flags: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                str(self.skill / "scripts/measure_complexity.py"),
                "HEAD",
                "--repo",
                str(self.repo),
                *flags,
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "HOST_CHECK_ACTIVE": "1"},
        )

    def test_the_file_is_noted_as_not_measured(self):
        result = self.measure()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            f"  (no .oxlintrc.json): no oxlint in the repository or in this skill (run `pnpm install` in "
            f"{self.skill}); 1 JS/TS file(s) not measured\n",
            result.stdout,
        )
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js); see the coverage notes.\n", result.stdout)

    def test_check_fails_on_the_unmeasured_file(self):
        result = self.measure("--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)


class FindOxlint(unittest.TestCase):
    """The repository's own oxlint wins, searched from the config's directory up to the repository root."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outside = Path(scratch.name)
        self.root = self.outside / "repo"
        self.config_dir = self.root / "packages" / "app"
        self.config_dir.mkdir(parents=True)
        self.skill = self.outside / "skill"
        patcher = mock.patch.object(measure_js, "SKILL_DIR", self.skill)
        patcher.start()
        self.addCleanup(patcher.stop)

    def install(self, directory: Path) -> Path:
        binary = directory / "node_modules/.bin/oxlint"
        binary.parent.mkdir(parents=True)
        binary.touch()
        return binary

    def test_the_config_directory_wins_over_everything_above_it(self):
        self.install(self.root)
        self.install(self.skill)
        nearest = self.install(self.config_dir)
        self.assertEqual(measure_js.find_oxlint(self.root, self.config_dir), nearest)

    def test_an_ancestor_serves_a_config_directory_without_one(self):
        self.install(self.skill)
        self.install(self.root)
        middle = self.install(self.config_dir.parent)
        self.assertEqual(measure_js.find_oxlint(self.root, self.config_dir), middle)

    def test_the_repository_root_is_searched(self):
        self.install(self.skill)
        at_root = self.install(self.root)
        self.assertEqual(measure_js.find_oxlint(self.root, self.config_dir), at_root)

    def test_the_search_stops_at_the_repository_root(self):
        self.install(self.outside)
        self.assertIsNone(measure_js.find_oxlint(self.root, self.config_dir))
        own = self.install(self.skill)
        self.assertEqual(measure_js.find_oxlint(self.root, self.config_dir), own)

    def test_the_skills_own_oxlint_serves_a_repository_without_one(self):
        self.assertIsNone(measure_js.find_oxlint(self.root, self.config_dir))
        own = self.install(self.skill)
        self.assertEqual(measure_js.find_oxlint(self.root, self.config_dir), own)

    def test_a_config_at_the_root_searches_the_root_only(self):
        self.install(self.outside)
        self.assertIsNone(measure_js.find_oxlint(self.root, self.root))


class LinkNodeModules(unittest.TestCase):
    """The measurement tree sees the repository's installed packages through symlinks."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root, self.tree = Path(scratch.name, "repo"), Path(scratch.name, "tree")
        (self.root / "app").mkdir(parents=True)
        self.tree.mkdir()

    def test_root_and_config_directory_packages_are_linked(self):
        (self.root / "node_modules").mkdir()
        (self.root / "app/node_modules").mkdir()
        link_node_modules(self.root, self.tree, "app")
        self.assertEqual((self.tree / "node_modules").readlink(), self.root / "node_modules")
        self.assertEqual((self.tree / "app/node_modules").readlink(), self.root / "app/node_modules")

    def test_a_repository_without_packages_links_nothing(self):
        link_node_modules(self.root, self.tree, "app")
        self.assertEqual(list(self.tree.iterdir()), [])

    def test_a_node_modules_already_in_the_tree_is_kept(self):
        (self.root / "node_modules").mkdir()
        (self.tree / "node_modules").mkdir()
        link_node_modules(self.root, self.tree, ".")
        self.assertFalse((self.tree / "node_modules").is_symlink())

    def test_a_live_node_modules_that_is_a_file_links_nothing(self):
        (self.root / "node_modules").touch()
        (self.tree / "node_modules").mkdir()
        link_node_modules(self.root, self.tree, ".")
        self.assertEqual(list((self.tree / "node_modules").iterdir()), [])


class SubdirectoryOxlintConfig(unittest.TestCase):
    """oxlint runs from the config's directory, so subdirectory configs emit cwd-relative filenames."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        # Resolved so macOS's /var -> /private/var symlink does not hide oxlint's cwd-relative filenames.
        self.scratch = Path(scratch.name).resolve()
        self.repo = self.scratch / "repo"
        self.repo.mkdir()
        for args in (
            ["init", "-q"],
            ["-c", "user.email=a@b", "-c", "user.name=n", "commit", "-q", "--allow-empty", "-m", "base"],
        ):
            subprocess.run(["git", *args], cwd=self.repo, check=True)

    def write(self, name: str, text: str) -> None:
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(textwrap.dedent(text))

    def test_a_subdirectory_oxlint_config_resolves_filenames_from_its_directory(self):
        self.write("apps/web/.oxlintrc.json", '{"rules": {"complexity": ["error", {"max": 2}]}}')
        self.write(
            "apps/web/src/pick.ts",
            """\
            export function pick(a: number, b: boolean): number {
              if (a > 1 && b) return 1
              return 0
            }
            """,
        )
        self.write("apps/web/src/bad.js", "export function broken( {\n")
        result = subprocess.run(
            [
                sys.executable,
                str(installed_skill() / "scripts/measure_complexity.py"),
                "HEAD",
                "--repo",
                str(self.repo),
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "HOST_CHECK_ACTIVE": "1", "TMPDIR": str(self.scratch)},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Config: apps/web/.oxlintrc.json -> 2 JS-family file(s)", result.stdout)
        self.assertIn(
            "apps/web/src/pick.ts\n  L1-4 pick: cognitive 2, cyclomatic 3  OVER: cyclomatic 3 > 2 [lint: error]",
            result.stdout,
        )
        self.assertIn(
            "apps/web/.oxlintrc.json: oxlint could not parse apps/web/src/bad.js; not measured", result.stdout
        )


if __name__ == "__main__":
    unittest.main()
