"""Read oxlint's JSON diagnostics: function scores, repository lint verdicts, and files left unmeasured."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

from js_plugin_paths import GroupUnmeasurable, PluginPathError, plain_report
from measured_function import Function, Measurement
from revision import run

SCORE = re.compile(r"[Cc]omplexity (?:of |from )?(\d+)")
MAXIMUM = re.compile(r"(?:Maximum allowed is|limit of|to the) (\d+)")
NAME = re.compile(r"`([^`]*)`")


def report_oxlint_failure(result: subprocess.CompletedProcess, config: Path) -> NoReturn:
    output = plain_report(result.stdout + result.stderr)
    if "Failed to load JS plugin:" in output:
        raise PluginPathError(output.strip()) from None
    if "Failed to setup JS plugin options:" in output:
        raise GroupUnmeasurable(output.strip()) from None
    sys.stderr.write(output)
    sys.exit(f"oxlint did not return JSON (exit {result.returncode}) for config {config}")


def run_oxlint(oxlint: Path, config: Path, files: list[Path]) -> list[dict]:
    # From the materialized tree: oxlint 1.64 panics on files outside its working directory
    # when the config has ignorePatterns.
    result = run([str(oxlint), "-c", str(config), "--format", "json", *map(str, files)], config.parent)
    try:
        diagnostics = json.loads(result.stdout[result.stdout.find("{"):])["diagnostics"]
    except (json.JSONDecodeError, KeyError):
        report_oxlint_failure(result, config)
    # oxlint names files relative to its working directory, the config's directory, which is
    # not the tree root when the config sits in a subdirectory (apps/web): make them absolute.
    for diagnostic in diagnostics:
        if diagnostic.get("filename"):
            diagnostic["filename"] = os.path.normpath(config.parent / diagnostic["filename"])
    return diagnostics


def collect(diagnostics: list[dict], tree: Path) -> dict[tuple[str, int, int], Function]:
    functions: dict[tuple[str, int, int], Function] = {}
    for diagnostic in diagnostics:
        parsed = scored_span(diagnostic, tree)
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


def scored_span(diagnostic: dict, tree: Path) -> tuple[str, dict, re.Match[str], str] | None:
    message = diagnostic.get("message", "")
    score, name, labels = SCORE.search(message), NAME.search(message), diagnostic.get("labels") or []
    if not score or not labels:
        return None
    file = Path(diagnostic["filename"])
    path = str(file.relative_to(tree)) if file.is_absolute() else diagnostic["filename"]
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


def note_parse_failures(diagnostics: list[dict], tree: Path, label: str, into: Measurement) -> None:
    # Every path resolves before `into` changes: failed_path can give up on the whole group.
    failures = {(failed_path(d, tree), d["message"]) for d in codeless_errors(diagnostics)}
    crashes = sorted(f for f in failures if f[1].startswith("Error running JS plugin"))
    crashed = {path for path, _ in crashes}
    into.notes += [f"{label}: a lint rule crashed on {path}; not measured: {message}" for path, message in crashes]
    into.unmeasured += sorted(crashed)
    unparsed = sorted({path for path, _ in failures} - crashed)
    if unparsed:
        into.notes.append(f"{label}: oxlint could not parse {', '.join(unparsed)}; not measured")
        into.unparsed += unparsed


def failed_path(diagnostic: dict, tree: Path) -> str:
    # Not UTF-8: only the message names the file.
    unread = re.match("Failed to open file (.+) with error ", diagnostic["message"])
    if not unread and not diagnostic.get("filename"):
        raise GroupUnmeasurable(diagnostic["message"])
    name = unread.group(1) if unread else diagnostic["filename"]
    real = tree.resolve()
    return os.path.relpath(tree / name, real if name.startswith(str(real)) else tree)


def tag_with_oxlint(found: dict[tuple[str, int, int], Function], enforced: dict | None, oxlint: Path,
                    temp_config: Path, tree: Path) -> list[dict]:
    """Tag each function with the repository's own verdict; return that pass's diagnostics."""
    for function in found.values():
        function.lint = None
    scored = sorted({f.path for f in found.values()})
    if enforced is None or not scored:
        return []
    temp_config.write_text(json.dumps(enforced, indent=2))
    diagnostics = run_oxlint(oxlint, temp_config, [tree / p for p in scored])
    real = collect(diagnostics, tree)
    failed = {failed_path(d, tree) for d in codeless_errors(diagnostics)}
    apply_verdicts(found, real, failed)
    return diagnostics


def apply_verdicts(found: dict[tuple[str, int, int], Function], real: dict, failed: set[str]) -> None:
    """A file in `failed` stays unchecked; elsewhere a function lint did not report passes it."""
    for key, function in found.items():
        if function.path not in failed:
            function.lint = real[key].lint if key in real else {}
