"""Analyzer selection for complexity/run.sh.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_needed_analyzers.py"
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from needed_analyzers import classify

SCRIPT = Path(__file__).resolve().parent / "needed_analyzers.py"


class NeededAnalyzers(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name).resolve()
        self.git("init", "-q")

    def git(self, *args: str) -> str:
        cmd = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        return subprocess.run(cmd, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self, files: dict[str, str]) -> None:
        for name, content in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def test_js_only_needs_only_oxlint(self) -> None:
        self.commit({"src/app.ts": "export const x = 1;\n", "README.md": "hi\n"})
        self.assertEqual(classify(["src/app.ts", "README.md"], self.repo), ["oxlint"])

    def test_gdscript_only_needs_only_godot_guard(self) -> None:
        self.commit({"player.gd": "func run():\n\tpass\n", "Makefile": "all:\n\ttrue\n"})
        self.assertEqual(classify(["player.gd", "Makefile"], self.repo), ["godot-guard"])

    def test_python_php_rust_need_pbp_complexity(self) -> None:
        for name in ("a.py", "b.pyw", "c.php", "d.rs"):
            with self.subTest(name=name):
                self.assertEqual(classify([name], self.repo), ["pbp-complexity"])

    def test_extensionless_python_script_needs_pbp_complexity_but_makefile_does_not(self) -> None:
        self.commit(
            {
                "Makefile": "test:\n\ttrue\n",
                "bin/tool": "#!/usr/bin/env python3\nprint(1)\n",
                "bin/shell": "#!/usr/bin/env bash\necho hi\n",
            }
        )
        self.assertEqual(classify(["Makefile", "bin/shell"], self.repo), [])
        self.assertEqual(classify(["Makefile", "bin/tool"], self.repo), ["pbp-complexity"])

    def test_node_modules_files_are_ignored(self) -> None:
        self.assertEqual(classify(["node_modules/pkg/index.js", "apps/web/node_modules/x/a.py"], self.repo), [])

    def test_cli_reads_nul_separated_paths(self) -> None:
        self.commit({"a.ts": "export const a = 1;\n", "b.py": "x = 1\n"})
        result = subprocess.run(
            ["python3", "-I", str(SCRIPT)],
            cwd=self.repo,
            input=b"a.ts\0b.py\0",
            capture_output=True,
            check=True,
        )
        self.assertEqual(result.stdout.decode().strip(), "oxlint pbp-complexity")


if __name__ == "__main__":
    unittest.main()
