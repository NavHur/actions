"""Regression tests for the revision's Git attribute lookup."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from js_skill import SCRIPTS

sys.path.insert(0, str(SCRIPTS))

from revision import diff_changes, exempt_files, extract, file_hunks  # noqa: E402
from staged_names import stage_utf8_names  # noqa: E402

MEASURE = SCRIPTS / "measure_complexity.py"
MARKER = "app.py complexity-exempt\n"


class ExemptFiles(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)

    def test_large_mixed_language_path_list(self):
        # More than 3 MB of paths overall, beyond Linux's usual 2 MB argv limit.
        files = [
            f"{'nested-directory/' * 8}{i}.{suffix}" for suffix in ("py", "js", "rs", "php", "gd") for i in range(5000)
        ]
        self.assertEqual(exempt_files(self.repo, files), [])

    def test_only_set_and_true_values_are_exempt(self):
        (self.repo / ".gitattributes").write_text(
            "bare/** complexity-exempt\ntrue/** complexity-exempt=true\n"
            "false/** complexity-exempt=false\nunset/** -complexity-exempt\n"
        )
        files = ["bare/with\nnewline.py", "true/with spaces.js", "false/a.rs", "unset/b.php", "ordinary.gd"]
        self.assertEqual(exempt_files(self.repo, files), files[:2])

    def git(self, *args):
        command = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args]
        subprocess.run(command, cwd=self.repo, check=True, capture_output=True)

    def commit(self, path, text):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        self.git("add", path)
        self.git("commit", "-qm", f"add {path}")

    def test_an_uncommitted_marker_applies_to_the_working_tree_only(self):
        self.commit("app.py", "x = 1\n")
        (self.repo / ".gitattributes").write_text(MARKER)
        self.assertEqual(exempt_files(self.repo, ["app.py"], "HEAD"), [])
        self.assertEqual(exempt_files(self.repo, ["app.py"]), ["app.py"])

    def test_a_committed_marker_survives_its_removal_from_the_working_copy(self):
        self.commit(".gitattributes", MARKER)
        (self.repo / ".gitattributes").unlink()
        self.git("add", "-u")
        self.assertEqual(exempt_files(self.repo, ["app.py"]), [])
        self.assertEqual(exempt_files(self.repo, ["app.py"], "HEAD"), ["app.py"])

    def test_revision_respects_local_attribute_precedence(self):
        self.commit(".gitattributes", "fixture.py complexity-exempt\n")
        defaults = self.repo / "defaults"
        defaults.write_text(MARKER + "fixture.py -complexity-exempt\n")
        self.git("config", "core.attributesFile", str(defaults))
        files = ["app.py", "fixture.py", "extra.py"]
        self.assertEqual(exempt_files(self.repo, files, "HEAD"), ["app.py", "fixture.py"])

        info = self.repo / ".git/info/attributes"
        info.parent.mkdir(exist_ok=True)
        info.write_text("fixture.py -complexity-exempt\nextra.py complexity-exempt\n")
        self.assertEqual(exempt_files(self.repo, files, "HEAD"), ["app.py", "extra.py"])

    def test_a_nested_gitattributes_comes_from_the_revision(self):
        self.commit("sub/.gitattributes", MARKER)
        (self.repo / "sub/.gitattributes").write_text("other.py complexity-exempt\n")
        files = ["sub/app.py", "sub/other.py"]
        self.assertEqual(exempt_files(self.repo, files, "HEAD"), ["sub/app.py"])

    def test_a_git_without_source_fails_instead_of_reading_the_disk(self):
        (self.repo / ".gitattributes").write_text(MARKER)
        # Stands in for Git before 2.40, which rejects the option.
        shim = self.repo / "bin" / "git"
        shim.parent.mkdir()
        shim.write_text(
            f'#!/bin/sh\ncase "$*" in *--source*) echo "error: unknown option source" >&2; exit 129;; esac\n'
            f'exec {shutil.which("git")} "$@"\n'
        )
        shim.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{shim.parent}{os.pathsep}{os.environ['PATH']}"}):
            with self.assertRaisesRegex(SystemExit, "--source=HEAD.*unknown option"):
                exempt_files(self.repo, [], "HEAD")
            with self.assertRaisesRegex(SystemExit, "--source=HEAD.*unknown option"):
                exempt_files(self.repo, ["app.py"], "HEAD")

    def test_the_cli_scoring_a_revision_ignores_an_uncommitted_marker(self):
        self.commit("app.py", "def f():\n    return 1\n")
        (self.repo / ".gitattributes").write_text(MARKER)
        self.assertIn("1 changed source files", self.score("HEAD"))

    def test_the_cli_reads_markers_from_the_requested_commit(self):
        self.commit("app.py", "def f():\n    return 1\n")
        self.commit(".gitattributes", MARKER)
        self.assertIn("1 changed source files", self.score("HEAD~1"))
        self.assertIn("Exempt by .gitattributes complexity-exempt: app.py", self.score("HEAD"))

    def test_attributes_do_not_hide_a_changed_function(self):
        self.commit("app.py", "def f(a):\n    return 1\n")
        for attribute in ("export-ignore", "-diff", "binary"):
            with self.subTest(attribute=attribute):
                self.commit(".gitattributes", f"app.py {attribute}\n")
                self.commit("app.py", f"def f(a):\n    return a and '{attribute}'\n")
                self.assertIn("among 1 changed functions in 1 changed source files", self.score("HEAD", "HEAD~1"))
        (self.repo / "app.py").write_text("def f(a):\n    return a or 1\n")
        self.assertIn("among 1 changed functions in 1 changed source files", self.score(base="HEAD"))

    def test_a_changed_file_in_another_encoding_is_listed_as_unparsed(self):
        self.commit("app.py", "def f():\n    return 1\n")
        (self.repo / "app.py").write_bytes(b"# caf\xe9\ndef f():\n    return 2\n")
        self.assertIn("UNPARSED: 1 changed file(s) do not parse (app.py)", self.score(base="HEAD"))
        self.git("commit", "-qam", "latin-1")
        self.assertIn("UNPARSED: 1 changed file(s) do not parse (app.py)", self.score("HEAD", "HEAD~1"))

    def test_names_and_configuration_that_are_not_utf8_do_not_stop_the_check(self):
        self.commit("app.py", "def f():\n    return 1\n")
        (self.repo / "setup.cfg").write_bytes(b"# caf\xe9\n[flake8]\nmax-complexity = 1\n")
        (self.repo / "app.py").write_text("def f(a):\n    return a or 1\n")
        self.git("add", "-A")
        # Through the index, since macOS refuses to create a file whose name is not UTF-8.
        blob = subprocess.check_output(["git", "rev-parse", ":app.py"], cwd=self.repo, text=True).strip()
        self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{os.fsdecode(bytes([0xE9]))}.txt")
        self.git("commit", "-qm", "latin-1")
        report = self.score("HEAD", "HEAD~1")
        self.assertIn("setup.cfg: repository cyclomatic max 1", report)
        self.assertIn("app.py:1 f: cyclomatic 2 > 1", report)

    def test_lines_that_a_python_codec_moves_still_count_as_changed(self):
        source = "# coding: unicode_escape\n# " + "\\n" * 8 + "\ndef f(a):\n    return a\n"
        self.commit("app.py", source)
        self.commit("app.py", source.replace("return a", "return a or 1"))
        report = self.score("HEAD", "HEAD~1")
        self.assertIn("among 1 changed functions", report)

    def test_a_latin1_byte_on_the_encoding_line_is_read(self):
        # Python 3.12 and 3.13's detect_encoding rejects this line, which their compiler accepts.
        (self.repo / "app.py").write_bytes(b"# coding: latin-1 # caf\xe9\ndef f():\n    return 1\n")
        self.git("add", "app.py")
        self.git("commit", "-qm", "latin-1")
        self.assertIn("among 1 changed functions", self.score("HEAD"))

    def test_an_unknown_encoding_is_listed_as_unparsed(self):
        self.commit("app.py", "# coding: unknown_codec\ndef f():\n    return 1\n")
        report = self.score("HEAD")
        self.assertIn("UNPARSED: 1 changed file(s) do not parse (app.py)", report)
        self.assertIn("unknown encoding", report)

    def test_a_submodule_named_like_a_source_file_is_not_measured(self):
        module = self.repo / "three.py"
        module.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=module, check=True)
        for number in (1, 2):
            identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
            command = ["git", *identity, "commit", "-q", "--allow-empty", "-m", str(number)]
            subprocess.run(command, cwd=module, check=True)
            self.git("add", "three.py")
            self.git("commit", "-qm", f"three.py {number}")
        self.assertIn("No changed source files", self.score("HEAD", "HEAD~1"))
        self.assertIn("No changed source files", self.score("HEAD"))
        shutil.rmtree(module)
        self.git("rm", "-q", "--cached", "three.py")
        self.commit("three.py", "def f():\n    return 1\n")
        self.assertIn("among 1 changed functions in 1 changed source files", self.score("HEAD", "HEAD~1"))

    def test_a_working_tree_encoding_does_not_convert_the_measured_commit(self):
        self.commit("app.py", "def f():\n    return 1\n")
        self.commit("app.py", "def f():\n    return 2\n")
        attributes = self.repo / ".gitattributes"
        attributes.write_text("app.py text working-tree-encoding=UTF-16\n")
        self.assertIn("among 1 changed functions", self.score("HEAD", "HEAD~1"))
        self.git("add", ".gitattributes")
        self.git("commit", "-qm", "encoding")
        self.assertIn("among 1 changed functions", self.score("HEAD", "HEAD~2"))

    def test_line_endings_that_git_normalizes_do_not_change_a_converted_file(self):
        source = b"# coding: latin-1\n# caf\xe9\ndef f():\n    return 1\n"
        (self.repo / "sub").mkdir()
        (self.repo / "sub/app.py").write_bytes(source)
        self.git("add", "sub/app.py")
        self.git("commit", "-qm", "latin-1")
        # One real edit: Git does not list a file whose line endings alone differ.
        (self.repo / "sub/app.py").write_bytes(source.replace(b"return 1", b"return 2").replace(b"\n", b"\r\n"))
        for pattern in ("*.py", "sub/*.py"):
            with self.subTest(pattern=pattern):
                (self.repo / ".gitattributes").write_text(f"{pattern} text eol=lf\n")
                self.assertEqual(diff_changes(self.repo, "HEAD", None, ["sub/app.py"])["sub/app.py"].added, {4})

    def test_a_failed_diff_of_a_converted_file_names_that_file(self):
        self.commit("app.py", "# coding: latin-1\n")
        (self.repo / "app.py").write_bytes(b"# coding: latin-1\n# caf\xe9\n")
        with mock.patch("revision.DIFF_FLAGS", ["diff", "--no-such-option"]):
            with self.assertRaisesRegex(SystemExit, "git diff failed for app.py: "):
                file_hunks(self.repo, "HEAD", None, "app.py", "app.py")

    def test_staging_a_name_does_not_overwrite_another_files_copy(self):
        # The first name holds an unpaired surrogate, which is how a byte that is not UTF-8 reads.
        invalid, taken = "caf\udce9.py", "0~caf\ufffd.py"
        contents = {invalid: "first\n", taken: "second\n"}
        for path, text in contents.items():
            try:
                (self.repo / path).write_text(text)
            except OSError:
                self.skipTest("this file system refuses a name that is not UTF-8")
        names = stage_utf8_names(self.repo, list(contents))
        self.assertEqual({path: (self.repo / name).read_text() for name, path in names.items()}, contents)

    def test_staging_keeps_a_long_name_within_the_file_systems_limit(self):
        # Each byte that is not UTF-8 reads as a three-byte replacement character.
        long_name = "a" * 250 + "\udce9.py"
        long_directory = "\udce9" * 90 + "/b.py"
        self.assert_staged_apart({long_name: "first\n", long_directory: "second\n"})

    def test_staging_finds_a_free_name_when_every_prefixed_name_is_taken(self):
        invalid = "a" * 239 + "\udce9.py"
        decoded = "a" * 239 + "\ufffd.py"
        taken = {("0~" * count + decoded): f"{count}\n" for count in range(1, 6)}
        self.assertGreater(len(("0~" * 6 + decoded).encode()), 255)  # the next one is too long for a file
        self.assert_staged_apart({invalid: "first\n", **taken})

    def test_staging_a_cut_name_keeps_the_markers_before_its_suffix(self):
        for ending in (".min.js", ".d.ts"):
            with self.subTest(ending=ending):
                [name] = self.assert_staged_apart({"a" * 100 + "\udce9" * 60 + ending: "first\n"})
                self.assertTrue(name.endswith(ending), name)

    def test_staging_a_directory_steps_around_a_file_with_its_name(self):
        blocker = "\ufffd" * 85  # 255 bytes, which the 90-byte directory is cut to
        self.assert_staged_apart({blocker: "first\n", "\udce9" * 90 + "/b.py": "second\n"})

    def assert_staged_apart(self, contents):
        for path, text in contents.items():
            try:
                (self.repo / path).parent.mkdir(exist_ok=True)
                (self.repo / path).write_text(text)
            except OSError:
                self.skipTest("this file system refuses a name that is not UTF-8")
        names = stage_utf8_names(self.repo, list(contents))
        self.assertEqual({path: (self.repo / name).read_text() for name, path in names.items()}, contents)
        for name in names:
            name.encode()  # the scorers reject a name that is not UTF-8
            self.assertEqual(Path(name).suffix, Path(names[name]).suffix, name)
        return names

    def test_a_converted_file_diffs_in_a_read_only_repository(self):
        (self.repo / "app.py").write_bytes(b"# coding: latin-1\n# caf\xe9\n")
        self.git("add", "app.py")
        self.git("commit", "-qm", "latin-1")
        (self.repo / "app.py").write_bytes(b"# coding: latin-1\n# caf\xe9 au lait\n")
        objects = self.repo / ".git/objects"
        for directory in [objects, *(path for path in objects.rglob("*") if path.is_dir())]:
            self.addCleanup(directory.chmod, directory.stat().st_mode)
            directory.chmod(0o555)
        before = sorted(objects.rglob("*"))
        self.assertEqual(diff_changes(self.repo, "HEAD", None, ["app.py"])["app.py"].added, {2})
        self.assertEqual(sorted(objects.rglob("*")), before)

    def test_a_missing_object_fails_with_gits_reason(self):
        self.commit("app.py", "def f():\n    return 1\n")
        oid = subprocess.run(
            ["git", "rev-parse", "HEAD:app.py"], cwd=self.repo, capture_output=True, text=True, check=True
        ).stdout.strip()
        (self.repo / ".git/objects" / oid[:2] / oid[2:]).unlink()
        with self.assertRaisesRegex(SystemExit, f"cat-file --batch failed: {oid} missing"):
            extract(self.repo, "HEAD", ["app.py"], self.repo / "tree")

    def test_extraction_keeps_symlinks_and_executable_modes(self):
        self.commit("run.py", "x = 1\n")
        (self.repo / "run.py").chmod(0o755)
        (self.repo / "link.py").symlink_to("run.py")
        self.git("add", "run.py", "link.py")
        self.git("commit", "-qm", "modes")
        with tempfile.TemporaryDirectory() as tree:
            extract(self.repo, "HEAD", ["run.py", "link.py"], Path(tree))
            self.assertTrue(os.access(Path(tree) / "run.py", os.X_OK))
            self.assertEqual(os.readlink(Path(tree) / "link.py"), "run.py")

    def test_a_file_replaced_by_a_symlink_does_not_count_the_targets_functions(self):
        self.commit("app.py", "x = 1\n")
        self.commit("lib.py", "def g():\n    return 1\n")
        (self.repo / "app.py").unlink()
        (self.repo / "app.py").symlink_to("lib.py")
        (self.repo / "lib.py").write_text("def g():\n    return 1\n\n\ndef h():\n    return 2\n")
        expected = "among 1 changed functions in 1 changed source files"
        self.assertIn(expected, self.score(base="HEAD"))
        self.git("commit", "-qam", "link")
        self.assertIn(expected, self.score("HEAD", "HEAD~1"))

    def test_an_untracked_nested_repository_named_like_a_source_file_is_not_measured(self):
        self.commit("app.py", "x = 1\n")
        module = self.repo / "three.py"
        module.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=module, check=True)
        (module / "in.py").write_text("def f():\n    return 1\n")
        self.assertIn("No changed source files", self.score(base="HEAD"))

    def test_a_submodule_replaced_by_an_untracked_file_is_wholly_new(self):
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
        module = self.repo / "three.py"
        module.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=module, check=True)
        subprocess.run(["git", *identity, "commit", "-q", "--allow-empty", "-m", "1"], cwd=module, check=True)
        self.git("add", "three.py")
        self.git("commit", "-qm", "submodule")
        shutil.rmtree(module)
        self.git("rm", "-q", "--cached", "three.py")
        module.write_text("def f():\n    return 1\n")
        self.assertIn("among 1 changed functions in 1 changed source files", self.score(base="HEAD"))

    def score(self, head=None, base="EMPTY"):
        command = [sys.executable, str(MEASURE), base, *([head] if head else [])]
        result = subprocess.run(command, cwd=self.repo, capture_output=True, text=True, check=True)
        return result.stdout
