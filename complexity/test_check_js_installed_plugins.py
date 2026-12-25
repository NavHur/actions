"""Plugins loaded from node_modules: package names, links out of the repository and broken installs.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js_installed_plugins.py"
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

import test_check_js
import test_check_js_submodules

sys.path.insert(0, str(Path(__file__).parent / "skill/scripts"))

from js_plugin_paths import PluginPathError, prepare_plugins  # noqa: E402


class CheckJavaScriptInstalledPlugins(test_check_js_submodules.JavaScriptSubmoduleFixture):
    def link_package(self, package: Path, directory: str = "."):
        link = self.repo / directory / "node_modules/@me/plugin"
        link.parent.mkdir(parents=True)
        link.symlink_to(package, target_is_directory=True)
        with (self.repo / ".gitignore").open("a") as ignored:
            ignored.write("node_modules\n")

    def test_package_name_linked_to_the_repository_needs_the_submodules(self):
        package = self.make_workspace_plugin()
        (package / "package.json").write_text('{"name": "@me/plugin", "exports": {"./rules": "./pbp.mjs"}}\n')
        self.link_package(package)
        config = {
            "jsPlugins": [{"name": "pbp", "specifier": "@me/plugin/rules"}],
            "rules": {"pbp/cognitive-complexity": ["error", {"max": 1}]},
        }
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        self.git("add", ".oxlintrc.json", ".gitignore", "packages/plugin")
        self.git("commit", "-qm", "load by package name")
        self.commit_change()
        self.assert_recorded_plugin_rejects_change()
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        for revisions in (("HEAD^", "HEAD"), ("HEAD^",)):
            with self.subTest(revisions=revisions):
                self.assert_submodule_incomplete("submodule packages/rules is not initialized", revisions)

    def test_package_linked_above_the_config_directory_is_checked_and_linked(self):
        self.link_package(self.make_workspace_plugin(), "a")
        tree = Path(tempfile.mkdtemp(prefix="pbp-plugin-tree-"))
        self.addCleanup(shutil.rmtree, tree)
        prepare_plugins(self.repo, None, tree, "a/b/c", ["@me/plugin"], [])
        self.assertTrue((tree / "a/node_modules/@me/plugin/pbp.mjs").is_file())
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        with self.assertRaisesRegex(PluginPathError, "submodule packages/rules is not initialized"):
            prepare_plugins(self.repo, None, tree, "a/b/c", ["@me/plugin"], [])

    def test_plugin_linked_outside_the_repository_does_not_need_the_submodules(self):
        self.add_rules_submodule()
        self.git("commit", "-qm", "add submodule")
        outside = Path(tempfile.mkdtemp(prefix="pbp-plugin-store-"))
        self.addCleanup(shutil.rmtree, outside)
        (outside / "pbp.mjs").write_bytes(test_check_js.standalone_plugin())
        self.plugin.parent.rmdir()
        self.plugin.parent.symlink_to(outside, target_is_directory=True)
        self.commit_change()
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        self.assert_recorded_plugin_rejects_change()

    def test_looped_installed_plugin_is_reported_as_missing(self):
        self.plugin.symlink_to(self.plugin.name)
        self.commit_change()
        for revisions in (("HEAD^", "HEAD"), ("HEAD^",)):
            with self.subTest(revisions=revisions):
                self.assert_submodule_incomplete("missing installed plugin entrypoints", revisions)

    def test_unlistable_superproject_leaves_the_group_unmeasured(self):
        self.link_package(self.make_workspace_plugin())
        with self.assertRaisesRegex(PluginPathError, "could not list submodules"):
            prepare_plugins(self.repo, "0" * 40, self.repo / "unused", ".", ["@me/plugin"], [])
