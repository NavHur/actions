"""Configured plugins need every submodule, wherever they load from; broken installs leave a config unmeasured.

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


MANIFEST = '{"name": "@me/plugin", "exports": {"./rules": "./pbp.mjs"}}\n'


class CheckJavaScriptInstalledPlugins(test_check_js_submodules.JavaScriptSubmoduleFixture):
    def link_package(self, package: Path, directory: str = "."):
        link = self.repo / directory / "node_modules/@me/plugin"
        link.parent.mkdir(parents=True)
        link.symlink_to(package, target_is_directory=True)
        with (self.repo / ".gitignore").open("a") as ignored:
            ignored.write("node_modules\n")

    def install_package(self) -> Path:
        package = self.repo / "node_modules/@me/plugin"
        package.mkdir(parents=True)
        (package / "package.json").write_text(MANIFEST)
        return package

    def configure_plugin(self, specifier: str):
        """Commit a config that loads `specifier`, then a change it rejects."""
        config = {
            "jsPlugins": [{"name": "pbp", "specifier": specifier}],
            "rules": {"pbp/cognitive-complexity": ["error", {"max": 1}]},
        }
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        self.git("add", ".oxlintrc.json")
        self.git("commit", "-qm", "configure plugin")
        self.commit_change()

    def assert_needs_submodules(self, specifier: str):
        """The plugin measures a change, until a submodule it never uses is not checked out."""
        self.configure_plugin(specifier)
        self.assert_recorded_plugin_rejects_change()
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        for revisions in (("HEAD^", "HEAD"), ("HEAD^",)):
            with self.subTest(revisions=revisions):
                self.assert_submodule_incomplete("submodule packages/rules is not initialized", revisions)

    def test_package_linked_to_the_repository_needs_the_submodules(self):
        package = self.make_workspace_plugin()
        (package / "package.json").write_text(MANIFEST)
        self.link_package(package)
        self.assert_needs_submodules("@me/plugin/rules")

    def test_package_with_an_entry_file_linked_to_the_repository_needs_the_submodules(self):
        workspace = self.make_workspace_plugin()
        (self.install_package() / "pbp.mjs").symlink_to(workspace / "pbp.mjs")
        self.assert_needs_submodules("@me/plugin/rules")

    def test_package_committed_under_node_modules_needs_the_submodules(self):
        self.make_workspace_plugin()
        (self.install_package() / "pbp.mjs").write_bytes(test_check_js.standalone_plugin())
        self.git("add", "-f", "node_modules/@me/plugin")
        self.assert_needs_submodules("@me/plugin/rules")

    def test_absolute_plugin_path_needs_the_submodules(self):
        self.assert_needs_submodules(str(self.make_workspace_plugin() / "pbp.mjs"))

    def test_absolute_plugin_path_is_read_from_the_measured_commit(self):
        plugin = self.make_workspace_plugin() / "pbp.mjs"
        self.configure_plugin(str(plugin))
        self.replace_with_silent_plugin(plugin)
        self.assert_recorded_plugin_rejects_change()

    def test_package_linked_above_the_config_directory_is_checked_and_linked(self):
        self.link_package(self.make_workspace_plugin(), "a")
        tree = Path(tempfile.mkdtemp(prefix="pbp-plugin-tree-"))
        self.addCleanup(shutil.rmtree, tree)
        prepare_plugins(self.repo, None, tree, "a/b/c", ["@me/plugin"], [])
        self.assertTrue((tree / "a/node_modules/@me/plugin/pbp.mjs").is_file())
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        with self.assertRaisesRegex(PluginPathError, "submodule packages/rules is not initialized"):
            prepare_plugins(self.repo, None, tree, "a/b/c", ["@me/plugin"], [])

    def test_package_from_outside_the_repository_needs_the_submodules(self):
        self.make_workspace_plugin()
        package = Path(tempfile.mkdtemp(prefix="pbp-outside-plugin-"))
        self.addCleanup(shutil.rmtree, package)
        (package / "package.json").write_text(MANIFEST)
        (package / "pbp.mjs").write_bytes(test_check_js.standalone_plugin())
        self.link_package(package)
        self.assert_needs_submodules("@me/plugin/rules")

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
