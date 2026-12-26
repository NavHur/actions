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

    def test_fleets_names_are_importable_from_the_measurer(self):
        self.assertIs(measure_js.SCORE, js_diagnostics.SCORE)

    def test_a_committed_config_that_cannot_be_read_is_unmeasurable(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            with self.assertRaisesRegex(measure_js.GroupUnmeasurable, "could not be read"):
                measure_js.read_config(Path(tmp), "HEAD", ".oxlintrc.json")

    def test_loose_rules_report_each_reason(self):
        limits = {"cognitive": 6, "cyclomatic": 18}
        self.assertEqual(measure_js.looser_than_limits("complexity", "off", limits), "turns it off")
        self.assertEqual(
            measure_js.looser_than_limits("complexity", "warn", limits), "level 'warn', no explicit max (rule default)"
        )
        self.assertEqual(measure_js.looser_than_limits("complexity", ["error", {"max": 19}], limits), "max 19 > 18")
        self.assertIsNone(measure_js.looser_than_limits("complexity", ["error", {"max": 18}], limits))

    def test_a_positional_threshold_above_the_limit_is_noted(self):
        rules = {"sonarjs/cognitive-complexity": ["error", 15]}
        config = {"overrides": [{"files": ["src/**"], "rules": rules}], "jsPlugins": ["eslint-plugin-sonarjs"]}
        own, notes = measure_js.repository_rules(config, {"cognitive": 6, "cyclomatic": 18})
        assert own is not None
        self.assertEqual(own["overrides"], [{"files": ["src/**"], "rules": rules}])
        self.assertEqual(own["jsPlugins"], ["eslint-plugin-sonarjs"])
        self.assertEqual(
            notes,
            [
                "override ['src/**'] `sonarjs/cognitive-complexity` max 15 > 6; "
                "lint does not enforce Pedro's limit for those files"
            ],
        )

    def test_only_complexity_rules_and_their_plugins_are_taken_from_the_config(self):
        config = {
            "extends": ["./base.json"],
            "ignorePatterns": ["ignored/**"],
            "rules": {"local/cognitive-complexity": ["error", {"max": 6}], "no-console": "error"},
            "overrides": [{"files": ["*.js"], "rules": {"complexity": ["warn", {"max": 20}], "eqeqeq": "error"}}],
            "jsPlugins": [
                {"name": "unrelated", "specifier": "./unused.mjs"},
                {"name": "local", "specifier": "./plugin/index.mjs"},
                "installed-plugin",
            ],
        }
        own, notes = measure_js.repository_rules(config, {"cognitive": 6, "cyclomatic": 18})
        assert own is not None
        self.assertEqual(own["rules"], {"local/cognitive-complexity": ["error", {"max": 6}]})
        self.assertEqual(own["overrides"], [{"files": ["*.js"], "rules": {"complexity": ["warn", {"max": 20}]}}])
        self.assertEqual(own["jsPlugins"], config["jsPlugins"][1:])
        self.assertEqual(own["ignorePatterns"], ["ignored/**"])
        self.assertEqual(
            notes,
            [
                "override ['*.js'] `complexity` level 'warn', max 20 > 18; "
                "lint does not enforce Pedro's limit for those files",
                "config uses `extends`; stricter complexity limits in extended files are not applied",
            ],
        )

    def test_a_config_without_complexity_rules_has_nothing_to_check(self):
        config = {"rules": {"eqeqeq": "error"}, "jsPlugins": ["installed-plugin"]}
        self.assertEqual(measure_js.repository_rules(config, {"cognitive": 6, "cyclomatic": 18}), (None, []))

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
            [function] = js_diagnostics.collect(diagnostics, tree, ["a.js"])
            self.assertEqual((function.path, function.name, function.line, function.end_line), ("a.js", "f", 1, 3))
            self.assertEqual((function.cognitive, function.cyclomatic), (3, 4))
            self.assertIsNone(function.lint)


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
            f"{self.skill}); 1 file(s) not measured\n",
            result.stdout,
        )
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js); see the coverage notes.\n", result.stdout)

    def test_check_fails_on_the_unmeasured_file(self):
        result = self.measure("--check")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)


class FindOxlint(unittest.TestCase):
    """The oxlint that runs the repository's own rules, searched from the config's directory up to the repository root."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outside = Path(scratch.name)
        self.root = self.outside / "repo"
        self.config_dir = self.root / "packages" / "app"
        self.config_dir.mkdir(parents=True)

    def install(self, directory: Path) -> Path:
        binary = directory / "node_modules/.bin/oxlint"
        binary.parent.mkdir(parents=True)
        binary.touch()
        return binary

    def test_the_config_directory_wins_over_everything_above_it(self):
        self.install(self.root)
        nearest = self.install(self.config_dir)
        self.assertEqual(measure_js.repository_oxlint(self.root, self.config_dir), nearest)

    def test_an_ancestor_serves_a_config_directory_without_one(self):
        self.install(self.root)
        middle = self.install(self.config_dir.parent)
        self.assertEqual(measure_js.repository_oxlint(self.root, self.config_dir), middle)

    def test_the_repository_root_is_searched(self):
        at_root = self.install(self.root)
        self.assertEqual(measure_js.repository_oxlint(self.root, self.config_dir), at_root)

    def test_the_search_stops_at_the_repository_root(self):
        self.install(self.outside)
        self.assertIsNone(measure_js.repository_oxlint(self.root, self.config_dir))

    def test_a_config_at_the_root_searches_the_root_only(self):
        self.install(self.outside)
        self.assertIsNone(measure_js.repository_oxlint(self.root, self.root))

    def test_the_skills_own_oxlint_scores_before_the_repositorys(self):
        skill = self.outside / "skill"
        plugin = self.outside / "pbp.mjs"
        plugin.touch()
        in_repository = self.install(self.root)
        with mock.patch.multiple(measure_js, SKILL_DIR=skill, PLUGIN=plugin):
            self.assertEqual(measure_js.scoring_oxlint(self.root, "packages/app"), in_repository)
            own = self.install(skill)
            self.assertEqual(measure_js.scoring_oxlint(self.root, "packages/app"), own)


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
