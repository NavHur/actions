"""Committed JS plugins backed by submodules use the recorded Git objects.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js_submodules.py"
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import test_check_js


class JavaScriptSubmoduleFixture(test_check_js.JavaScriptCheckFixture):
    def setUp(self):
        super().setUp()
        self.plugin = self.make_linked_plugin()

    def commit_fixture(self, checkout: str, message: str):
        self.git("-C", checkout, "add", ".")
        self.git("-C", checkout, "-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-qm", message)

    def add_rules_submodule(self) -> Path:
        source = self.repo / "rules-source"
        self.git("init", "-q", str(source))
        (source / "implementation.mjs").write_bytes(test_check_js.standalone_plugin())
        self.commit_fixture(str(source), "add implementation")
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "packages/rules")
        return self.repo / "packages/rules"

    def add_nested_gitlink(self, checkout: Path, name: str) -> Path:
        self.git(
            "-C",
            str(checkout),
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(self.repo / "rules-source"),
            name,
        )
        return checkout / name

    def record_plugin(self, checkout: Path, specifier: str):
        (checkout / "pbp.mjs").write_text(f"export {{default}} from {json.dumps(specifier)};\n")
        self.commit_fixture(str(checkout), "record plugin entrypoint")
        self.plugin.symlink_to(os.path.relpath(checkout / "pbp.mjs", self.plugin.parent))
        self.git("add", "-f", str(self.plugin.relative_to(self.repo)), str(checkout))
        self.git("commit", "-qm", "track plugin")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")

    def make_plugin_submodule(self) -> Path:
        checkout = self.add_rules_submodule()
        self.record_plugin(checkout, "./implementation.mjs")
        return checkout / "implementation.mjs"

    def make_nested_plugin_submodule(self) -> Path:
        checkout = self.add_rules_submodule()
        nested = self.add_nested_gitlink(checkout, "nested")
        self.record_plugin(checkout, "./nested/implementation.mjs")
        return nested / "implementation.mjs"

    def make_owned_plugin(self) -> Path:
        """Commit a plugin outside node_modules beside a `vendor` submodule that records one of its own."""
        self.add_rules_submodule()
        rules = self.repo / "packages/plugin"
        rules.mkdir()
        (rules / "pbp.mjs").write_bytes(test_check_js.standalone_plugin())
        self.git("mv", "packages/rules", "packages/plugin/vendor")
        self.git("mv", "packages/plugin", "packages/rules")
        vendor = self.repo / "packages/rules/vendor"
        self.add_nested_gitlink(vendor, "examples")
        self.commit_fixture(str(vendor), "record nested submodule")
        config = {
            "jsPlugins": [{"name": "pbp", "specifier": "./packages/rules/pbp.mjs"}],
            "rules": {"pbp/cognitive-complexity": ["error", {"max": 1}]},
        }
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        self.git("add", ".oxlintrc.json", "packages/rules")
        self.git("commit", "-qm", "track plugin")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        return vendor

    def make_workspace_plugin(self) -> Path:
        """Commit a plugin package under `packages/` beside a submodule."""
        self.add_rules_submodule()
        package = self.repo / "packages/plugin"
        package.mkdir()
        (package / "pbp.mjs").write_bytes(test_check_js.standalone_plugin())
        self.git("add", "packages/plugin")
        self.git("commit", "-qm", "track workspace plugin")
        return package

    def commit_change(self):
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")

    def assert_working_tree_measures(self):
        result = self.check("HEAD^")
        self.assertIn("f: cognitive 3", result.stdout, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def assert_recorded_plugin_rejects_change(self):
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("f: cognitive 3", result.stdout, result.stdout + result.stderr)
        self.assertIn("[lint: error]", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def replace_with_silent_plugin(self, plugin: Path):
        """Write a valid `pbp` plugin whose `cognitive-complexity` reports nothing."""
        plugin.write_text(
            'export default { meta: { name: "pbp" }, rules: {\n'
            '  "cognitive-complexity": { meta: { schema: [{ type: "object" }] }, create() { return {}; } }\n'
            "}};\n"
        )

    def install_runtime_rules(self, checkout: Path, name: str = "runtime-rules") -> Path:
        package = checkout / "node_modules" / name
        package.mkdir(parents=True)
        (package / "package.json").write_text('{"exports": "./implementation.mjs"}\n')
        implementation = package / "implementation.mjs"
        implementation.write_bytes(test_check_js.standalone_plugin())
        return implementation

    def assert_submodule_incomplete(self, reason: str, revisions: tuple[str, ...] = ("HEAD^", "HEAD")) -> str:
        result = self.check(*revisions)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(reason, result.stdout, result.stdout + result.stderr)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)
        return result.stdout


class CheckJavaScriptSubmodules(JavaScriptSubmoduleFixture):
    def test_committed_plugin_link_uses_recorded_submodule_files(self):
        implementation = self.make_plugin_submodule()
        self.assert_recorded_plugin_rejects_change()
        self.replace_with_silent_plugin(implementation)
        self.assert_recorded_plugin_rejects_change()
        implementation.with_name("pbp.mjs").write_text(implementation.read_text())
        self.assert_recorded_plugin_rejects_change()

    def test_committed_plugin_import_uses_recorded_nested_gitlink(self):
        implementation = self.make_nested_plugin_submodule()
        self.assert_recorded_plugin_rejects_change()
        self.replace_with_silent_plugin(implementation)
        self.commit_fixture(str(implementation.parent), "lower score in nested checkout")
        self.assert_recorded_plugin_rejects_change()

    def test_installed_dependency_loads_beside_recorded_packages(self):
        checkout = self.add_rules_submodule()
        self.add_nested_gitlink(checkout, "node_modules/unrelated")
        self.add_nested_gitlink(checkout, "node_modules/@rules/recorded")
        self.record_plugin(checkout, "@rules/runtime")
        self.install_runtime_rules(checkout, "@rules/runtime")
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo, "@rules/runtime"))
        self.assert_recorded_plugin_rejects_change()

    def test_unreadable_submodule_is_not_replaced_by_its_live_files(self):
        checkout = self.add_rules_submodule()
        modules = self.add_nested_gitlink(checkout, "node_modules")
        self.install_runtime_rules(checkout)
        self.commit_fixture(str(modules), "record runtime")
        self.record_plugin(checkout, "runtime-rules")
        self.assert_recorded_plugin_rejects_change()
        self.replace_with_silent_plugin(modules / "runtime-rules/implementation.mjs")
        with (self.repo / ".git/modules/packages/rules/modules/node_modules/config").open("a") as config:
            config.write("!invalid\n")
        self.assert_submodule_incomplete("submodule packages/rules/node_modules: fatal: bad config line")

    def test_unused_unavailable_submodule_leaves_only_its_group_unmeasured(self):
        """The refusal does not depend on how, or whether, the plugin reaches the missing files."""
        checkout = self.add_rules_submodule()
        self.add_nested_gitlink(checkout, "examples")
        self.record_plugin(checkout, "./implementation.mjs")
        healthy = self.repo / "zz"
        healthy.mkdir()
        (healthy / ".oxlintrc.json").write_text('{"rules":{"complexity":"warn"}}\n')
        (healthy / "healthy.js").write_text((self.repo / "a.js").read_text().replace("function f", "function healthy"))
        self.git("add", "zz")
        self.git("commit", "--amend", "--no-edit", "-q")
        self.assert_recorded_plugin_rejects_change()
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", "examples")
        output = self.assert_submodule_incomplete("submodule packages/rules/examples is not initialized")
        self.assertIn("healthy: cognitive 3", output)

    def test_working_tree_run_refuses_an_uninitialized_submodule(self):
        self.make_owned_plugin()
        self.assert_working_tree_measures()
        self.git("submodule", "deinit", "-f", "--", "packages/rules/vendor")
        output = self.assert_submodule_incomplete("submodule packages/rules/vendor is not initialized", ("HEAD^",))
        self.assertIn("cannot load a plugin: ", output)
        self.assertNotIn("committed plugin", output)

    def test_working_tree_run_refuses_an_uninitialized_nested_submodule(self):
        vendor = self.make_owned_plugin()
        self.git("-C", str(vendor), "submodule", "deinit", "-f", "--", "examples")
        self.assert_submodule_incomplete("submodule packages/rules/vendor/examples is not initialized", ("HEAD^",))

    def test_working_tree_run_names_a_submodule_without_its_recorded_commit(self):
        vendor = self.make_owned_plugin()
        (vendor / ".git").unlink()
        self.git("init", "-q", str(vendor))
        self.commit_fixture(str(vendor), "unrelated history")
        self.assert_submodule_incomplete("submodule packages/rules/vendor at ", ("HEAD^",))

    def test_working_tree_run_without_a_head_commit_reads_the_staged_submodules(self):
        self.make_owned_plugin()
        self.git("symbolic-ref", "HEAD", "refs/heads/unborn")
        result = self.check("EMPTY")
        self.assertIn("f: cognitive 3", result.stdout, result.stdout + result.stderr)
        self.git("submodule", "deinit", "-f", "--", "packages/rules/vendor")
        result = self.check("EMPTY")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("submodule packages/rules/vendor is not initialized", result.stdout, result.stderr)

    def test_working_tree_run_refuses_a_staged_submodule_that_is_not_checked_out(self):
        vendor = self.make_owned_plugin()
        self.git("rm", "-q", "--cached", "packages/rules/vendor")
        self.git("commit", "-qm", "record no submodule")
        self.git("add", "packages/rules/vendor")
        shutil.rmtree(vendor)
        self.assert_submodule_incomplete("submodule packages/rules/vendor is not initialized", ("HEAD~2",))

    def test_working_tree_run_ignores_a_submodule_staged_for_removal(self):
        vendor = self.make_owned_plugin()
        self.git("rm", "-q", "--cached", "packages/rules/vendor")
        shutil.rmtree(vendor)
        self.assert_working_tree_measures()

    def test_plugin_linked_from_node_modules_to_the_repository_needs_the_submodules(self):
        package = self.make_workspace_plugin()
        self.plugin.parent.rmdir()
        self.plugin.parent.symlink_to(package)
        self.commit_change()
        self.assert_recorded_plugin_rejects_change()
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        for revisions in (("HEAD^", "HEAD"), ("HEAD^",)):
            with self.subTest(revisions=revisions):
                self.assert_submodule_incomplete("submodule packages/rules is not initialized", revisions)

    def test_unavailable_submodule_does_not_affect_a_config_without_committed_plugins(self):
        self.add_rules_submodule()
        self.git("commit", "-qm", "add submodule")
        (self.repo / ".oxlintrc.json").write_text('{"rules":{"complexity":"warn"}}\n')
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", ".oxlintrc.json", "a.js")
        self.git("commit", "-qm", "change function")
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        result = self.check("HEAD^", "HEAD")
        self.assertIn("f: cognitive 3", result.stdout, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_unavailable_submodule_does_not_affect_a_config_with_only_installed_plugins(self):
        self.add_rules_submodule()
        self.plugin.write_bytes(test_check_js.standalone_plugin())
        self.git("commit", "-qm", "add submodule")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        self.git("submodule", "deinit", "-f", "--", "packages/rules")
        self.assert_recorded_plugin_rejects_change()

    def test_missing_recorded_blob_names_its_submodule(self):
        checkout = self.make_nested_plugin_submodule().parent
        oid = subprocess.check_output(
            ["git", "-C", str(checkout), "rev-parse", "HEAD:implementation.mjs"], text=True
        ).strip()
        git_dir = self.repo / ".git/modules/packages/rules/modules/nested"
        (git_dir / "objects" / oid[:2] / oid[2:]).unlink()
        self.assert_submodule_incomplete("could not read recorded blob for packages/rules/nested/implementation.mjs")

    def test_file_at_a_submodule_path_is_not_reported_as_uninitialized(self):
        checkout = self.make_plugin_submodule().parent
        shutil.rmtree(checkout)
        checkout.write_text("in the way\n")
        output = self.assert_submodule_incomplete("submodule packages/rules is not a directory")
        self.assertNotIn("git submodule update", output)

    def test_committed_plugin_prefers_submodule_installed_dependencies(self):
        checkout = self.add_rules_submodule()
        self.record_plugin(checkout, "runtime-rules")
        self.install_runtime_rules(checkout)
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo))
        self.assert_recorded_plugin_rejects_change()
        self.replace_with_silent_plugin(checkout / "node_modules/runtime-rules/implementation.mjs")
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("f: cognitive -, cyclomatic 3", result.stdout)

    def test_committed_plugin_imports_unchanged_files_from_the_superproject(self):
        checkout = self.add_rules_submodule()
        helper = self.repo / "common/shared.mjs"
        helper.parent.mkdir()
        helper.write_bytes(test_check_js.standalone_plugin())
        self.git("add", "common/shared.mjs")
        self.git("commit", "-qm", "track shared plugin implementation")
        self.record_plugin(checkout, "../../common/shared.mjs")
        self.replace_with_silent_plugin(helper)
        self.assert_recorded_plugin_rejects_change()

    def test_committed_plugin_loads_from_an_export_ignored_blob(self):
        checkout = self.add_rules_submodule()
        (checkout / ".gitattributes").write_text("pbp.mjs export-ignore\n")
        self.record_plugin(checkout, "./implementation.mjs")
        self.assert_recorded_plugin_rejects_change()

    def test_snapshot_does_not_write_the_analyzer_config_through_a_tracked_link(self):
        live_config = self.repo / "live-config.json"
        live_config.write_text("{}\n")
        (self.repo / ".pbp-measure.oxlintrc.json").symlink_to(live_config)
        self.git("add", ".pbp-measure.oxlintrc.json")
        self.make_plugin_submodule()
        self.assert_recorded_plugin_rejects_change()
        self.assertEqual(live_config.read_text(), "{}\n")

    def test_uninitialized_plugin_submodule_reports_incomplete_coverage(self):
        checkout = self.make_plugin_submodule().parent.relative_to(self.repo)
        self.git("submodule", "deinit", "-f", "--", str(checkout))
        self.assert_submodule_incomplete(f"submodule {checkout} is not initialized")

    def test_missing_recorded_plugin_commit_reports_incomplete_coverage(self):
        checkout = self.make_plugin_submodule().parent
        (checkout / ".git").unlink()
        self.git("init", "-q", str(checkout))
        self.commit_fixture(str(checkout), "unrelated history")
        self.assert_submodule_incomplete("not a tree object")

    def test_broken_plugin_submodule_reports_git_failure(self):
        checkout = self.make_plugin_submodule().parent.relative_to(self.repo)
        with (self.repo / ".git/modules" / checkout / "config").open("a") as config:
            config.write("!invalid\n")
        self.assert_submodule_incomplete("bad config line")
