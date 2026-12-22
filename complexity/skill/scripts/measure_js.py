"""JS-family complexity: the repository's oxlint with its complexity rules at max 0, then at their real levels."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import NoReturn

from js_plugin_paths import (
    GroupUnmeasurable,
    PluginPathError,
    UnavailablePlugins,
    missing_plugin_import,
    plain_report,
    prepare_plugins,
    run_plugin_command,
    use_installed_plugins,
)
from measured_function import Function, Measurement
from revision import git, read_file

SKILL_DIR = Path(__file__).resolve().parent.parent


def plugin_candidates(skill: Path, override: str | None) -> list[Path]:
    """Where the pbp plugin is looked for: PBP_OXLINT_PLUGIN alone when set, else the package installed for
    the skill, then the `oxlint-rules` directory two levels above it (NavHur/actions' layout)."""
    if override is not None:
        return [Path(override).resolve()]
    return [skill / "node_modules" / "@navhur" / "oxlint-rules" / "pbp.mjs",
            skill.parent.parent / "oxlint-rules" / "pbp.mjs"]


PLUGIN_OVERRIDE = os.environ.get("PBP_OXLINT_PLUGIN")
PLUGIN_CANDIDATES = plugin_candidates(SKILL_DIR, PLUGIN_OVERRIDE)
PLUGIN = next((path for path in PLUGIN_CANDIDATES if path.is_file()), PLUGIN_CANDIDATES[0])
CATEGORIES = ("correctness", "suspicious", "pedantic", "perf", "style", "restriction", "nursery")
SCORE = re.compile(r"[Cc]omplexity (?:of |from )?(\d+)")
MAXIMUM = re.compile(r"(?:Maximum allowed is|limit of|to the) (\d+)")
NAME = re.compile(r"`([^`]*)`")


def owning_config(path: str, configs: list[str]) -> str | None:
    owners = []
    for config in configs:
        directory = str(PurePosixPath(config).parent)
        if directory == "." or path.startswith(directory + "/"):
            owners.append(config)
    return max(owners, key=lambda config: len(PurePosixPath(config).parent.parts), default=None)


def strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments outside strings, then trailing commas."""
    out, i = [], 0
    while i < len(text):
        token, i = jsonc_token(text, i)
        out.append(token)
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def jsonc_token(text: str, start: int) -> tuple[str, int]:
    if text[start] == '"':
        end = quoted_end(text, start)
        return text[start:end], end
    if text.startswith("//", start):
        end = text.find("\n", start)
        return "", len(text) if end < 0 else end
    if text.startswith("/*", start):
        return "", block_comment_end(text, start)
    return text[start], start + 1


def block_comment_end(text: str, start: int) -> int:
    end = text.find("*/", start + 2)
    if end < 0:
        raise json.JSONDecodeError("Unterminated block comment", text, start)
    return end + 2


def quoted_end(text: str, start: int) -> int:
    i = start + 1
    while i < len(text):
        if text[i] == '"':
            return i + 1
        i += 2 if text[i] == "\\" else 1
    return i


def is_complexity_rule(name: str) -> bool:
    return name in ("complexity", "eslint/complexity") or name.endswith("cognitive-complexity")


def is_off(value: object) -> bool:
    level = value[0] if isinstance(value, list) and value else value
    return level in ("off", 0, "allow")


def measuring(value: object) -> object:
    if is_off(value):
        return "off"
    if positional_threshold(value) is not None:
        # sonarjs takes its threshold as the first option, not `{max}`, and rejects an object there.
        return ["warn", 0, *value[2:]]
    options = value[1] if isinstance(value, list) and len(value) > 1 and isinstance(value[1], dict) else {}
    return ["warn", {**options, "max": 0}]


def positional_threshold(value: object) -> int | None:
    """The threshold a rule like `sonarjs/cognitive-complexity` takes as a bare number: `["error", 15]`."""
    if isinstance(value, list) and len(value) > 1 and type(value[1]) is int:
        return value[1]
    return None


def complexity_rules(rules: dict, transform=measuring) -> dict:
    return {name: transform(value) for name, value in rules.items() if is_complexity_rule(name)}


def looser_than_limits(name: str, value: object, limits: dict[str, int]) -> str | None:
    """Describe how a repo rule definition lets an excess over Pedro's `limits` through."""
    if is_off(value):
        return "turns it off"
    level, options = rule_options(value)
    limit = limits["cognitive" if name.endswith("cognitive-complexity") else "cyclomatic"]
    reasons = []
    if level not in ("error", 2, "deny"):
        reasons.append(f"level {level!r}")
    if reason := maximum_reason(options, limit):
        reasons.append(reason)
    return ", ".join(reasons) or None


def rule_options(value: object) -> tuple[object, dict]:
    level = value[0] if isinstance(value, list) and value else value
    threshold = positional_threshold(value)
    if threshold is not None:
        return level, {"max": threshold}
    options = value[1] if isinstance(value, list) and len(value) > 1 and isinstance(value[1], dict) else {}
    return level, options


def maximum_reason(options: dict, limit: int) -> str | None:
    if not isinstance(options.get("max"), int):
        return "no explicit max (rule default)"
    if options["max"] > limit:
        return f"max {options['max']} > {limit}"
    return None


def measure_config(config: dict, limits: dict[str, int]) -> tuple[dict, dict | None, list[str], list[str]]:
    """Return the max-0 config, the repo-rules config, the plugin paths they need, and coverage notes."""
    notes: list[str] = []
    top = complexity_rules(config.get("rules", {}))
    lint_top = complexity_rules(config.get("rules", {}), transform=lambda value: value)
    notes += rule_notes(lint_top, limits, "top-level", "there")
    overrides, lint_overrides = override_configs(config.get("overrides", []), limits, notes)
    names = set(top) | {name for o in overrides for name in o["rules"]}
    plugins = add_default_rules(top, names, notes)
    if "extends" in config:
        notes.append("config uses `extends`; complexity rules defined in extended files were not copied")
    repo_plugins, plugin_paths = configured_plugins(config.get("jsPlugins", []), names)
    plugins += repo_plugins
    measured = {
        "categories": {category: "off" for category in CATEGORIES},
        "ignorePatterns": config.get("ignorePatterns", []),
        "rules": top,
        "overrides": overrides,
    }
    if plugins:
        measured["jsPlugins"] = plugins
    enforced = enforced_config(measured, lint_top, lint_overrides, repo_plugins)
    return measured, enforced, plugin_paths, notes


def rule_notes(rules: dict, limits: dict[str, int], label: str, scope: str) -> list[str]:
    notes = []
    for name, value in rules.items():
        if reason := looser_than_limits(name, value, limits):
            notes.append(f"{label} `{name}` {reason}; lint does not enforce Pedro's limit {scope}")
    return notes


def override_configs(configs: list[dict], limits: dict[str, int], notes: list[str]) -> tuple[list, list]:
    overrides, lint_overrides = [], []
    for override in configs:
        rules = complexity_rules(override.get("rules", {}))
        if not rules:
            continue
        overrides.append({"files": override["files"], "rules": rules})
        lint_rules = complexity_rules(override["rules"], transform=lambda value: value)
        lint_overrides.append({"files": override["files"], "rules": lint_rules})
        notes += rule_notes(lint_rules, limits, f"override {override['files']}", "for those files")
    return overrides, lint_overrides


def add_default_rules(top: dict, names: set[str], notes: list[str]) -> list:
    """Add the default complexity rules `names` lacks to `top`; return the plugin specifiers to load."""
    plugins = []
    if not any(name == "complexity" or name == "eslint/complexity" for name in names):
        top["complexity"] = ["warn", {"max": 0, "variant": "classic"}]
        notes.append("config has no cyclomatic `complexity` rule; measured with oxlint classic `complexity`")
    if not any(name.endswith("cognitive-complexity") for name in names):
        top["pbp/cognitive-complexity"] = ["warn", {"max": 0}]
        plugins.append(str(PLUGIN))
        notes.append("config has no cognitive-complexity rule; measured with @navhur/oxlint-rules' pbp plugin (whitepaper v1.7)")
    return plugins


def configured_plugins(configured: list, names: set[str]) -> tuple[list, list[str]]:
    plugins = plugins_for_rules(configured, names)
    plugin_paths = []
    for plugin in plugins:
        specifier = plugin if isinstance(plugin, str) else plugin.get("specifier", "")
        if specifier.startswith("."):
            plugin_paths.append(specifier)
    return plugins, plugin_paths


def plugins_for_rules(configured: list, names: set[str]) -> list:
    prefixes = {name.split("/")[0] for name in names if "/" in name}
    return [p for p in configured if not isinstance(p, dict) or p.get("name") in prefixes]


def enforced_config(measured: dict, lint_top: dict, lint_overrides: list, repo_plugins: list) -> dict | None:
    enforced = None
    if lint_top or lint_overrides:
        enforced = {**measured, "rules": lint_top, "overrides": lint_overrides}
        enforced.pop("jsPlugins", None)
        if repo_plugins:
            enforced["jsPlugins"] = repo_plugins
    return enforced


def find_oxlint(root: Path, config_dir: Path) -> Path | None:
    for directory in (config_dir, *config_dir.parents):
        candidate = directory / "node_modules/.bin/oxlint"
        if candidate.exists():
            return candidate
        if directory == root:
            break
    own = SKILL_DIR / "node_modules/.bin/oxlint"
    return own if own.exists() else None


def report_oxlint_failure(result: subprocess.CompletedProcess, config: Path, unavailable: UnavailablePlugins) -> NoReturn:
    output = plain_report(result.stdout + result.stderr)
    if reason := missing_plugin_import(output, unavailable.reasons):
        raise PluginPathError(reason) from None
    if "Failed to load JS plugin:" in output:
        raise PluginPathError(output.strip()) from None
    sys.stderr.write(output)
    sys.exit(f"oxlint did not return JSON (exit {result.returncode}) for config {config}")


def run_oxlint(oxlint: Path, config: Path, files: list[Path], unavailable: UnavailablePlugins) -> list[dict]:
    # From the materialized tree: oxlint 1.64 panics on files outside its working directory
    # when the config has ignorePatterns.
    result = run_plugin_command([str(oxlint), "-c", str(config), "--format", "json", *map(str, files)],
                                config.parent, unavailable)
    try:
        diagnostics = json.loads(result.stdout[result.stdout.find("{"):])["diagnostics"]
    except (json.JSONDecodeError, KeyError):
        report_oxlint_failure(result, config, unavailable)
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


def note_parse_failures(diagnostics: list[dict], tree: Path, label: str, into: Measurement) -> None:
    """A file oxlint cannot parse gets a codeless error diagnostic; it was not measured."""
    failed = sorted({str(Path(d["filename"]).relative_to(tree)) if Path(d["filename"]).is_absolute()
                     else d["filename"] for d in diagnostics if d.get("severity") == "error" and not d.get("code")})
    if failed:
        into.notes.append(f"{label}: oxlint could not parse {', '.join(failed)}; not measured")
        into.unparsed += failed


def measure_js(root: Path, head: str | None, files: list[str], tree: Path, into: Measurement,
               limits: dict[str, int]) -> list[Function]:
    configs = repository_configs(root, head)
    groups: dict[str | None, list[str]] = {}
    for path in files:
        groups.setdefault(owning_config(path, configs), []).append(path)
    functions: list[Function] = []
    for config_path, group in groups.items():
        # A previous config's dependency links must not shadow a later config's archived paths.
        with tempfile.TemporaryDirectory(dir=tree) as group_tree:
            try:
                functions += measure_group(root, head, config_path, group, Path(group_tree), into, limits)
            except GroupUnmeasurable as error:
                label = config_path or "(no .oxlintrc.json)"
                into.notes.append(f"{label}: {error}; {len(group)} JS/TS file(s) not measured")
                into.unmeasured += group
    return functions


def repository_configs(root: Path, head: str | None) -> list[str]:
    if head:
        listing = git(root, "ls-tree", "-r", "--name-only", "-z", head)
    else:  # the working tree, including configs not committed yet
        listing = git(root, "ls-files", "-z") + git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return [p for p in listing.split("\0") if PurePosixPath(p).name == ".oxlintrc.json" and "node_modules/" not in p]


def group_config(root: Path, head: str | None, path: str | None) -> tuple[str, dict, str]:
    if path:
        text = read_file(root, head, path) or "{}"
        try:
            return str(PurePosixPath(path).parent), json.loads(strip_jsonc(text)), path
        except json.JSONDecodeError as error:
            raise GroupUnmeasurable(f"invalid JSON: {error}") from error
    return ".", {}, "(no .oxlintrc.json)"


def missing_plugin_reason() -> str:
    if PLUGIN_OVERRIDE == "":
        return "no fallback @navhur/oxlint-rules plugin: PBP_OXLINT_PLUGIN is empty"
    if PLUGIN_OVERRIDE is not None:
        return f"no fallback @navhur/oxlint-rules plugin: PBP_OXLINT_PLUGIN names {PLUGIN}, which is not a file"
    looked = " or ".join(map(str, PLUGIN_CANDIDATES))
    return (f"no fallback @navhur/oxlint-rules plugin at {looked} "
            "(install the package in this skill, or set PBP_OXLINT_PLUGIN to its pbp.mjs)")


def select_analyzer(root: Path, config_dir: str, measured: dict) -> tuple[Path | None, str]:
    oxlint = find_oxlint(root, root / config_dir)
    if oxlint is None:
        return None, f"no oxlint in the repository or in this skill (run `pnpm install` in {SKILL_DIR})"
    if str(PLUGIN) in measured.get("jsPlugins", []) and not PLUGIN.is_file():
        return None, missing_plugin_reason()
    return oxlint, ""


def measure_group(root: Path, head: str | None, config_path: str | None, group: list[str], tree: Path,
                  into: Measurement, limits: dict[str, int]) -> list[Function]:
    config_dir, config, label = group_config(root, head, config_path)
    measured, enforced, plugin_paths, config_notes = measure_config(config, limits)
    into.notes += [f"{label}: {note}" for note in config_notes]
    oxlint, reason = select_analyzer(root, config_dir, measured)
    if oxlint is None:
        raise GroupUnmeasurable(reason)
    installed, unavailable = prepare_plugins(root, head, tree, config_dir, plugin_paths, group)
    use_installed_plugins(measured, installed)
    use_installed_plugins(enforced, installed)
    config_directory = tree / config_dir
    config_directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=config_directory, suffix=".oxlintrc.json", delete=False) as config_file:
        config_file.write(json.dumps(measured, indent=2))
        temp_config = Path(config_file.name)
    print(f"Config: {label} -> {len(group)} JS-family file(s); rules: "
          + ", ".join(sorted(set(measured["rules"]) | {n for o in measured["overrides"] for n in o["rules"]})))
    diagnostics = run_oxlint(oxlint, temp_config, [tree / p for p in group], unavailable)
    found = collect(diagnostics, tree)
    tag_with_oxlint(found, enforced, oxlint, temp_config, tree, unavailable)
    note_parse_failures(diagnostics, tree, label, into)
    note_unscored(group, found, label, into.notes)
    # oxlint lints files on parallel threads, so its diagnostics arrive in no fixed order: return source order.
    return [found[key] for key in sorted(found)]


def tag_with_oxlint(found: dict[tuple[str, int, int], Function], enforced: dict | None, oxlint: Path,
                    temp_config: Path, tree: Path, unavailable: UnavailablePlugins) -> None:
    for function in found.values():
        function.lint = None
    if enforced is None:
        return
    temp_config.write_text(json.dumps(enforced, indent=2))
    scored = sorted({f.path for f in found.values()})
    real = collect(run_oxlint(oxlint, temp_config, [tree / p for p in scored], unavailable), tree) if scored else {}
    for key, function in found.items():
        function.lint = real[key].lint if key in real else {}


def note_unscored(group: list[str], found: dict[tuple[str, int, int], Function], label: str,
                  notes: list[str]) -> None:
    scored_paths = {f.path for f in found.values()}
    unscored = [path for path in group if path not in scored_paths]
    if unscored:
        notes.append(f"{label}: {len(unscored)} file(s) got no scores (outside the config's complexity scope, "
                     f"e.g. ignored tests, or no functions): {', '.join(unscored)}")
