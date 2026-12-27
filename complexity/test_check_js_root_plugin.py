"""A working tree run with an oxlint plugin at the repository root, which copies the whole repository beside it.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js_root_plugin.py"
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from test_check_js import JavaScriptCheckFixture, standalone_plugin


class CheckRootPlugin(JavaScriptCheckFixture):
    def write_root_plugin(self, source: bytes):
        """A plugin at the repository root, where a working tree run copies the whole repository beside it."""
        (self.repo / "rules.mjs").write_bytes(source)
        config = {"jsPlugins": ["./rules.mjs"], "rules": {"pbp/cognitive-complexity": ["error", {"max": 1}]}}
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")

    def test_dangling_links_beside_a_root_plugin_do_not_stop_the_run(self):
        self.write_root_plugin(standalone_plugin())
        (self.repo / "sub").mkdir()
        for link, target in [
            ("gone", "missing"),
            ("sub/gone", "/missing/file"),
            ("loop", "loop"),
            ("thorn", "a.js/missing"),
        ]:
            (self.repo / link).symlink_to(target)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("f: cognitive 3, cyclomatic 3  OVER: cognitive 3 > 1 [lint: error]", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_a_relative_link_beside_a_root_plugin_is_still_copied(self):
        self.write_root_plugin(b'export { default } from "./sub/linked.mjs";\n')
        (self.repo / "sub").mkdir()
        (self.repo / "sub/real.mjs").write_bytes(standalone_plugin())
        (self.repo / "sub/linked.mjs").symlink_to("real.mjs")
        result = self.check()
        self.assertIn("f: cognitive 3, cyclomatic 3  OVER: cognitive 3 > 1 [lint: error]", result.stdout, result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_a_root_plugin_that_loads_a_dangling_link_is_reported(self):
        self.write_root_plugin(b'export { default } from "./linked.mjs";\n')
        (self.repo / "linked.mjs").symlink_to("missing.mjs")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("linked.mjs", result.stdout)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_a_link_to_an_unreadable_place_is_not_skipped(self):
        self.write_root_plugin(standalone_plugin())
        locked = Path(tempfile.mkdtemp(prefix="pbp-locked-"))
        self.addCleanup(locked.rmdir)
        locked.chmod(0)
        (self.repo / "secret").symlink_to(locked / "file")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Permission denied", result.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_a_link_to_an_unreadable_file_is_not_skipped(self):
        self.write_root_plugin(standalone_plugin())
        outside = tempfile.TemporaryDirectory(prefix="pbp-unreadable-")
        self.addCleanup(outside.cleanup)
        unreadable = Path(outside.name) / "file"
        unreadable.touch(mode=0)
        (self.repo / "secret").symlink_to(unreadable)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Permission denied", result.stderr)
