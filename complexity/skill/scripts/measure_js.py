"""JS-family complexity: every function scored by this skill's own oxlint and rules, whatever the repository's config
says, then checked against the repository's own complexity rules for stricter limits."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path, PurePosixPath

from js_diagnostics import (
    CYCLOMATIC_RULES,
    SCORE as SCORE,  # Fleet imports it from here
    collect,
    expose_disabled_code,
    failures,
    ignored_files,
    is_off,
    run_oxlint,
    scoring_failure,
    tag_with_oxlint,
)
from jsonc import strip_jsonc
from js_plugin_paths import (
    GroupUnmeasurable,
    prepare_plugins,
    use_plugin_paths,
)
from measured_function import Analysis, FileOutcome, Function, Outcome, read_outcomes, unmeasured_outcomes
from revision import git, in_node_modules, materialize, read_file_bytes
from staged_names import stage_utf8_names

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
# Nothing here comes from the measured repository, so its config cannot turn a score off or lower it.
SCORING_CONFIG = {
    "categories": {category: "off" for category in CATEGORIES},
    "jsPlugins": [str(PLUGIN)],
    "rules": {
        "complexity": ["warn", {"max": 0, "variant": "classic"}],
        "pbp/cognitive-complexity": ["warn", {"max": 0}],
    },
}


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


def positional_threshold(value: object) -> int | None:
    """The threshold a rule like `sonarjs/cognitive-complexity` takes as a bare number: `["error", 15]`."""
    if isinstance(value, list) and len(value) > 1 and type(value[1]) is int:
        return value[1]
    return None


def complexity_rules(rules: dict) -> dict:
    return {name: value for name, value in rules.items() if is_complexity_rule(name)}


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


def repository_rules(config: dict, limits: dict[str, int]) -> tuple[dict | None, list[str]]:
    """Return a config of only the repository's own complexity rules (None without any), and coverage notes."""
    top = complexity_rules(config.get("rules", {}))
    notes = rule_notes(top, limits, "top-level", "there")
    overrides = override_rules(config.get("overrides", []), limits, notes)
    if "extends" in config:
        notes.append("config uses `extends`; stricter complexity limits in extended files are not applied")
    if not top and not overrides:
        return None, notes
    names = set(top) | {name for override in overrides for name in override["rules"]}
    return {
        "categories": SCORING_CONFIG["categories"],
        "rules": top,
        "overrides": overrides,
        "jsPlugins": plugins_for_rules(config.get("jsPlugins", []), names),
        "ignorePatterns": config.get("ignorePatterns", []),
    }, notes


def rule_notes(rules: dict, limits: dict[str, int], label: str, scope: str) -> list[str]:
    notes = []
    for name, value in rules.items():
        if reason := looser_than_limits(name, value, limits):
            notes.append(f"{label} `{name}` {reason}; lint does not enforce Pedro's limit {scope}")
    return notes


def override_rules(configs: list[dict], limits: dict[str, int], notes: list[str]) -> list[dict]:
    overrides = []
    for override in configs:
        rules = complexity_rules(override.get("rules", {}))
        if not rules:
            continue
        if "files" not in override:
            raise GroupUnmeasurable("an override has no `files`")
        scope = {key: override[key] for key in ("files", "excludeFiles") if key in override}
        overrides.append({**scope, "rules": rules})
        notes += rule_notes(rules, limits, f"override {override['files']}", "for those files")
    return overrides


def plugins_for_rules(configured: list, names: set[str]) -> list:
    prefixes = {name.split("/")[0] for name in names if "/" in name}
    return [p for p in configured if not isinstance(p, dict) or p.get("name") in prefixes]


def plugin_specifiers(plugins: list) -> list[str]:
    specifiers = [plugin if isinstance(plugin, str) else plugin.get("specifier", "") for plugin in plugins]
    return [specifier for specifier in specifiers if specifier]


def own_oxlint() -> Path | None:
    own = SKILL_DIR / "node_modules/.bin/oxlint"
    return own if own.exists() else None


def repository_oxlint(root: Path, config_dir: Path) -> Path | None:
    for directory in (config_dir, *config_dir.parents):
        candidate = directory / "node_modules/.bin/oxlint"
        if candidate.exists():
            return candidate
        if directory == root:
            break
    return None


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
    configs = [p for p in listing.split("\0") if PurePosixPath(p).name == ".oxlintrc.json" and not in_node_modules(p)]
    # The index still lists a config deleted from the working tree.
    return configs if head else [p for p in configs if os.path.lexists(root / p)]


def read_config(root: Path, head: str | None, path: str) -> dict:
    content = read_file_bytes(root, head, path)
    if content is None:
        raise GroupUnmeasurable("the config could not be read")
    try:
        config = json.loads(strip_jsonc(content.decode()))
    except UnicodeDecodeError as error:
        raise GroupUnmeasurable(f"the config is not UTF-8: {error}") from error
    except json.JSONDecodeError as error:
        raise GroupUnmeasurable(f"invalid JSON: {error}") from error
    check_shape(config)
    return config


def require(value: object, kind: type, name: str) -> None:
    if not isinstance(value, kind):
        raise GroupUnmeasurable(f"{name} is not {'a list' if kind is list else 'an object'}")


def check_shape(config: object) -> None:
    """Reject a config whose parts that are read here have the wrong JSON type."""
    require(config, dict, "the config")
    require(config.get("rules", {}), dict, "`rules`")
    require(config.get("overrides", []), list, "`overrides`")
    for override in config.get("overrides", []):
        require(override, dict, "an override")
        require(override.get("rules", {}), dict, "`rules`")
    require(config.get("jsPlugins", []), list, "`jsPlugins`")
    if not all(map(is_plugin_entry, config.get("jsPlugins", []))):
        raise GroupUnmeasurable("a `jsPlugins` entry is not a string or an object with string `name` and `specifier`")


def is_plugin_entry(plugin: object) -> bool:
    if isinstance(plugin, str):
        return True
    return isinstance(plugin, dict) and all(isinstance(plugin.get(key, ""), str) for key in ("name", "specifier"))


def missing_plugin_reason() -> str:
    if PLUGIN_OVERRIDE == "":
        return "no @navhur/oxlint-rules plugin: PBP_OXLINT_PLUGIN is empty"
    if PLUGIN_OVERRIDE is not None:
        return f"no @navhur/oxlint-rules plugin: PBP_OXLINT_PLUGIN names {PLUGIN}, which is not a file"
    looked = " or ".join(map(str, PLUGIN_CANDIDATES))
    return (f"no @navhur/oxlint-rules plugin at {looked} "
            "(install the package in this skill, or set PBP_OXLINT_PLUGIN to its pbp.mjs)")


def scoring_oxlint(root: Path, config_dir: str) -> Path:
    oxlint = own_oxlint() or repository_oxlint(root, root / config_dir)
    if oxlint is None:
        raise GroupUnmeasurable(f"no oxlint in the repository or in this skill (run `pnpm install` in {SKILL_DIR})")
    if not PLUGIN.is_file():
        raise GroupUnmeasurable(missing_plugin_reason())
    return oxlint


def write_config(config: dict, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, suffix=".oxlintrc.json", delete=False) as config_file:
        config_file.write(json.dumps(config, indent=2))
    return Path(config_file.name)


def measure_group(root: Path, head: str | None, config_path: str | None, group: list[str], tree: Path,
                  notes: list[str], limits: dict[str, int]) -> Analysis:
    label = config_path or "(no .oxlintrc.json)"
    config_dir = str(PurePosixPath(config_path or ".oxlintrc.json").parent)
    print(f"Config: {label} -> {len(group)} JS-family file(s)")
    # Separate trees: the repository's lint must see its disable comments, and its plugins never see the scoring run.
    analysis = score_group(root, head, scoring_oxlint(root, config_dir), group, tree / "scoring", label)
    if config_path is None:
        return analysis
    try:
        failed = check_repository_limits(root, head, config_path, analysis, tree / "repository", notes, limits)
    except GroupUnmeasurable as error:
        failed = dict.fromkeys(group, f"{label}: the repository's own lint failed after scoring: {error}")
    # Only scored files: a file without functions cannot break a limit, and one that failed scoring keeps that reason.
    outcomes = [FileOutcome(o.path, Outcome.UNMEASURED, failed[o.path])
                if o.outcome is Outcome.SCORED and o.path in failed else o for o in analysis.outcomes]
    return Analysis(outcomes, analysis.functions)


def score_group(root: Path, head: str | None, oxlint: Path, group: list[str], tree: Path, label: str) -> Analysis:
    tree.mkdir()
    materialize(root, head, group, tree)
    names = stage_utf8_names(tree, group)  # oxlint skips a file whose name is not UTF-8
    paths = [tree / name for name in names]
    expose_disabled_code(paths)
    config = write_config(SCORING_CONFIG, tree)
    report = run_oxlint(oxlint, config, paths)
    ignored = [names[str(path.relative_to(tree))] for path in ignored_files(oxlint, config, paths, report.files_read)]
    failed = [scoring_failure(names[name], messages, label)
              for name, messages in failures(report.diagnostics, tree, names).items()]
    failed += unmeasured_outcomes(ignored, f"{label}: oxlint itself skipped {', '.join(ignored)} (as it does *.min.js); "
                                  "mark a deliberate one `complexity-exempt`")
    functions = collect(report.diagnostics, tree, names)
    for function in functions:
        function.path = names[function.path]
    unread = {outcome.path for outcome in failed}
    return Analysis([*failed, *read_outcomes([path for path in group if path not in unread], functions)], functions)


def check_repository_limits(root: Path, head: str | None, config_path: str, analysis: Analysis, tree: Path,
                            notes: list[str], limits: dict[str, int]) -> dict[str, str]:
    """Tag each scored function with the repository's own verdict; return why each file without one has none."""
    config, config_notes = repository_rules(read_config(root, head, config_path), limits)
    notes += [f"{config_path}: {note}" for note in config_notes]
    scored = sorted({function.path for function in analysis.functions})
    if config is None or not scored:
        return {}
    config_dir = str(PurePosixPath(config_path).parent)
    tree.mkdir()
    plugin_paths = prepare_plugins(root, head, tree, config_dir, plugin_specifiers(config["jsPlugins"]), scored)
    use_plugin_paths(config, plugin_paths)
    oxlint = repository_oxlint(root, root / config_dir) or scoring_oxlint(root, config_dir)
    failed = tag_staged(analysis.functions, scored, oxlint, write_config(config, tree / config_dir), tree)
    return {path: f"{config_path}: the repository's own lint failed on {path} after scoring: {'; '.join(messages)}"
            for path, messages in failed.items()}


def tag_staged(functions: list[Function], scored: list[str], oxlint: Path, config: Path,
               tree: Path) -> dict[str, list[str]]:
    """`tag_with_oxlint` on the copies under their UTF-8 names; functions and failures keep the files' own."""
    names = stage_utf8_names(tree, scored)
    staged = {path: name for name, path in names.items()}
    for function in functions:
        function.path = staged[function.path]
    try:
        failed = tag_with_oxlint(functions, oxlint, config, tree)
    finally:
        for function in functions:
            function.path = names[function.path]
    return {names[name]: messages for name, messages in failed.items()}
