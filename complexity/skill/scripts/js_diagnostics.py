"""Read oxlint's JSON diagnostics: function scores, repository lint verdicts, and files left unmeasured."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple, NoReturn

from js_plugin_paths import GroupUnmeasurable, PluginPathError, plain_report
from measured_function import FileOutcome, Function, Outcome, unmeasured_outcomes
from revision import run

SCORE = re.compile(r"[Cc]omplexity (?:of |from )?(\d+)")
MAXIMUM = re.compile(r"(?:Maximum allowed is|limit of|to the) (\d+)")
NAME = re.compile(r"`([^`]*)`")
# Disable directives in comment openers only: elsewhere a rewrite changes code, such as a plugin's import path.
# A str pattern, as oxlint also skips Unicode spaces that a bytes `\s` does not match.
DISABLE_DIRECTIVE = re.compile(r"((?://|/\*|<!--|-->)\s*(?:eslint|oxlint))-disable")


def report_oxlint_failure(result: subprocess.CompletedProcess) -> NoReturn:
    output = plain_report(result.stdout + result.stderr)
    if "Failed to load JS plugin:" in output:
        raise PluginPathError(output.strip()) from None
    if "Failed to setup JS plugin options:" in output:
        raise GroupUnmeasurable(output.strip()) from None
    raise GroupUnmeasurable(f"oxlint did not return JSON (exit {result.returncode}): {output.strip()[:600]}") from None


class Report(NamedTuple):
    diagnostics: list[dict]
    files_read: int  # counts unparsable files, not ignored or minified ones


def run_oxlint(oxlint: Path, config: Path, files: list[Path]) -> Report:
    # From the materialized tree: oxlint 1.64 panics on files outside its working directory
    # when the config has ignorePatterns.
    result = run([str(oxlint), "-c", str(config), "--format", "json", *map(str, files)], config.parent)
    try:
        output = json.loads(result.stdout[result.stdout.find("{"):])
        report = Report(output["diagnostics"], output["number_of_files"])
    except (json.JSONDecodeError, KeyError):
        report_oxlint_failure(result)
    # oxlint names files relative to its working directory, the config's directory, which is
    # not the tree root when the config sits in a subdirectory (apps/web): make them absolute.
    for diagnostic in report.diagnostics:
        if diagnostic.get("filename"):
            diagnostic["filename"] = os.path.normpath(config.parent / diagnostic["filename"])
    return report


@contextmanager
def without_disable_comments(files: list[Path]) -> Iterator[None]:
    """Make oxlint report the functions that disable comments hide. `files` are the scratch copies, restored after."""
    originals: dict[Path, bytes] = {}
    for path in files:
        content = path.read_bytes()
        if DISABLE_DIRECTIVE.search(as_text(content)):
            originals[path] = content
    try:
        for path, content in originals.items():
            rewritten = DISABLE_DIRECTIVE.sub(r"\1_disable", as_text(content))  # the same length: no position moves
            replace_file(path, rewritten.encode(errors="surrogateescape"))
        yield
    finally:
        for path, content in originals.items():
            replace_file(path, content)


def as_text(content: bytes) -> str:
    return content.decode(errors="surrogateescape")  # bytes that are not UTF-8 survive the round trip


def replace_file(path: Path, content: bytes) -> None:
    path.unlink(missing_ok=True)  # a copy of a read-only file is read-only too
    path.write_bytes(content)


def ignored_files(oxlint: Path, config: Path, files: list[Path], files_read: int) -> list[Path]:
    """The `files` a run that read `files_read` of them left out. Oxlint only counts them, so rerun it on halves."""
    # Outside this range the halving never ends, and oxlint given no files lints its whole working directory.
    if not 0 <= files_read <= len(files):
        raise GroupUnmeasurable(f"oxlint reports reading {files_read} of {len(files)} file(s)")
    if files_read == len(files):
        return []
    if files_read == 0:
        return files
    middle = len(files) // 2
    first, second = files[:middle], files[middle:]
    first_read = run_oxlint(oxlint, config, first).files_read
    return (ignored_files(oxlint, config, first, first_read)
            + ignored_files(oxlint, config, second, files_read - first_read))


def collect(diagnostics: list[dict], tree: Path, files: Iterable[str]) -> dict[tuple[str, int, int], Function]:
    """The scored functions. Each score must name one of `files`, those oxlint was given."""
    given = set(files)
    functions: dict[tuple[str, int, int], Function] = {}
    for diagnostic in diagnostics:
        parsed = scored_span(diagnostic, tree, given)
        if parsed is None:
            continue
        path, span, score, name = parsed
        key = (path, span["offset"], span["length"])
        if key not in functions:
            body = (tree / path).read_bytes()[span["offset"]: span["offset"] + span["length"]]
            functions[key] = Function(path, name, span["line"],
                                      span["line"] + body.count(b"\n"))
        apply_diagnostic(functions[key], diagnostic, score)
    return functions


def scored_span(diagnostic: dict, tree: Path, given: set[str]) -> tuple[str, dict, re.Match[str], str] | None:
    message = diagnostic.get("message", "")
    score, name, labels = SCORE.search(message), NAME.search(message), diagnostic.get("labels") or []
    if not score or not labels:
        return None
    path = tree_path(diagnostic.get("filename", ""), tree)
    if path not in given:
        raise GroupUnmeasurable(f"oxlint reported a score in {path}, not given to it")
    return path, labels[0]["span"], score, name.group(1) if name else "<anonymous>"


def apply_diagnostic(function: Function, diagnostic: dict, score: re.Match[str]) -> None:
    code = diagnostic.get("code", "")
    metric = diagnostic_metric(code)
    if metric is None:
        return
    setattr(function, metric, int(score.group(1)))
    maximum = MAXIMUM.search(diagnostic.get("message", ""))
    function.lint = {**(function.lint or {}),
                     metric: (diagnostic.get("severity", ""), int(maximum.group(1)) if maximum else None)}


def diagnostic_metric(code: str) -> str | None:
    if "cognitive-complexity" in code:
        return "cognitive"
    if code.endswith("(complexity)"):
        return "cyclomatic"
    return None


def codeless_errors(diagnostics: list[dict]) -> list[dict]:
    """A codeless error means its file was not measured: a rule crashed on it, or oxlint cannot parse it."""
    return [d for d in diagnostics if d.get("severity") == "error" and not d.get("code")]


def failures(diagnostics: list[dict], tree: Path, files: Iterable[str]) -> dict[str, list[str]]:
    """The messages of each file's codeless errors, by path. Each must name one of `files`, those oxlint was given."""
    by_path: dict[str, set[str]] = {}
    for diagnostic in codeless_errors(diagnostics):
        by_path.setdefault(failed_path(diagnostic, tree), set()).add(diagnostic["message"])
    if unknown := sorted(by_path.keys() - set(files)):
        messages = sorted(set().union(*(by_path[path] for path in unknown)))
        raise GroupUnmeasurable(f"oxlint reported errors in {', '.join(unknown)}, not given to it: {'; '.join(messages)}")
    return {path: sorted(messages) for path, messages in sorted(by_path.items())}


def scoring_failure(path: str, messages: list[str], label: str) -> FileOutcome:
    crashes = [message for message in messages if message.startswith("Error running JS plugin")]
    if crashes:
        return FileOutcome(path, Outcome.UNMEASURED, f"{label}: a lint rule crashed on {path}: {'; '.join(crashes)}")
    return FileOutcome(path, Outcome.UNPARSED, f"{label}: oxlint could not parse {path}")


def failed_path(diagnostic: dict, tree: Path) -> str:
    # Not UTF-8: only the message names the file.
    unread = re.match("Failed to open file (.+) with error ", diagnostic["message"])
    if not unread and not diagnostic.get("filename"):
        raise GroupUnmeasurable(diagnostic["message"])
    return tree_path(unread.group(1) if unread else diagnostic["filename"], tree)


def tree_path(name: str, tree: Path) -> str:
    """`name` relative to the tree, which oxlint may name by its resolved path."""
    real = tree.resolve()
    return os.path.relpath(tree / name, real if name.startswith(str(real)) else tree)


def tag_with_oxlint(found: dict[tuple[str, int, int], Function], enforced: dict | None, oxlint: Path,
                    temp_config: Path, tree: Path, label: str) -> list[FileOutcome]:
    """Tag each function with the repository's own verdict; return the outcomes of files it could not be asked about.

    Their functions keep the scores they have, but a stricter repository limit on them is unknown. A file the
    repository ignores has no such limit: its functions stay untagged, and its scores stand.
    """
    for function in found.values():
        function.lint = None
    scored = sorted({f.path for f in found.values()})
    if enforced is None or not scored:
        return []
    temp_config.write_text(json.dumps(enforced, indent=2))
    try:
        paths = [tree / p for p in scored]
        report = run_oxlint(oxlint, temp_config, paths)
        failed = failures(report.diagnostics, tree, scored)
        real = collect(report.diagnostics, tree, scored)
        ignored = {str(p.relative_to(tree)) for p in ignored_files(oxlint, temp_config, paths, report.files_read)}
    except GroupUnmeasurable as error:
        return unmeasured_outcomes(scored, f"{label}: the repository's own lint failed after scoring: {error}")
    apply_verdicts(found, real, failed.keys() | ignored)
    return [FileOutcome(path, Outcome.UNMEASURED,
                        f"{label}: the repository's own lint failed on {path} after scoring: {'; '.join(messages)}")
            for path, messages in failed.items()]


def apply_verdicts(found: dict[tuple[str, int, int], Function], real: dict, unchecked: set[str]) -> None:
    """A file in `unchecked` stays untagged; elsewhere a function lint did not report passes it."""
    for key, function in found.items():
        if function.path not in unchecked:
            function.lint = real[key].lint if key in real else {}
