"""Read oxlint's JSON diagnostics: function scores, repository lint verdicts, and files left unmeasured."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple, NoReturn

from js_plugin_paths import GroupUnmeasurable, PluginPathError, plain_report
from measured_function import FileOutcome, Function, Outcome
from revision import run

SCORE = re.compile(r"[Cc]omplexity (?:of |from )?(\d+)")
MAXIMUM = re.compile(r"(?:Maximum allowed is|limit of|to the) (\d+)")
# To the last backtick: a computed method's name can hold backticks, and text that reads like a score.
NAME = re.compile(r"`(.*)`", re.DOTALL)
# Disable directives in comment openers only: elsewhere a rewrite changes code, such as a plugin's import path.
# A str pattern, as oxlint also skips Unicode spaces that a bytes `\s` does not match.
DISABLE_DIRECTIVE = re.compile(r"((?://|/\*|<!--|-->)\s*(?:eslint|oxlint))-disable")
# What can stand between a method's or property's name and its function: `]` of a computed key, `?` of an optional
# method, `:` of a property, whitespace and comments.
NAME_GAP = re.compile(rb"(?:\s|/\*(?:[^*]|\*(?!/))*\*/|//[^\n]*\n|[\]?:])*")
CYCLOMATIC_RULES = ("complexity", "eslint/complexity")
SEVERITY_RANK = {"warning": 1, "error": 2}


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


def expose_disabled_code(files: list[Path]) -> None:
    """Break the disable comments in `files`, scratch copies, so oxlint reports the functions they hide."""
    for path in files:
        text = as_text(path.read_bytes())
        if DISABLE_DIRECTIVE.search(text):
            rewritten = DISABLE_DIRECTIVE.sub(r"\1_disable", text)  # the same length: no position moves
            replace_file(path, rewritten.encode(errors="surrogateescape"))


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


class Finding(NamedTuple):
    """What one complexity diagnostic says about the code at `offset`."""
    path: str
    offset: int
    length: int
    metric: str
    line: int
    name: str
    text: str  # the message without the name, which the measured code chooses
    severity: str

    @property
    def end(self) -> int:
        return self.offset + self.length

    @property
    def maximum(self) -> int | None:
        stated = MAXIMUM.search(self.text)
        return int(stated.group(1)) if stated else None


def findings(diagnostics: list[dict], tree: Path, files: Iterable[str]) -> list[Finding]:
    """The complexity diagnostics, in source order: oxlint lints files on parallel threads.

    Each must name one of `files`, those oxlint was given.
    """
    given = set(files)
    return sorted(read_finding(diagnostic, metric, tree, given) for diagnostic in diagnostics
                  if (metric := diagnostic_metric(diagnostic.get("code", ""))))


def read_finding(diagnostic: dict, metric: str, tree: Path, given: set[str]) -> Finding:
    path = tree_path(diagnostic.get("filename", ""), tree)
    if path not in given:
        raise GroupUnmeasurable(f"oxlint reported a score in {path}, not given to it")
    message, labels = diagnostic["message"], diagnostic.get("labels")
    if not labels:
        raise GroupUnmeasurable(f"oxlint gave no position in {path} for: {message}")
    span, name = labels[0]["span"], NAME.search(message)
    return Finding(path, span["offset"], span["length"], metric, span["line"], name.group(1) if name else "<anonymous>",
                   NAME.sub("", message), diagnostic.get("severity", ""))


def collect(diagnostics: list[dict], tree: Path, files: Iterable[str]) -> list[Function]:
    """The scored functions, in source order."""
    functions: dict[tuple[str, int, int], Function] = {}
    for finding in findings(diagnostics, tree, files):
        score = SCORE.search(finding.text)
        if score is None:
            raise GroupUnmeasurable(f"no {finding.metric} score in oxlint's report on {finding.path}: {finding.text}")
        key = (finding.path, finding.offset, finding.length)
        if key not in functions:
            body = (tree / finding.path).read_bytes()[finding.offset:finding.end]
            functions[key] = Function(finding.path, finding.name, finding.line, finding.line + body.count(b"\n"),
                                      offset=finding.offset, end_offset=finding.end)
        setattr(functions[key], finding.metric, int(score.group(1)))
    return list(functions.values())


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


def tag_with_oxlint(functions: list[Function], oxlint: Path, config: Path, tree: Path) -> dict[str, list[str]]:
    """Tag each function with the repository's own verdict; return the messages of the files its lint failed on.

    Those files' functions stay untagged: they keep their scores, but a stricter repository limit on them is unknown.
    A file the repository ignores has no such limit, so its functions stay untagged too.
    """
    if turns_on_cyclomatic(json.loads(config.read_text())) and not reports_cyclomatic(oxlint, config.parent):
        raise GroupUnmeasurable(f"{oxlint} ignores the `complexity` rule the config turns on; upgrade oxlint")
    scored = sorted({function.path for function in functions})
    paths = [tree / path for path in scored]
    report = run_oxlint(oxlint, config, paths)
    failed = failures(report.diagnostics, tree, scored)
    ignored = {str(path.relative_to(tree)) for path in ignored_files(oxlint, config, paths, report.files_read)}
    verdicts = [(judged_function(finding, functions, tree), finding)
                for finding in findings(report.diagnostics, tree, scored)]
    apply_verdicts([f for f in functions if f.path not in failed and f.path not in ignored], verdicts)
    return failed


def is_off(value: object) -> bool:
    level = value[0] if isinstance(value, list) and value else value
    return level in ("off", 0, "allow")


def turns_on_cyclomatic(config: dict) -> bool:
    scopes = (config, *config["overrides"])
    return any(not is_off(scope["rules"].get(name, "off")) for scope in scopes for name in CYCLOMATIC_RULES)


def reports_cyclomatic(oxlint: Path, directory: Path) -> bool:
    """Whether `oxlint` has the `complexity` rule: one too old for it drops the rule without an error.

    Asked by linting a probe, as `number_of_rules` leaves out rules that only overrides turn on in some versions.
    """
    with tempfile.TemporaryDirectory(dir=directory) as scratch:
        probe, config = Path(scratch, "probe.js"), Path(scratch, "probe.oxlintrc.json")
        probe.write_text("function probe() {}\n")
        config.write_text(json.dumps({"rules": {"complexity": ["warn", {"max": 0}]}}))
        diagnostics = run_oxlint(oxlint, config, [probe]).diagnostics
    return any(diagnostic_metric(d.get("code", "")) == "cyclomatic" for d in diagnostics)


def apply_verdicts(checked: list[Function], verdicts: list[tuple[Function, Finding]]) -> None:
    """Tag the `checked` functions: one that lint did not report passes it."""
    for function in checked:
        function.lint = {}
    for function, finding in verdicts:
        if function.lint is not None:
            verdict = (finding.severity, finding.maximum)
            function.lint[finding.metric] = stricter_verdict(function.lint.get(finding.metric, verdict), verdict)


def stricter_verdict(first: tuple[str, int | None], second: tuple[str, int | None]) -> tuple[str, int | None]:
    """The stronger severity and the lowest stated maximum of two rules' verdicts on one metric."""
    severity = max(first[0], second[0], key=lambda level: SEVERITY_RANK.get(level, 0))
    return severity, min((maximum for _, maximum in (first, second) if maximum is not None), default=None)


def judged_function(finding: Finding, functions: list[Function], tree: Path) -> Function:
    """The function a repository rule reported. The rule may report only its name or arrow, as sonarjs does.

    It need not have a score of the rule's metric: pbp counts a nested function's cognitive score in its parent.
    """
    in_file = [f for f in functions if f.path == finding.path]
    exact = [f for f in in_file if (f.offset, f.end_offset) == (finding.offset, finding.end)]
    candidates = exact or named_function(finding, in_file, tree) or functions_around(finding, in_file)
    if not candidates:
        raise GroupUnmeasurable(f"its {finding.metric} rule reported {finding.path}:{finding.line}, "
                                "where no function was scored")
    return min(candidates, key=lambda f: f.end_offset - f.offset)


def functions_around(finding: Finding, in_file: list[Function]) -> list[Function]:
    return [f for f in in_file if f.offset <= finding.offset and finding.end <= f.end_offset]


def named_function(finding: Finding, in_file: list[Function], tree: Path) -> list[Function]:
    """The method or property function whose name was reported: its own span starts after the name."""
    source = (tree / finding.path).read_bytes()
    gap = NAME_GAP.match(source, finding.end).group()
    start = finding.end + len(gap)
    # On a later line, only parameters or a property's value belong to the name; other code is the next statement.
    if b"\n" in gap and b":" not in gap and not source.startswith((b"(", b"<"), start):
        return []
    return [f for f in in_file if f.offset == start]
