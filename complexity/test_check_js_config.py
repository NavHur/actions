"""`measure_complexity.py --check` scores JS by its own rules: a repository's config, plugins and names hide nothing.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

from test_check_js import JavaScriptCheckFixture
from test_check_js_gaps import CYCLOMATIC_21


class CheckConfiguredJavaScript(JavaScriptCheckFixture):
    def assert_fails_with(self, *lines: str) -> str:
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)
        for line in lines:
            self.assertIn(line, result.stdout)
        return result.stdout

    def test_only_a_node_modules_directory_is_left_out(self):
        for directory in ("my_node_modules", "node_modules"):
            (self.repo / directory).mkdir()
            (self.repo / directory / "b.js").write_text(CYCLOMATIC_21)
        output = self.assert_fails_with("my_node_modules/b.js:1 flat: cyclomatic 21 > 16")
        self.assertIn("in 1 changed source files", output)


if __name__ == "__main__":
    import unittest

    unittest.main()
