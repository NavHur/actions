#!/usr/bin/env python3
"""Score every changed function against Pedro's complexity limits.

Usage: measure_complexity.py BASE [HEAD] [--all | --over-only] [--repo DIR]
                             [--cognitive-limit N] [--cyclomatic-limit N] [--check]

  BASE         base revision; the diff starts at merge-base(BASE, HEAD).
               EMPTY measures every tracked file (whole-repository scope).
  HEAD         revision to measure. Omit it to measure the working tree,
               including uncommitted and untracked files.
  --all        list every function in the changed files, not only changed ones.
  --over-only  list only functions over a limit (summary counts still print).
  --repo       repository or worktree to measure (default: current directory).
  --cognitive-limit, --cyclomatic-limit
               a stricter limit the repository documents (AGENTS.md, a custom
               check script). A value looser than Pedro's limit is ignored.
  --check      exit 1 when a changed function is over a limit or a file is
               unmeasured (CI): an analyzer is missing, fails, or leaves it
               out, or the repository's lint fails after scoring. A
               file that does not parse is listed, not failed: the
               repository's compiler or linter owns syntax.

Limits: Pedro's depend on the GitHub owner in origin's URL. NavHur
repositories: cognitive above 6 and cyclomatic above 18 are over; every other
repository: cognitive above 8 and cyclomatic above 16. Equal passes. The
stricter of Pedro's limit and the repository's wins.

Languages and how each is measured:
- JS, TS, Svelte, Vue, Astro: this skill's oxlint (else the repository's) with
  classic `complexity` and `@navhur/oxlint-rules`' `pbp/cognitive-complexity`
  (PBP_OXLINT_PLUGIN; else the package in this skill's node_modules; else
  `oxlint-rules/pbp.mjs` two levels above the skill). No .oxlintrc.json changes
  a score. A second pass, by the repository's oxlint with the complexity rules
  of the file's .oxlintrc.json, tags each excess `[lint: error]`,
  `[lint: warning]`, or `[lint passes]`, and reports functions the repository's
  stricter max catches. Files its `ignorePatterns` skip are tagged
  `[not lint-checked]`. A committed plugin path is read from the measured
  revision; a package name loads from disk. Only a config with a complexity
  rule loads jsPlugins (string ones, and named ones such a rule uses): those in
  node_modules must be installed, and any plugin needs all submodules.
  Otherwise, or on missing entrypoints or plugin load failures, the group's
  scored files are unmeasured and fail --check, as with other oxlint errors.
- Python (`.py`, `.pyw`, or no suffix and a Python shebang), PHP, Rust: NavHur/actions' pbp-complexity (PBP_COMPLEXITY, PATH, or
  an actions checkout's target/release); GDScript: godot-guard's `complexity --json`
  (0.6+; PBP_GODOT_GUARD, the repository's .venv, or PATH). See the NavHur/actions
  README for installation.
  Tagged `[not lint-checked]`. Python limits in ruff/flake8
  (`max-complexity`) or complexipy (`max-complexity-allowed`) config count as
  repository limits.
  In a Godot repository with a `.godot-guard.yml`, godot-guard 0.2+
  (PBP_GODOT_GUARD, the repository's .venv, or PATH) reports its limits,
  which count too, and its verdict on each GDScript function it checks.
Files marked `complexity-exempt` are listed under `Exempt by` and skipped;
lint-disable comments, `ignorePatterns` and rules set to `off` hide nothing.
Git reads .gitattributes from HEAD (Git 2.40+) or the working tree if omitted.
Local .git/info/attributes overrides rules and core.attributesFile supplies defaults.
The script never edits the repository: files are copied (or extracted from
HEAD) into a temporary tree. Exit status is 0 when the run completes, or 1 under --check as above (INCOMPLETE names
the unmeasured files). Any other nonzero exit means the tool itself failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import godot_guard
from measure_js import measure_js
from measured_function import (LINT_UNCHECKED, Analysis, FileOutcome, Function, Measurement, Outcome, pedro_limits,
                               read_outcomes, unmeasured_outcomes)
from revision import (LANGUAGES, EXEMPT_ATTRIBUTE, FileChanges, changed_files, diff_changes, exempt_files, git,
                      github_owner, language_of, materialize, read_file, run)

SKILL_DIR = Path(__file__).resolve().parent.parent


# Python, GDScript, PHP, Rust: Rust analyzers

ACTIONS_BUILD = SKILL_DIR.parent.parent / "target" / "release" / "pbp-complexity"
LANGUAGE_NAMES = {"python": "Python", "gdscript": "GDScript", "php": "PHP", "rust": "Rust"}
INSTALL = ("see NavHur/actions README to build pbp-complexity or install the pinned analyzers, "
           "or run `bin/sync --apply` on a machine set up by fleet")


def pbp_complexity() -> str | None:
    """PBP_COMPLEXITY, then PATH, then a release build in the actions checkout."""
    paths = [os.environ.get("PBP_COMPLEXITY", ""), shutil.which("pbp-complexity") or "", str(ACTIONS_BUILD)]
    return next((p for p in paths if p and os.access(p, os.X_OK)), None)


def analyzer(language: str, root: Path) -> tuple[list[str] | None, str]:
    """The command that scores `language` files, or None and what is missing."""
    if language == "gdscript":
        binary = godot_guard.scorer(root)
        missing = f"no godot-guard with `complexity --json` (0.6+; PBP_GODOT_GUARD, {root / '.venv/bin/godot-guard'}, PATH)"
        return ([binary, "complexity", "--json"] if binary else None), missing
    binary = pbp_complexity()
    return ([binary, language] if binary else None), f"no pbp-complexity (PBP_COMPLEXITY, PATH, {ACTIONS_BUILD})"


def repo_python_limits(root: Path, head: str | None) -> tuple[dict[str, int], list[str]]:
    """Complexity maxes a Python repository configures for ruff, flake8, or complexipy."""
    limits, notes = {}, []
    patterns = {"cyclomatic": r"^\s*max-complexity\s*=\s*(\d+)", "cognitive": r"^\s*max-complexity-allowed\s*=\s*(\d+)"}
    for name in ("pyproject.toml", "ruff.toml", ".ruff.toml", "setup.cfg", ".flake8", "tox.ini"):
        text = read_file(root, head, name)
        record_python_limits(name, text or "", patterns, limits, notes)
    return limits, notes


def record_python_limits(name: str, text: str, patterns: dict[str, str], limits: dict[str, int],
                         notes: list[str]) -> None:
    for metric, pattern in patterns.items():
        match = re.search(pattern, text, re.M)
        if match and int(match.group(1)) < limits.get(metric, 10**6):
            limits[metric] = int(match.group(1))
            notes.append(f"{name}: repository {metric} max {match.group(1)}")


def measure_external(language: str, root: Path, head: str | None, files: list[str], tree: Path,
                     analyzers: list[str]) -> Analysis:
    command, missing = analyzer(language, root)
    if command is None:
        return Analysis(unmeasured_outcomes(files, f"{LANGUAGE_NAMES[language]}: {missing} ({INSTALL})"))
    materialize(root, head, files, tree)
    result = run([*command, *[str(tree / f) for f in files]], tree)
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        return Analysis(unmeasured_outcomes(files, f"{language}: analyzer failed ({result.stderr.strip()[:300]})"))
    analyzers.append(f"Analyzer: {language} -> {len(files)} file(s) with {command[0]}")
    return external_analysis(report, tree)


def external_analysis(report: dict, tree: Path) -> Analysis:
    analysis = Analysis([])
    for absolute, value in report.items():
        path = str(Path(absolute).relative_to(tree))
        if isinstance(value, dict):
            analysis.outcomes.append(
                FileOutcome(path, Outcome.UNPARSED, f"{path}: does not parse ({value.get('error')})"))
            continue
        functions = [Function(path, item["name"], item["line"], item["end_line"], item["cognitive"],
                              item["cyclomatic"]) for item in value]
        analysis.functions += functions
        analysis.outcomes += read_outcomes([path], functions)
    return analysis


# Report


def effective_limits(stricter: dict[str, int | None], pedro: dict[str, int], root: Path, head: str | None, has_python: bool,
                     notes: list[str], guard: godot_guard.Verdicts | None = None) -> dict[str, dict[str, int]]:
    """Limits per language: Pedro's, tightened by the stricter limits a caller asks for and repository config."""
    base = flag_limits(stricter, pedro, notes)
    limits = {language: dict(base) for language in LANGUAGES}
    if has_python:
        repo, repo_notes = repo_python_limits(root, head)
        notes += repo_notes
        for metric, value in repo.items():
            limits["python"][metric] = min(limits["python"][metric], value)
    tighten_for_guard(limits["gdscript"], guard, notes)
    return limits


def flag_limits(stricter: dict[str, int | None], pedro: dict[str, int], notes: list[str]) -> dict[str, int]:
    base = dict(pedro)
    for metric in base:
        value = stricter.get(metric)
        if value is None:
            continue
        if value < base[metric]:
            base[metric] = value
            notes.append(f"--{metric}-limit {value}: stricter than Pedro's {pedro[metric]}; applied")
        else:
            notes.append(f"--{metric}-limit {value} is looser than Pedro's {pedro[metric]}; ignored")
    return base


GUARD_RULES = {"cognitive": "cognitive-complexity", "cyclomatic": "cyclomatic-complexity"}


def tighten_for_guard(limits: dict[str, int], guard: godot_guard.Verdicts | None, notes: list[str]) -> None:
    if guard is None:
        return
    for metric in GUARD_RULES:
        limits[metric] = min(limits[metric], guard.limits[metric])
    notes.append(f"{godot_guard.CONFIG}: repository cognitive max {guard.limits['cognitive']}, "
                 f"cyclomatic max {guard.limits['cyclomatic']}; GDScript tagged by {guard.binary} check")
    for rule in GUARD_RULES.values():
        if guard.severity(rule) != "error":
            notes.append(f"{godot_guard.CONFIG}: `{rule}` is {guard.levels.get(rule)}; lint does not fail it")


def guard_lint(function: Function, guard: godot_guard.Verdicts) -> dict[str, tuple[str, int | None]]:
    """The metrics godot-guard reports at the function's first line, where it puts every complexity problem.

    A stale baseline entry for a function now within the limit is a baseline problem, not an excess.
    """
    flagged = {}
    for metric, rule in GUARD_RULES.items():
        severity, score = guard.at(rule, function.path, function.line), function.score(metric)
        if severity and score is not None and score > guard.limits[metric]:
            flagged[metric] = (severity, guard.limits[metric])
    return flagged


def tag_with_guard(functions: list[Function], guard: godot_guard.Verdicts | None) -> None:
    """Functions in files godot-guard checked; the rest (excluded, hidden, outside its paths) stay untagged."""
    if guard is None:
        return
    for function in functions:
        if function.path in guard.files:
            function.lint = guard_lint(function, guard)


def print_result(found: Measurement) -> None:
    """Print the summary line, the files without scores, and each changed function over a limit."""
    changed, by_language = found.changed, found.by_language
    over = [f for f in changed if f.over()]
    tags = [f.lint_tag() for f in over]
    failing = sum(tag.startswith(" [lint:") for tag in tags)
    passing = tags.count(" [lint passes]")
    unchecked = tags.count(f" {LINT_UNCHECKED}")
    counts = ", ".join(f"{len(group)} {language}" for language, group in sorted(by_language.items()))
    print(f"Result: {len(over)} function{'s' if len(over) != 1 else ''} over threshold among {len(changed)} "
          f"changed functions in {sum(map(len, by_language.values()))} changed source files ({counts}): "
          f"{failing} fail the repository's lint, {passing} pass it, {unchecked} not lint-checked.")
    for line in found.outcome_lines():
        print(line)
    for function in over:
        print(f"  {function.path}:{function.line} {function.name}: {'; '.join(function.over())}{function.lint_tag()}")


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base")
    parser.add_argument("head", nargs="?")
    listing = parser.add_mutually_exclusive_group()
    listing.add_argument("--all", action="store_true", help="list unchanged functions in changed files too")
    listing.add_argument("--over-only", action="store_true", help="list only functions over a limit")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--cognitive-limit", type=int)
    parser.add_argument("--cyclomatic-limit", type=int)
    parser.add_argument("--check", action="store_true",
                        help="exit 1 when a changed function is over a limit or a file is unmeasured "
                             "(analyzer missing, failed, left it out, or repository lint failed after scoring)")
    return parser.parse_args()


def measure(root: Path, merge_base: str, head: str | None, files: list[str], stricter: dict[str, int | None],
            pedro: dict[str, int]) -> Measurement:
    """Score `files` between merge_base and head; `stricter` maps a metric to a limit tighter than Pedro's, or None."""
    by_language = group_languages(files)
    found = Measurement(by_language)
    guard = godot_guard.check(root, head, by_language.get("gdscript", []), found.config_notes)
    limits = effective_limits(stricter, pedro, root, head, "python" in by_language, found.config_notes, guard)
    if not files:
        return found
    file_changes = diff_changes(root, merge_base, head, files)
    measure_languages(root, head, by_language, limits, found, pedro)
    if guard is None and read_file(root, head, godot_guard.CONFIG) is not None:
        found.unmeasure_scored(by_language.get("gdscript", []), godot_guard.UNREAD)
    tag_with_guard(found.functions, guard)
    found.changed = [f for f in found.functions if is_changed(f, file_changes)]
    return found


def main() -> int:
    args = arguments()
    root = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").strip())
    merge_base = comparison_base(root, args.base, args.head)
    files = changed_files(root, merge_base, args.head)
    exempt = exempt_files(root, files, args.head)
    excluded = set(exempt)
    files = [f for f in files if f not in excluded]
    owner = github_owner(root)
    pedro = pedro_limits(owner)
    print_header(root, args, merge_base, pedro, owner)
    if exempt:
        print(f"Exempt by .gitattributes {EXEMPT_ATTRIBUTE}: {', '.join(exempt)}")
    stricter = {"cognitive": args.cognitive_limit, "cyclomatic": args.cyclomatic_limit}
    found = measure(root, merge_base, args.head, files, stricter, pedro)
    return report_measurement(args, found, files)


def report_measurement(args: argparse.Namespace, found: Measurement, files: list[str]) -> int:
    for line in found.analyzers:
        print(line)
    if not files:
        print("No changed source files.\nResult: 0 functions over threshold (nothing to measure).")
        return 0
    shown, unchanged = selected_functions(args, found.functions, found.changed)
    print_functions(shown, unchanged)
    print_notes(found.notes)
    print("\n'-' cognitive: score 0, or counted inside the enclosing function (nested functions).")
    print_result(found)
    return 1 if args.check and found.fails() else 0


def comparison_base(root: Path, base: str, head: str | None) -> str:
    if base == "EMPTY":
        return git(root, "hash-object", "-t", "tree", "/dev/null").strip()
    return git(root, "merge-base", base, head or "HEAD").strip()


def group_languages(files: list[str]) -> dict[str, list[str]]:
    by_language: dict[str, list[str]] = {}
    for path in files:
        # changed_files keeps a file without a known suffix only for its Python shebang.
        by_language.setdefault(language_of(path) or "python", []).append(path)
    return by_language


def print_header(root: Path, args: argparse.Namespace, merge_base: str, pedro: dict[str, int],
                 owner: str | None) -> None:
    print(f"Complexity of {root} {args.base}..{args.head or 'working tree'} (merge-base {merge_base[:10]})")
    print(f"Pedro's limits for {owner or 'a repository without a GitHub origin'}: cognitive > {pedro['cognitive']}, "
          f"cyclomatic > {pedro['cyclomatic']} (equal passes; a stricter repository limit wins)")


def print_notes(notes: list[str]) -> None:
    if notes:
        print("\nCoverage notes:")
        for note in notes:
            print(f"  {note}")


def measure_languages(root: Path, head: str | None, by_language: dict[str, list[str]],
                      limits: dict[str, dict[str, int]], into: Measurement,
                      pedro: dict[str, int]) -> None:
    with tempfile.TemporaryDirectory(prefix="measure-complexity-") as tmp:
        tree = Path(tmp)
        for language, group in sorted(by_language.items()):
            if language == "js":
                analysis = measure_js(root, head, group, tree, into.config_notes, pedro)
            else:
                analysis = measure_external(language, root, head, group, tree, into.analyzers)
            for function in analysis.functions:
                function.limits = dict(limits[language])
            into.add(group, analysis)


def is_changed(function: Function, file_changes: dict[str, FileChanges]) -> bool:
    # Head coordinates cannot distinguish a deleted tail from a deleted neighbour.
    return file_changes[function.path].adds_to(function.line, function.end_line)


def selected_functions(args: argparse.Namespace, functions: list[Function],
                       changed_functions: list[Function]) -> tuple[list[Function], set[int]]:
    """The functions the flags ask to list, and the `id`s of those among them that are not changed."""
    if args.all:
        changed_ids = {id(f) for f in changed_functions}
        return functions, {id(f) for f in functions} - changed_ids
    if args.over_only:
        return [f for f in changed_functions if f.over()], set()
    return changed_functions, set()


def print_functions(shown: list[Function], unchanged: set[int]) -> None:
    trivial, listed = [], []
    for function in shown:
        (trivial if is_trivial(function) else listed).append(function)
    print_rows(listed, unchanged)
    if not listed:
        print("(no functions to list)")
    if trivial:
        print(f"({len(trivial)} trivial functions with cyclomatic 1 and cognitive 0 not listed)")


def is_trivial(function: Function) -> bool:
    return (function.cyclomatic or 0) <= 1 and not function.cognitive and not function.over()


def print_rows(listed: list[Function], unchanged: set[int]) -> None:
    print()
    current = None
    for function in sorted(listed, key=lambda f: (f.path, f.line)):
        if function.path != current:
            current = function.path
            print(current)
        print_function(function, id(function) in unchanged)


def print_function(function: Function, unchanged: bool) -> None:
    cognitive = "-" if function.cognitive is None else str(function.cognitive)
    cyclomatic = "-" if function.cyclomatic is None else str(function.cyclomatic)
    flag = "  OVER: " + "; ".join(function.over()) + function.lint_tag() if function.over() else ""
    mark = " (unchanged)" if unchanged else ""
    print(f"  L{function.line}-{function.end_line} {function.name}{mark}: "
          f"cognitive {cognitive}, cyclomatic {cyclomatic}{flag}")


if __name__ == "__main__":
    sys.exit(main())
