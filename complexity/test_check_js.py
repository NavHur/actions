"""`measure_complexity.py --check` on JS-family files oxlint cannot parse: listed, not failed.

Run from the repository root: python3 -m unittest discover -s complexity -p "test_check_js*.py"
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from js_skill import PLUGIN, installed_skill

# pbp.mjs's one relative import (@navhur/oxlint-rules 0.2.0+).
PLUGIN_IMPORT = "'./function-identity.mjs'"


def standalone_plugin() -> bytes:
    """pbp.mjs with its relative import made absolute, so a copy loads under any name or directory."""
    source = PLUGIN.read_text()
    if PLUGIN_IMPORT not in source:
        raise AssertionError(f"{PLUGIN} no longer imports {PLUGIN_IMPORT}; update standalone_plugin")
    return source.replace(PLUGIN_IMPORT, json.dumps(PLUGIN.with_name("function-identity.mjs").as_uri())).encode()


class JavaScriptCheckFixture(unittest.TestCase):
    def setUp(self):
        self.skill = installed_skill()
        self.repo = Path(tempfile.mkdtemp(prefix="pbp-check-js-"))
        self.addCleanup(shutil.rmtree, self.repo)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        (self.repo / "a.js").write_text("function f() { return 0; }\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def measure(self, *args, scripts: Path | None = None) -> subprocess.CompletedProcess:
        scripts = scripts or self.skill / "scripts"
        env = {**os.environ, "HOST_CHECK_ACTIVE": "1", "CI": "true"}  # oxlint colors its errors under CI
        env.pop("PBP_OXLINT_PLUGIN", None)
        return subprocess.run(
            [sys.executable, str(scripts / "measure_complexity.py"), *args, "--repo", str(self.repo)],
            capture_output=True,
            text=True,
            env=env,
        )

    def check(self, *revision, scripts: Path | None = None) -> subprocess.CompletedProcess:
        return self.measure(*(revision or ("HEAD",)), "--check", scripts=scripts)

    def report(self, *revision, scripts: Path | None = None) -> subprocess.CompletedProcess:
        return self.measure(*(revision or ("HEAD",)), scripts=scripts)

    def install_config(self):
        package = "skills/pedro-best-practices/node_modules"
        modules = self.repo / package
        modules.parent.mkdir(parents=True)
        modules.symlink_to(self.skill / "node_modules", target_is_directory=True)
        (self.repo / ".gitignore").write_text(package + "\n")
        config = {
            "jsPlugins": [{"name": "pbp", "specifier": f"./{package}/@navhur/oxlint-rules/pbp.mjs"}],
            "rules": {"pbp/cognitive-complexity": ["error", {"max": 1}]},
        }
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        self.git("add", ".gitignore", ".oxlintrc.json")
        self.git("commit", "-qm", "configuration")

    def make_linked_plugin(self):
        self.install_config()
        modules = self.repo / "skills/pedro-best-practices/node_modules"
        modules.unlink()
        plugin = modules / "@navhur/oxlint-rules/pbp.mjs"
        plugin.parent.mkdir(parents=True)
        return plugin


class CheckJavaScript(JavaScriptCheckFixture):
    def test_dangling_config_escape_reports_invalid_json(self):
        (self.repo / ".oxlintrc.json").write_text('{"a": "b\\')
        (self.repo / "a.js").write_text("function f() {}")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn(".oxlintrc.json: invalid JSON", result.stdout)

    def test_unterminated_block_comment_reports_invalid_json(self):
        (self.repo / ".oxlintrc.json").write_text("{} /* dangling")
        (self.repo / "a.js").write_text("function f() {}")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn(".oxlintrc.json: invalid JSON", result.stdout)

    def test_failed_plugin_load_leaves_other_groups_measured(self):
        config = {"jsPlugins": ["./rules.mjs"], "rules": {"pbp/cognitive-complexity": "error"}}
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        (self.repo / "z").mkdir()
        (self.repo / "z/.oxlintrc.json").write_text("{}")
        (self.repo / "z/z.js").write_text("function healthy(a) { if (a) return 1; }")
        (self.repo / "a.js").write_text("function f() {}")
        self.git("tag", "base")
        missing = self.check()
        self.assertIn("INCOMPLETE", missing.stdout, missing.stderr)
        self.assertIn("rules.mjs", missing.stdout)
        self.assertIn("healthy: cognitive 1", missing.stdout)
        for source, cause in [
            ('import "./missing.mjs"', "missing.mjs"),
            ("export default { not valid js", "SyntaxError"),
        ]:
            (self.repo / "rules.mjs").write_text(source)
            self.git("add", ".")
            self.git("commit", "-qm", "broken plugin")
            for revisions in [("base", "HEAD"), ("base",)]:
                with self.subTest(source=source, revisions=revisions):
                    result = self.check(*revisions)
                    self.assertIn("INCOMPLETE", result.stdout, result.stderr)
                    self.assertIn("rules.mjs", result.stdout)
                    self.assertIn(cause, result.stdout)
                    self.assertIn("healthy: cognitive 1", result.stdout)

    def test_committed_file_uses_the_installed_plugin_and_repository_limit(self):
        self.install_config()
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("f: cognitive 3", result.stdout)
        self.assertIn("[lint: error]", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_committed_plugin_under_node_modules_is_read_from_the_revision(self):
        plugin = self.make_linked_plugin()
        content = standalone_plugin()
        plugin.write_bytes(content)
        installed = plugin.with_name("installed.mjs")
        installed.write_bytes(content)
        config_path = self.repo / ".oxlintrc.json"
        config = json.loads(config_path.read_text())
        config["jsPlugins"][0]["specifier"] = "./" + str(installed.relative_to(self.repo))
        config_path.write_text(json.dumps(config))
        nested = self.repo / "sub/.oxlintrc.json"
        nested.parent.mkdir()
        config["jsPlugins"][0]["specifier"] = "../" + str(installed.relative_to(self.repo))
        config["jsPlugins"].append({"name": "archived", "specifier": "../" + str(plugin.relative_to(self.repo))})
        config["rules"]["archived/cognitive-complexity"] = ["error", {"max": 1}]
        nested.write_text(json.dumps(config))
        self.git("add", "-f", str(plugin.relative_to(self.repo)), ".oxlintrc.json", "sub/.oxlintrc.json")
        self.git("commit", "-qm", "track plugin")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        (self.repo / "sub/b.js").write_text("function g(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js", "sub/b.js")
        self.git("commit", "-qm", "change functions")
        plugin.unlink()
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("f: cognitive 3", result.stdout)
        self.assertIn("g: cognitive 3", result.stdout)
        self.assertIn("[lint: error]", result.stdout)
        self.assertFalse(plugin.exists(), "an archive must not write through a live dependency link")
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_a_committed_plugin_does_not_let_eslintignore_hide_a_file(self):
        (self.repo / "rules.mjs").write_bytes(standalone_plugin())
        config = {"jsPlugins": ["./rules.mjs"], "rules": {"pbp/cognitive-complexity": ["error", {"max": 1}]}}
        (self.repo / ".oxlintrc.json").write_text(json.dumps(config))
        (self.repo / ".eslintignore").write_text("a.js\n")
        self.git("add", ".")
        self.git("commit", "-qm", "track plugin and ignore file")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", ".")
        self.git("commit", "-qm", "ignore the changed file")
        for revisions in [("HEAD^", "HEAD"), ("HEAD^",)]:
            with self.subTest(revisions=revisions):
                result = self.check(*revisions)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("f: cognitive 3", result.stdout)

    def test_committed_plugin_link_to_installed_target(self):
        plugin = self.make_linked_plugin()
        modules = plugin.parents[2]
        target = modules / "actual/pbp.mjs"
        target.parent.mkdir()
        content = standalone_plugin()
        target.write_bytes(content)
        linked = modules / "linked"
        linked.symlink_to("actual/", target_is_directory=True)
        plugin.symlink_to("../../linked/pbp.mjs")
        self.git("add", "-f", str(plugin.relative_to(self.repo)), str(linked.relative_to(self.repo)))
        self.git("commit", "-qm", "track link")
        (self.repo / "a.js").write_text("function f(a, b) { if (a) { if (b) return 1; } return 0; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("f: cognitive 3", result.stdout)
        self.assertIn("[lint: error]", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)
        linked.unlink()
        plugin.unlink()
        without_links = self.check("HEAD^", "HEAD")
        self.assertEqual(without_links.returncode, result.returncode, without_links.stdout + without_links.stderr)
        self.assertIn("f: cognitive 3", without_links.stdout)
        self.assertIn("[lint: error]", without_links.stdout)
        self.assertNotIn("INCOMPLETE", without_links.stdout)
        target.unlink()
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing installed plugin entrypoints", result.stdout)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)
        target.write_bytes(content)
        self.git("add", "-f", str(target.relative_to(self.repo)))
        self.git("commit", "-qm", "track link target")
        target.unlink()
        result = self.check("HEAD^^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("f: cognitive 3", result.stdout)
        self.assertIn("[lint: error]", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)
        self.assertFalse(target.exists())

    def test_committed_plugin_link_cannot_require_a_directory(self):
        plugin = self.make_linked_plugin()
        installed = plugin.with_name("actual.mjs")
        installed.write_bytes(standalone_plugin())
        (self.repo / "a.js").write_text("function f(a) { if (a) return 1; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        for suffix in ("/", "/."):
            with self.subTest(suffix=suffix):
                plugin.unlink(missing_ok=True)
                plugin.symlink_to(installed.name + suffix)
                self.git("add", "-f", str(plugin.relative_to(self.repo)))
                self.git("commit", "--amend", "--no-edit", "-q")
                result = self.check("HEAD^", "HEAD")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("requires a directory", result.stdout)
                self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)

    def assert_repaired_plugin_path_is_unmeasured(self, blocked: Path, reason: str):
        self.git("add", "-f", str(blocked.relative_to(self.repo)))
        self.git("commit", "-qm", "track malformed plugin path")
        (self.repo / "a.js").write_text("function f(a) { if (a) return 1; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        blocked.unlink()
        installed = blocked / "oxlint-rules/pbp.mjs"
        installed.parent.mkdir(parents=True)
        installed.write_bytes(standalone_plugin())
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(str(blocked.relative_to(self.repo)), result.stdout)
        self.assertIn(reason, result.stdout)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)

    def test_committed_plugin_file_as_directory_is_invalid(self):
        self.install_config()
        modules = self.repo / "skills/pedro-best-practices/node_modules"
        modules.unlink()
        modules.mkdir()
        blocked = modules / "@navhur"
        blocked.write_text("not a directory")
        self.assert_repaired_plugin_path_is_unmeasured(blocked, "not a directory")

    def test_committed_plugin_symlink_cycle_is_invalid(self):
        self.install_config()
        modules = self.repo / "skills/pedro-best-practices/node_modules"
        modules.unlink()
        modules.mkdir()
        blocked = modules / "@navhur"
        blocked.symlink_to(blocked.name)
        self.assert_repaired_plugin_path_is_unmeasured(blocked, "too many symlinks")

    def test_linked_package_retains_imports_outside_entrypoint_directory(self):
        self.install_config()
        modules = self.repo / "skills/pedro-best-practices/node_modules"
        modules.unlink()
        package = self.repo / "packages/rules"
        (package / "src").mkdir(parents=True)
        shared = package / "shared.mjs"
        content = standalone_plugin()
        shared.write_bytes(content)
        live = self.repo / "packages/live"
        live.mkdir()
        (live / "other.mjs").write_bytes(content)
        (package / "installed").symlink_to("../live", target_is_directory=True)
        with (self.repo / ".gitignore").open("a") as ignored:
            ignored.write("packages/live/\n")
        (package / "src/pbp.mjs").write_text('export {default} from "../shared.mjs";\n')
        link = modules / "@navhur/oxlint-rules"
        link.parent.mkdir(parents=True)
        link.symlink_to(os.path.relpath(package, link.parent), target_is_directory=True)
        config_path = self.repo / ".oxlintrc.json"
        config = json.loads(config_path.read_text())
        config["jsPlugins"][0]["specifier"] = "./" + str(link.relative_to(self.repo) / "src/pbp.mjs")
        config["jsPlugins"].append(
            {"name": "live", "specifier": "./" + str(link.relative_to(self.repo) / "installed/other.mjs")}
        )
        config["rules"]["live/cognitive-complexity"] = ["error", {"max": 1}]
        config_path.write_text(json.dumps(config))
        self.git("add", "-f", str(link.relative_to(self.repo)), "packages/rules", ".oxlintrc.json", ".gitignore")
        self.git("commit", "-qm", "track linked package")
        (self.repo / "a.js").write_text("function f(a) { if (a) return 1; }\n")
        self.git("add", "a.js")
        self.git("commit", "-qm", "change function")
        shared.unlink()
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("f: cognitive 1", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)
        self.assertFalse(shared.exists())
        (live / "other.mjs").unlink()
        result = self.check("HEAD^", "HEAD")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing installed plugin entrypoints", result.stdout)
        self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)

    def uninstalled_skill(self):
        scripts = self.repo / "skill/scripts"
        shutil.copytree(self.skill / "scripts", scripts, ignore=shutil.ignore_patterns("__pycache__"))
        (self.repo / "node_modules").symlink_to(self.skill / "node_modules", target_is_directory=True)
        with (self.repo / ".gitignore").open("a") as ignored:
            ignored.write("skill/\nnode_modules\n")
        return scripts

    def test_repository_plugin_does_not_require_the_fallback_plugin(self):
        self.install_config()
        scripts = self.uninstalled_skill()
        (self.repo / "a.js").write_text("function f(a) { if (a) return 1; }\n")
        result = self.check(scripts=scripts)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("f: cognitive 1", result.stdout)
        self.assertNotIn("INCOMPLETE", result.stdout)

    def test_repository_oxlint_without_fallback_plugin_reports_incomplete_coverage(self):
        scripts = self.uninstalled_skill()
        (self.repo / "a.js").write_text("function f(a) { if (a) return 1; }\n")
        for measure, expected in ((self.report, 0), (self.check, 1)):
            with self.subTest(mode=measure.__name__):
                result = measure(scripts=scripts)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                self.assertIn("no fallback @navhur/oxlint-rules plugin", result.stdout)
                self.assertIn("INCOMPLETE: 1 changed file(s) not measured (a.js)", result.stdout)

    def test_a_file_oxlint_cannot_parse_is_listed_but_passes_the_check(self):
        (self.repo / "a.js").write_text("function f( {\n")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("UNPARSED: 1 changed file(s) do not parse (a.js);", result.stdout)
        self.assertIn("oxlint could not parse a.js", result.stdout)

    def test_a_file_that_is_not_utf8_is_listed_and_the_others_are_scored(self):
        (self.repo / "a.js").write_bytes(b"// caf\xe9\nfunction f() { return 1; }\n")
        (self.repo / "b.js").write_text("function g(a) { if (a) return 1; return 0; }\n")
        self.git("add", ".")
        for revisions in [("HEAD",), ("HEAD~1", "HEAD")]:
            if len(revisions) == 2:
                self.git("commit", "-qm", "latin-1")
            with self.subTest(revisions=revisions):
                result = self.check(*revisions)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("UNPARSED: 1 changed file(s) do not parse (a.js)", result.stdout)
                self.assertIn("g: cognitive 1", result.stdout)

    def test_a_valid_file_without_functions_passes_the_check(self):
        (self.repo / "a.js").write_text("export const value = 1;\n")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("INCOMPLETE", result.stdout)
