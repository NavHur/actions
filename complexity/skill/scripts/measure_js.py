"""JS-family complexity: the repository's oxlint with its complexity rules at max 0, then at their real levels."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path, PurePosixPath

from js_diagnostics import (
    collect,
    failures,
    ignored_files,
    run_oxlint,
    scoring_failure,
    tag_with_oxlint,
    without_disable_comments,
)
from jsonc import strip_jsonc
from js_plugin_paths import (
    GroupUnmeasurable,
    prepare_plugins,
    use_plugin_paths,
)
from measured_function import Analysis, read_outcomes, unmeasured_outcomes
from revision import git, in_node_modules, read_file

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
CYCLOMATIC_RULES = {"complexity", "eslint/complexity"}


def owning_config(path: str, configs: list[str]) -> str | None:
    owners = []
    for config in configs:
        directory = str(PurePosixPath(config).parent)
        if directory == "." or path.startswith(directory + "/"):
            owners.append(config)
    return max(owners, key=lambda config: len(PurePosixPath(config).parent.parts), default=None)


def is_cognitive_rule(name: str) -> bool:
    return name.endswith("cognitive-complexity")


def is_complexity_rule(name: str) -> bool:
    return name in CYCLOMATIC_RULES or is_cognitive_rule(name)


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
    repo_plugins, specifiers = configured_plugins(config.get("jsPlugins", []), names)
    plugins = add_default_rules(top, overrides, repo_plugins, notes)
    if "extends" in config:
        notes.append("config uses `extends`; complexity rules defined in extended files were not copied")
    plugins += repo_plugins
    measured = {
        "categories": {category: "off" for category in CATEGORIES},
        "rules": top,
        "overrides": overrides,
    }
    if plugins:
        measured["jsPlugins"] = plugins
    enforced = enforced_config(measured, lint_top, lint_overrides, repo_plugins)
    if enforced is not None:  # only the repository's own lint honors them
        enforced["ignorePatterns"] = config.get("ignorePatterns", [])
    return measured, enforced, specifiers, notes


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
        if "files" not in override:
            raise GroupUnmeasurable("an override has no `files`")
        scope = {key: override[key] for key in ("files", "excludeFiles") if key in override}
        overrides.append({**scope, "rules": rules})
        lint_rules = complexity_rules(override["rules"], transform=lambda value: value)
        lint_overrides.append({**scope, "rules": lint_rules})
        notes += rule_notes(lint_rules, limits, f"override {override['files']}", "for those files")
    return overrides, lint_overrides


def add_default_rules(top: dict, overrides: list[dict], repo_plugins: list, notes: list[str]) -> list:
    """Add the complexity rules `top` lacks to it; return the plugin specifiers to load.

    Only top-level rules count: an override covers its own files and leaves the rest to the top level.
    """
    if not top.keys() & CYCLOMATIC_RULES:
        top["complexity"] = ["warn", {"max": 0, "variant": "classic"}]
        notes.append("config has no top-level cyclomatic `complexity` rule; measured with oxlint classic `complexity`")
    if any(is_cognitive_rule(name) for name in top):
        return []
    scoped = [(name, value) for o in overrides for name, value in o["rules"].items() if is_cognitive_rule(name)]
    if scoped:
        extend_scoped_rule(top, overrides, scoped, repo_plugins, notes)
        return []
    top["pbp/cognitive-complexity"] = ["warn", {"max": 0}]
    notes.append("config has no cognitive-complexity rule; measured with @navhur/oxlint-rules' pbp plugin (whitepaper v1.7)")
    return [str(PLUGIN)]


def extend_scoped_rule(top: dict, overrides: list[dict], scoped: list[tuple[str, object]], repo_plugins: list,
                       notes: list[str]) -> None:
    """Measure the files outside every override with the first cognitive rule an override turns on.

    Its plugin is loaded already. An override that sets another cognitive rule, or turns one off, keeps its choice.
    """
    rule = next((name for name, value in scoped if value != "off"), scoped[0][0])
    no_options = ["warn", 0] if is_sonarjs_rule(rule, repo_plugins) else ["warn", {"max": 0}]
    top[rule] = next((value for name, value in scoped if name == rule and value != "off"), no_options)
    # oxlint applies overrides in order: these go first, so they never cancel one that turns `rule` on.
    overrides[:0] = [{**override, "rules": {rule: "off"}} for override in overrides
                     if rule not in override["rules"] and any(map(is_cognitive_rule, override["rules"]))]
    notes.append(f"config sets `{rule}` only in overrides; measured with it in the other files too")


def is_sonarjs_rule(rule: str, plugins: list) -> bool:
    """Whether `rule` is from eslint-plugin-sonarjs, which `jsPlugins` may load under another name."""
    prefix = rule.split("/")[0]
    return prefix == "sonarjs" or any(
        isinstance(p, dict) and p.get("name") == prefix and "sonarjs" in p.get("specifier", "") for p in plugins)


def configured_plugins(configured: list, names: set[str]) -> tuple[list, list[str]]:
    plugins = plugins_for_rules(configured, names)
    specifiers = []
    for plugin in plugins:
        specifier = plugin if isinstance(plugin, str) else plugin.get("specifier", "")
        if specifier:
            specifiers.append(specifier)
    return plugins, specifiers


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


def measure_js(root: Path, head: str | None, files: list[str], tree: Path, notes: list[str],
               limits: dict[str, int]) -> Analysis:
    configs = repository_configs(root, head)
    groups: dict[str | None, list[str]] = {}
    for path in files:
        groups.setdefault(owning_config(path, configs), []).append(path)
    analysis = Analysis([])
    for config_path, group in groups.items():
        # A previous config's dependency links must not shadow a later config's archived paths.
        with tempfile.TemporaryDirectory(dir=tree) as group_tree:
            try:
                measured = measure_group(root, head, config_path, group, Path(group_tree), notes, limits)
            except GroupUnmeasurable as error:
                label = config_path or "(no .oxlintrc.json)"
                measured = Analysis(unmeasured_outcomes(group, f"{label}: {error}"))
        analysis.outcomes += measured.outcomes
        analysis.functions += measured.functions
    return analysis


def repository_configs(root: Path, head: str | None) -> list[str]:
    if head:
        listing = git(root, "ls-tree", "-r", "--name-only", "-z", head)
    else:  # the working tree, including configs not committed yet
        listing = git(root, "ls-files", "-z") + git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return [p for p in listing.split("\0") if PurePosixPath(p).name == ".oxlintrc.json" and not in_node_modules(p)]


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
                  notes: list[str], limits: dict[str, int]) -> Analysis:
    config_dir, config, label = group_config(root, head, config_path)
    measured, enforced, specifiers, config_notes = measure_config(config, limits)
    notes += [f"{label}: {note}" for note in config_notes]
    oxlint, reason = select_analyzer(root, config_dir, measured)
    if oxlint is None:
        raise GroupUnmeasurable(reason)
    plugin_paths = prepare_plugins(root, head, tree, config_dir, specifiers, group)
    use_plugin_paths(measured, plugin_paths)
    use_plugin_paths(enforced, plugin_paths)
    config_directory = tree / config_dir
    config_directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=config_directory, suffix=".oxlintrc.json", delete=False) as config_file:
        config_file.write(json.dumps(measured, indent=2))
        temp_config = Path(config_file.name)
    print(f"Config: {label} -> {len(group)} JS-family file(s); rules: "
          + ", ".join(sorted(set(measured["rules"]) | {n for o in measured["overrides"] for n in o["rules"]})))
    paths = [tree / p for p in group]
    with without_disable_comments(paths):
        report = run_oxlint(oxlint, temp_config, paths)
        ignored = [str(path.relative_to(tree)) for path in ignored_files(oxlint, temp_config, paths, report.files_read)]
    failed = [scoring_failure(path, messages, label) for path, messages in failures(report.diagnostics, tree, group).items()]
    failed += unmeasured_outcomes(ignored, f"{label}: oxlint itself skipped {', '.join(ignored)} (as it does *.min.js); "
                                  "mark a deliberate one `complexity-exempt`")
    found = collect(report.diagnostics, tree, group)
    unchecked = tag_with_oxlint(found, enforced, oxlint, temp_config, tree, label)
    # A file that fails both runs keeps the scoring run's outcome.
    failures_by_path = {outcome.path: outcome for outcome in [*unchecked, *failed]}
    # oxlint lints files on parallel threads, so its diagnostics arrive in no fixed order: return source order.
    functions = [found[key] for key in sorted(found)]
    read = read_outcomes([path for path in group if path not in failures_by_path], functions)
    return Analysis([*failures_by_path.values(), *read], functions)
