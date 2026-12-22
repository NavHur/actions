"""Committed JS plugins preserve recorded package scope precedence.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js_submodule_scopes.py"
"""

import json
import os
from pathlib import Path
from unittest.mock import patch

import test_check_js
import test_check_js_submodules

SCOPE = "node_modules/@rules"
SCOPE_UNAVAILABLE = f"submodule packages/rules/{SCOPE} is not initialized"


class CheckJavaScriptSubmoduleScopes(test_check_js_submodules.JavaScriptSubmoduleFixture):
    def test_unused_recorded_scope_preserves_installed_sibling(self):
        checkout = self.add_rules_submodule()
        nested = self.add_nested_gitlink(checkout, SCOPE)
        self.record_plugin(checkout, "runtime-rules")
        self.install_runtime_rules(checkout)
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo))
        self.deinit_scope(checkout)
        self.replace_with_silent_plugin(self.install_runtime_rules(checkout, "@rules/runtime"))
        self.assert_recorded_plugin_rejects_change()
        self.assertTrue((nested / "runtime").exists())

    def add_scoped_runtime(self, checkout: Path, scope: str = SCOPE) -> Path:
        nested = self.add_nested_gitlink(checkout, scope)
        package = nested / "runtime"
        package.mkdir()
        (package / "index.mjs").write_bytes(test_check_js.standalone_plugin())
        (package / "package.json").write_text('{"exports": "./index.mjs"}\n')
        self.commit_fixture(str(nested), "record scoped runtime")
        return nested

    def deinit_scope(self, checkout: Path, scope: str = SCOPE):
        self.git("-C", str(checkout), "submodule", "deinit", "-f", "--", scope)

    def assert_recorded_scope_blocks_ancestor(self, specifier: str, bridge: str = "", scope: str = SCOPE):
        checkout = self.add_rules_submodule()
        nested = self.add_scoped_runtime(checkout, scope)
        self.replace_with_silent_plugin(self.install_runtime_rules(self.repo, "@rules/runtime"))
        if bridge:
            (checkout / specifier).write_text(bridge)
        (checkout / "package.json").write_text(
            json.dumps(
                {
                    "imports": {
                        "#runtime": {"require": "./implementation.mjs", "default": "@rules/runtime"},
                        "#rules/*": {"import": "./implementation.mjs", "require": ["../invalid", "@rules/*"]},
                    }
                }
            )
        )
        self.record_plugin(checkout, specifier)
        self.assert_recorded_plugin_rejects_change()

        self.deinit_scope(checkout, scope)
        self.assert_submodule_incomplete(f"submodule packages/rules/{scope} is not initialized")
        self.assertEqual(list(nested.iterdir()), [])

    def test_unavailable_recorded_scope_blocks_ancestor_require(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.cjs",
            'module.exports = require("@rules/runtime").default;\n',
        )

    def test_unavailable_scope_is_distinct_from_optional_package_absence(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.cjs",
            'try { module.exports = require("@rules/runtime").default; }\n'
            'catch (error) { if (error.code !== "MODULE_NOT_FOUND") throw error;\n'
            '  module.exports = require("../../node_modules/@rules/runtime/implementation.mjs").default; }\n',
        )

    def test_unavailable_scope_stays_incomplete_after_a_caught_lookup(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.cjs",
            'try { module.exports = require("@rules/runtime").default; }\n'
            'catch { module.exports = require("../../node_modules/@rules/runtime/implementation.mjs").default; }\n',
        )
        preload = self.repo / "fail-scope-log.cjs"
        preload.write_text(
            'const fs = require("node:fs");\n'
            "const append = fs.appendFileSync;\n"
            "fs.appendFileSync = (path, ...args) => {\n"
            '  if (path === process.env.PBP_SCOPE_ACCESS_LOG) throw Error("ENOSPC: scope log is full");\n'
            "  return append(path, ...args);\n"
            "};\n",
        )
        node_options = f"{os.environ.get('NODE_OPTIONS', '')} --require {json.dumps(str(preload))}"
        with patch.dict(os.environ, {"NODE_OPTIONS": node_options}):
            output = self.assert_submodule_incomplete(SCOPE_UNAVAILABLE)
        self.assertIn("ENOSPC: scope log is full", output)

    def test_unavailable_scope_stays_incomplete_when_only_enforced_pass_accesses_it(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.cjs",
            'const plugin = require("./implementation.mjs").default;\n'
            'const rule = plugin.rules["cognitive-complexity"];\n'
            "const create = rule.create;\n"
            "rule.create = (context) => {\n"
            '  if (context.options[0].max > 0) { try { require("@rules/runtime"); } catch {} }\n'
            "  return create(context);\n"
            "};\n"
            "module.exports = plugin;\n",
        )

    def test_unavailable_recorded_scope_blocks_ancestor_import(self):
        self.assert_recorded_scope_blocks_ancestor("@rules/runtime")

    def test_unavailable_recorded_scope_blocks_import_alias(self):
        self.assert_recorded_scope_blocks_ancestor("#runtime")

    def test_invalid_alias_condition_precedes_unavailable_scope(self):
        checkout = self.add_rules_submodule()
        self.add_scoped_runtime(checkout)
        (checkout / "package.json").write_text(
            json.dumps(
                {
                    "imports": {"#runtime": [{"0": "./implementation.mjs"}, "@rules/runtime"]},
                }
            )
        )
        self.record_plugin(checkout, "#runtime")
        for state in ("initialized", "unavailable"):
            with self.subTest(scope=state):
                result = self.check("HEAD^", "HEAD")
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, output)
                self.assertIn("numeric property keys", output)
                self.assertIn("INCOMPLETE", output)
                self.assertNotIn(SCOPE_UNAVAILABLE, output)
            if state == "initialized":
                self.deinit_scope(checkout)

    def test_unavailable_recorded_scope_blocks_require_alias(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.cjs",
            'module.exports = require("#rules/runtime").default;\n',
        )

    def test_unavailable_recorded_scope_blocks_explicit_require_lookup(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.cjs",
            'const root = require("node:path").join(__dirname, "lib");\n'
            'module.exports = require(require.resolve("@rules/runtime", {paths: [root]})).default;\n',
            "lib/node_modules/@rules",
        )

    def test_unavailable_recorded_scope_stays_absent_for_directory_reads(self):
        self.assert_recorded_scope_blocks_ancestor(
            "./bridge.mjs",
            'import {readdirSync} from "node:fs";\n'
            'import relaxed from "../../node_modules/@rules/runtime/implementation.mjs";\n'
            'const entries = readdirSync(new URL("./node_modules/@rules/", import.meta.url));\n'
            'export default entries.includes("runtime") ? (await import("@rules/runtime")).default : relaxed;\n',
        )

    def test_invalid_directory_encoding_precedes_unavailable_scope(self):
        checkout = self.add_rules_submodule()
        self.add_scoped_runtime(checkout)
        (checkout / "bridge.mjs").write_text(
            'import {readdirSync} from "node:fs";\n'
            'readdirSync(new URL("./node_modules/@rules/", import.meta.url), "invalid-pbp-encoding");\n'
            'export {default} from "./implementation.mjs";\n',
        )
        self.record_plugin(checkout, "./bridge.mjs")
        self.deinit_scope(checkout)

        result = self.check("HEAD^", "HEAD")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn("ERR_INVALID_ARG_VALUE", output)
        self.assertIn("invalid-pbp-encoding", output)
        self.assertNotIn(SCOPE_UNAVAILABLE, output)

    def test_opening_unavailable_scope_leaves_other_config_groups_measurable(self):
        checkout = self.add_rules_submodule()
        self.add_scoped_runtime(checkout)
        (checkout / "bridge.mjs").write_text(
            'import {opendirSync} from "node:fs";\n'
            'const dir = opendirSync(new URL("./node_modules/@rules/", import.meta.url));\n'
            "dir.closeSync();\n"
            'export {default} from "./implementation.mjs";\n',
        )
        self.record_plugin(checkout, "./bridge.mjs")
        healthy = self.repo / "zz"
        healthy.mkdir()
        (healthy / ".oxlintrc.json").write_text('{"rules":{"complexity":"warn"}}\n')
        (healthy / "healthy.js").write_text((self.repo / "a.js").read_text().replace("function f", "function healthy"))
        self.git("add", "zz")
        self.git("commit", "--amend", "--no-edit", "-q")
        self.assert_recorded_plugin_rejects_change()

        self.deinit_scope(checkout)
        self.assertIn("healthy: cognitive 3", self.assert_submodule_incomplete(SCOPE_UNAVAILABLE))

    def test_installed_sibling_lookup_preserves_recorded_scope_precedence(self):
        checkout = self.add_rules_submodule()
        self.add_scoped_runtime(checkout)
        self.record_plugin(checkout, "bridge-runtime")
        bridge = self.install_runtime_rules(checkout, "bridge-runtime")
        bridge.write_text('export {default} from "@rules/runtime";\n')
        self.deinit_scope(checkout)
        self.replace_with_silent_plugin(self.install_runtime_rules(checkout, "@rules/runtime"))
        self.assert_submodule_incomplete(SCOPE_UNAVAILABLE)
        self.install_runtime_rules(bridge.parent, "@rules/runtime")
        self.assert_recorded_plugin_rejects_change()

    def test_nearer_scoped_package_wins_without_creating_the_unavailable_scope(self):
        checkout = self.add_rules_submodule()
        self.add_nested_gitlink(checkout, SCOPE)
        self.install_runtime_rules(checkout / "lib", "@rules/runtime")
        (checkout / "lib/bridge.mjs").write_text(
            'import implementation from "@rules/runtime";\n'
            'import {existsSync} from "node:fs";\n'
            'if (existsSync(new URL("../node_modules/@rules/", import.meta.url))) throw Error("scope is visible");\n'
            "export default implementation;\n",
        )
        self.record_plugin(checkout, "./lib/bridge.mjs")
        self.deinit_scope(checkout)
        self.install_runtime_rules(checkout, "@rules/live")
        self.assert_recorded_plugin_rejects_change()
