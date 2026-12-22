"""Committed JS plugins backed by submodules use the recorded Git objects.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js_submodules.py"
"""

import json
import os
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

    def assert_submodule_incomplete(self, reason: str) -> str:
        result = self.check("HEAD^", "HEAD")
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

    def test_installed_plugin_cannot_skip_unavailable_scope(self):
        self.add_rules_submodule()
        scope = self.plugin.parents[2] / "@rules"
        (self.repo / ".gitignore").unlink()
        self.add_nested_gitlink(self.repo, str(scope.relative_to(self.repo)))
        self.plugin.write_text('export {default} from "@rules/runtime";')
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo, "@rules/runtime"))
        self.git("commit", "-qm", "record scope")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        self.git("submodule", "deinit", "-f", "--", str(scope.relative_to(self.repo)))
        self.assert_submodule_incomplete(f"submodule {scope.relative_to(self.repo)} is not initialized")

    def test_installed_sibling_survives_recorded_and_unavailable_package(self):
        checkout = self.add_rules_submodule()
        package = "node_modules/unrelated"
        self.add_nested_gitlink(checkout, package)
        self.record_plugin(checkout, "runtime-rules")
        self.install_runtime_rules(checkout)
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo))
        self.assert_recorded_plugin_rejects_change()
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", package)
        self.assert_recorded_plugin_rejects_change()

    def test_unavailable_dependency_directory_blocks_live_replacement(self):
        checkout = self.add_rules_submodule()
        modules = self.add_nested_gitlink(checkout, "node_modules")
        self.install_runtime_rules(checkout)
        self.commit_fixture(str(modules), "record runtime")
        self.record_plugin(checkout, "runtime-rules")
        self.assert_recorded_plugin_rejects_change()
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", "node_modules")
        self.replace_with_silent_plugin(self.install_runtime_rules(checkout))
        self.assert_submodule_incomplete("submodule packages/rules/node_modules is not initialized")

    def test_caught_relative_import_cannot_hide_unavailable_gitlink(self):
        checkout = self.add_rules_submodule()
        self.add_nested_gitlink(checkout, "vendor")
        self.replace_with_silent_plugin(checkout / "silent.mjs")
        (checkout / "bridge.mjs").write_text(
            'export default (await import("./vendor/implementation.mjs").catch(() => import("./silent.mjs"))).default;'
        )
        self.record_plugin(checkout, "./bridge.mjs")
        self.assert_recorded_plugin_rejects_change()
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", "vendor")
        self.assert_submodule_incomplete("submodule packages/rules/vendor is not initialized")

    def test_caught_package_require_cannot_hide_unavailable_gitlink(self):
        checkout = self.add_rules_submodule()
        package = "node_modules/runtime-rules"
        nested = self.add_nested_gitlink(checkout, package)
        (nested / "package.json").write_text('{"exports":"./implementation.mjs"}')
        self.commit_fixture(str(nested), "record runtime")
        self.replace_with_silent_plugin(checkout / "silent.mjs")
        (checkout / "bridge.cjs").write_text(
            'try { module.exports = require("runtime-rules").default; }'
            'catch { module.exports = require("./silent.mjs").default; }'
        )
        self.record_plugin(checkout, "./bridge.cjs")
        self.assert_recorded_plugin_rejects_change()
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", package)
        self.assert_submodule_incomplete(f"submodule packages/rules/{package} is not initialized")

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

    def test_unavailable_recorded_package_blocks_installed_replacements(self):
        checkout = self.add_rules_submodule()
        package = "node_modules/runtime-rules"
        nested = self.add_nested_gitlink(checkout, package)
        (nested / "package.json").write_text('{"exports": "./implementation.mjs"}\n')
        self.commit_fixture(str(nested), "record runtime package")
        self.record_plugin(checkout, "runtime-rules")
        self.assert_recorded_plugin_rejects_change()

        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", package)
        nested.rmdir()
        reason = f"submodule packages/rules/{package} is not initialized"
        with self.subTest(installation="absent"):
            self.assert_submodule_incomplete(reason)
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo))
        with self.subTest(installation="ancestor"):
            self.assert_submodule_incomplete(reason)
        self.replace_with_silent_plugin(self.install_runtime_rules(checkout))
        with self.subTest(installation="live and ancestor"):
            self.assert_submodule_incomplete(reason)

    def test_committed_plugin_loads_without_an_unused_nested_gitlink(self):
        checkout = self.add_rules_submodule()
        paths = ("examples", "node_modules/runtime-rules", "node_modules/@rules")
        for path in paths:
            self.add_nested_gitlink(checkout, path)
        self.record_plugin(checkout, "./implementation.mjs")
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", *paths)
        self.assert_recorded_plugin_rejects_change()

    def assert_recorded_manifest_cannot_select_a_replacement(self, extension: str, bridge: str):
        checkout = self.add_rules_submodule()
        package = "node_modules/runtime-rules"
        nested = self.add_nested_gitlink(checkout, package)
        (nested / "package.json").write_text('{"strict": true}\n')
        self.commit_fixture(str(nested), "record rule selection")
        self.replace_with_silent_plugin(checkout / "relaxed.mjs")
        (checkout / f"bridge.{extension}").write_text(bridge)
        self.record_plugin(checkout, f"./bridge.{extension}")
        self.assert_recorded_plugin_rejects_change()

        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", package)
        self.assert_submodule_incomplete(f"submodule packages/rules/{package} is not initialized")

    def test_unavailable_recorded_manifest_blocks_relative_require(self):
        self.assert_recorded_manifest_cannot_select_a_replacement(
            "cjs",
            'const manifest = require("./node_modules/runtime-rules/package.json");\n'
            'module.exports = require(manifest.strict ? "./implementation.mjs" : "./relaxed.mjs").default;\n',
        )

    def test_unavailable_recorded_manifest_blocks_relative_import(self):
        self.assert_recorded_manifest_cannot_select_a_replacement(
            "mjs",
            'import manifest from "./node_modules/runtime-rules/package.json" with {type: "json"};\n'
            'import strict from "./implementation.mjs";\nimport relaxed from "./relaxed.mjs";\n'
            "export default manifest.strict ? strict : relaxed;\n",
        )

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
        output = self.assert_submodule_incomplete(f"submodule {checkout} is not initialized")
        self.assertIn("pbp.mjs", output)

    def test_uninitialized_imported_gitlink_reports_incomplete_coverage(self):
        nested = self.make_nested_plugin_submodule().parent
        self.git("-C", str(nested.parent), "submodule", "deinit", "-f", "--", nested.name)
        self.assert_submodule_incomplete("submodule packages/rules/nested is not initialized")

    def test_commonjs_require_reports_git_failure_for_a_required_nested_gitlink(self):
        checkout = self.add_rules_submodule()
        self.add_nested_gitlink(checkout, "nested")
        (checkout / "bridge.cjs").write_text('module.exports = require("./nested/implementation.mjs");\n')
        self.record_plugin(checkout, "./bridge.cjs")
        with (self.repo / ".git/modules/packages/rules/modules/nested/config").open("a") as config:
            config.write("!invalid\n")
        self.assert_submodule_incomplete("submodule packages/rules/nested: fatal: bad config line")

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
