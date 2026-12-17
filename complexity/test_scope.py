"""The complexity action's SCOPE end to end: run.sh in a scratch NavHur repository, with the pinned binaries.

Downloads the pinned releases, so it needs network and GH_TOKEN.
run.sh uses a scratch HOME, so a signed-in gh alone is not enough: GH_TOKEN="$(gh auth token)".
Run from the repository root: python3 -m unittest discover -s complexity -p "test_scope.py"
"""

from __future__ import annotations

import unittest

from scratch_repo import AT_THE_LIMIT, JS_OVER_THE_LIMIT, OVER_THE_LIMIT, ScratchRepo


class Scope(ScratchRepo):
    def test_tree_scope_fails_on_an_over_limit_function_the_change_did_not_touch(self):
        self.commit("over.py", OVER_THE_LIMIT)
        self.base = self.git("rev-parse", "HEAD").strip()
        self.commit("ok.py", AT_THE_LIMIT)
        self.assertEqual(self.run_action().returncode, 0)
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("nested: cognitive 10 > 6", result.stdout)

    def test_tree_scope_passes_a_clean_tree(self):
        self.commit("ok.py", AT_THE_LIMIT)
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Complexity of", result.stdout)
        self.assertIn("EMPTY..HEAD", result.stdout)

    def test_tree_scope_measures_without_a_base_commit(self):
        self.commit("over.js", JS_OVER_THE_LIMIT)
        self.base = "0" * 40
        result = self.run_action(scope="tree")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("nothing to compare", result.stdout)
        self.assertIn("nested: cognitive 11, cyclomatic 6", result.stdout)

    def test_an_unknown_scope_fails(self):
        result = self.run_action(scope="everything")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("::error title=complexity::unknown scope 'everything'; use diff or tree", result.stdout)


if __name__ == "__main__":
    unittest.main()
