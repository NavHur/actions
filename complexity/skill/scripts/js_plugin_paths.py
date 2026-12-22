"""Materialize revision-owned JS plugins, and link installed dependencies into the scratch tree."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import BinaryIO, NamedTuple

from revision import git, materialize, run

SCOPE_LOG_FAILURE = "PBP_SCOPE_LOG_FAILURE "


def link_dependency(root: Path, tree: Path, path: Path, unavailable: dict[Path, str]) -> None:
    source, target = root / path, tree / path
    if not source.is_dir() or target.is_symlink() or target.is_file() or target in unavailable:
        return
    if not target.exists() and not any(entry.parent == target for entry in unavailable):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)
        return
    target.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        link_installed_sibling(root, tree, path / entry.name, unavailable)


def link_installed_sibling(root: Path, tree: Path, path: Path, unavailable: dict[Path, str]) -> None:
    target = tree / path
    if target.is_symlink() or target in unavailable:
        return
    if not target.exists():
        target.symlink_to(root / path)
    elif path.match("node_modules/@*"):
        link_dependency(root, tree, path, unavailable)


def link_node_modules(root: Path, tree: Path, config_dir: str, unavailable: dict[Path, str]) -> None:
    tree = tree.resolve()
    for directory in {".", config_dir}:
        link_dependency(root, tree, Path(directory) / "node_modules", unavailable)


def revision_entry_mode(root: Path, head: str, entry: PurePosixPath) -> str:
    if entry.is_absolute() or entry.parts[:1] == ("..",):
        return ""
    if not entry.parts:
        return "040000"
    return git(root, "--literal-pathspecs", "ls-tree", "--format=%(objectmode)", head, "--", str(entry)).strip()


def revision_path_entry(root: Path, head: str, path: PurePosixPath) -> tuple[PurePosixPath, str, tuple[str, ...]]:
    """Find the first non-directory component and the remaining unresolved path."""
    parent = PurePosixPath(".")
    for index, part in enumerate(path.parts):
        entry = PurePosixPath(os.path.normpath(parent / part))
        mode = revision_entry_mode(root, head, entry)
        if mode != "040000":
            return entry, mode, path.parts[index + 1:]
        parent = entry
    return parent, "040000", ()


class GroupUnmeasurable(ValueError):
    """A JS/TS group cannot be measured; the message says why."""


class PluginPathError(GroupUnmeasurable):
    pass


def verify_submodule_checkout(checkout: Path, path: Path) -> None:
    if not checkout.is_dir():
        raise PluginPathError(f"submodule {path} is not initialized")
    result = subprocess.run(["git", "-C", str(checkout), "rev-parse", "--show-toplevel"],
                            capture_output=True, text=True, check=False)
    if result.returncode:
        raise PluginPathError(f"submodule {path}: {result.stderr.strip()}")
    if result.stdout.rstrip("\n") != str(checkout.resolve()):
        raise PluginPathError(f"submodule {path} is not initialized")


class TreeEntry(NamedTuple):
    mode: bytes
    oid: bytes
    path: str


def parse_tree_entry(record: bytes) -> TreeEntry:
    metadata, path = record.split(b"\t", 1)
    mode, _, oid = metadata.split()
    return TreeEntry(mode, oid, os.fsdecode(path))


def recorded_entries(checkout: Path, commit: str) -> list[TreeEntry]:
    listing = subprocess.run(["git", "-C", str(checkout), "ls-tree", "-rz", commit], capture_output=True, check=True)
    return [parse_tree_entry(record) for record in listing.stdout.split(b"\0") if record]


def read_blob(entry: TreeEntry, requests: BinaryIO, responses: BinaryIO) -> bytes:
    requests.write(entry.oid + b"\n")
    requests.flush()
    header = responses.readline().split()
    if len(header) != 3:
        raise PluginPathError(f"could not read recorded blob for {entry.path}: {b' '.join(header).decode()}")
    size = int(header[2])
    content = responses.read(size)
    if len(content) != size or responses.read(1) != b"\n":
        raise PluginPathError(f"truncated recorded blob for {entry.path}")
    return content


def write_blob(target: Path, mode: bytes, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == b"120000":
        target.symlink_to(os.fsdecode(content))
        return
    target.write_bytes(content)
    if mode == b"100755":
        target.chmod(0o755)


def materialize_blobs(checkout: Path, tree: Path, entries: list[TreeEntry]) -> None:
    with subprocess.Popen(["git", "-C", str(checkout), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as blobs:
        assert blobs.stdin is not None and blobs.stdout is not None
        for entry in entries:
            write_blob(tree / entry.path, entry.mode, read_blob(entry, blobs.stdin, blobs.stdout))


def materialize_recorded_tree(root: Path, commit: str, tree: Path, path: Path,
                              unavailable: dict[Path, str]) -> None:
    entries = recorded_entries(root / path, commit)
    (tree / path).mkdir(parents=True, exist_ok=True)
    # oxlint would skip the files a tracked .eslintignore lists, hiding their scores, so none is written.
    blobs = [e for e in entries if e.mode != b"160000" and PurePosixPath(e.path).name != ".eslintignore"]
    materialize_blobs(root / path, tree / path, blobs)
    for entry in entries:
        if entry.mode == b"160000":
            materialize_submodule(root, tree, path / entry.path, entry.oid.decode(), unavailable)


def reserve_unavailable_dependency(tree: Path, path: Path) -> None:
    if path.match("node_modules/[!@]*") or path.match("node_modules/@*/*"):
        package = tree / path
        package.mkdir(parents=True, exist_ok=True)
        # Invalid JSON blocks package lookup and direct reads of the manifest.
        (package / "package.json").write_text("!\n")


class UnavailablePlugins(NamedTuple):
    reasons: dict[Path, str]
    scopes: dict[str, str]


def scope_lookup_paths(root: Path, tree: Path, unavailable: dict[Path, str]) -> dict[str, str]:
    scopes: dict[str, str] = {}
    resolved_tree = tree.resolve()
    for path in unavailable:
        relative = path.relative_to(resolved_tree)
        live = root / relative
        for lookup in (path, tree / relative, live, live.parent.resolve() / live.name):
            scopes[str(lookup)] = str(path)
    return scopes


def run_plugin_command(command: list[str], cwd: Path, unavailable: UnavailablePlugins) -> subprocess.CompletedProcess:
    if not unavailable.scopes:
        return run(command, cwd)
    hook = Path(__file__).with_name("reserve_plugin_scope.cjs").resolve()
    options = os.environ.get("NODE_OPTIONS", "")
    with tempfile.TemporaryDirectory() as directory:
        access_log = Path(directory) / "scope-accesses.jsonl"
        access_log.touch()
        env = {**os.environ, "PBP_UNAVAILABLE_SCOPES": json.dumps(unavailable.scopes),
               "PBP_SCOPE_ACCESS_LOG": str(access_log),
               "NODE_OPTIONS": f"{options} --require {json.dumps(str(hook), ensure_ascii=False)}"}
        result = run(command, cwd, env=env)
        failures = scope_log_failures(result.stderr, unavailable.reasons)
        if failures:
            raise PluginPathError("\n".join(sorted(failures)))
        with access_log.open(encoding="utf-8") as accesses:
            reasons = {unavailable.reasons[Path(json.loads(line))] for line in accesses}
    if reasons:
        raise PluginPathError("\n".join(sorted(reasons)))
    return result


def scope_log_failures(stderr: str, reasons: dict[Path, str]) -> set[str]:
    failures = set()
    for line in stderr.split("\n"):
        if line.startswith(SCOPE_LOG_FAILURE):
            path, cause = json.loads(line.removeprefix(SCOPE_LOG_FAILURE))
            failures.add(f"{reasons[Path(path)]}\nCould not record scope access: {cause}")
    return failures


def materialize_submodule(root: Path, tree: Path, path: Path, commit: str, unavailable: dict[Path, str]) -> None:
    try:
        verify_submodule_checkout(root / path, path)
        materialize_recorded_tree(root, commit, tree, path, unavailable)
    except subprocess.CalledProcessError as error:
        unavailable[tree / path] = f"submodule {path} at {commit}: {error.stderr.decode(errors='replace').strip()}"
    except PluginPathError as error:
        unavailable[tree / path] = str(error)
        if (tree / path).exists():
            shutil.rmtree(tree / path)
    else:
        link_dependency(root, tree, path / "node_modules", unavailable)
        return
    reserve_unavailable_dependency(tree, path)


def unavailable_submodule(path: Path, unavailable: dict[Path, str]) -> str:
    if not unavailable:
        return ""
    resolved = Path(os.path.realpath(path))
    return next((unavailable[p] for p in (resolved, *resolved.parents) if p in unavailable), "")


# oxlint colors its report and frames it with box drawing when CI is set, whatever NO_COLOR says.
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def plain_report(output: str) -> str:
    return ANSI_ESCAPE.sub("", output).replace("\u2502", "|")


def missing_plugin_import(output: str, unavailable: dict[Path, str]) -> str:
    invalid_manifest = re.search(r"(?:Invalid package config |Error parsing |SyntaxError: )"
                                 r"(/[^\n]+?/package\.json)(?:[.:]| while importing )", output)
    if invalid_manifest:
        return unavailable_submodule(Path(invalid_manifest[1]), unavailable)
    directory_read = re.search(r"ENOENT: no such file or directory, scandir '(/[^\n]+?)'", output)
    if directory_read:
        return unavailable_submodule(Path(directory_read[1]), unavailable)
    match = re.search(r"Cannot find module '([^\n]+?)'(?: imported from |$)"
                      r"(?:\n\s*\| Require stack:\n\s*\| - (.+))?", output, re.MULTILINE)
    if not match:
        return ""
    path = Path(match[1])
    if match[2] and match[1].startswith(("./", "../")):
        path = Path(match[2]).parent / path
    return unavailable_submodule(path, unavailable) if path.is_absolute() else ""


def terminal_plugin_location(path: str, entry: PurePosixPath, mode: str,
                             remaining: tuple[str, ...]) -> PurePosixPath | None:
    if not mode and "node_modules" in PurePosixPath(path).parts:
        return entry.joinpath(*remaining)
    valid_modes = ("160000",) if remaining else ("100644", "100755")
    if mode in valid_modes:
        return None
    if not mode:
        raise PluginPathError(f"{path}: committed entry {entry} is missing")
    reason = "not a directory" if remaining else "not a regular file"
    raise PluginPathError(f"{path}: committed entry {entry} is {reason} ({mode})")


def revision_link_target(root: Path, head: str, entry: PurePosixPath, remaining: tuple[str, ...]) -> PurePosixPath:
    raw_target = git(root, "show", f"{head}:{entry}")
    if not remaining and raw_target.endswith(("/", "/.")):
        raise PluginPathError(f"committed link {entry} requires a directory")
    return entry.parent / raw_target


def revision_installation(root: Path, head: str, path: str) -> PurePosixPath | None:
    """Resolve an installed entrypoint, or defer to the snapshot with None.

    The snapshot also resolves paths below a recorded Gitlink.
    """
    pending = PurePosixPath(path)
    max_symlinks = 40
    for _ in range(max_symlinks + 1):
        entry, mode, remaining = revision_path_entry(root, head, pending)
        if mode != "120000":
            return terminal_plugin_location(path, entry, mode, remaining)
        target = revision_link_target(root, head, entry, remaining)
        pending = target.joinpath(*remaining)
    raise PluginPathError(f"{path}: too many symlinks")


def plugin_installation(root: Path, head: str | None, path: str) -> PurePosixPath | None:
    if head:
        return revision_installation(root, head, path)
    if "node_modules" in PurePosixPath(path).parts:
        return PurePosixPath(path)
    return None


def installed_specifier(plugin: str | dict, installed: dict[str, str]) -> str | dict:
    if isinstance(plugin, str):
        return installed.get(plugin, plugin)
    specifier = plugin.get("specifier", "")
    return {**plugin, "specifier": installed[specifier]} if specifier in installed else plugin


def use_installed_plugins(config: dict | None, installed: dict[str, str]) -> None:
    if config and "jsPlugins" in config:
        config["jsPlugins"] = [installed_specifier(plugin, installed) for plugin in config["jsPlugins"]]


def verify_recorded_entrypoints(tree: Path, paths: set[str], unavailable: dict[Path, str]) -> None:
    for path in sorted(paths):
        if not (tree / path).is_file():
            reason = unavailable_submodule(tree / path, unavailable)
            raise PluginPathError(f"{path}: {reason}" if reason else f"missing committed plugin entrypoint: {path}")


def materialize_plugin_tree(root: Path, head: str | None, tree: Path, paths: set[str], installed: set[str],
                            group: list[str]) -> dict[Path, str]:
    unavailable: dict[Path, str] = {}
    if head and paths:
        materialize_recorded_tree(root, head, tree.resolve(), Path("."), unavailable)
        verify_recorded_entrypoints(tree, paths - installed, unavailable)
    else:
        plugin_dirs = sorted({str(PurePosixPath(path).parent) for path in paths - installed})
        materialize(root, head, group + plugin_dirs, tree)
    return unavailable


def prepare_plugins(root: Path, head: str | None, tree: Path, config_dir: str,
                    plugin_paths: list[str], group: list[str]) -> tuple[dict[str, str], UnavailablePlugins]:
    paths = {p: os.path.normpath(str(PurePosixPath(config_dir, p))) for p in plugin_paths}
    try:
        installed = {path: entry for path in sorted(set(paths.values()))
                     if (entry := plugin_installation(root, head, path)) is not None}
        unavailable = materialize_plugin_tree(root, head, tree, set(paths.values()), set(installed), group)
    except PluginPathError as error:
        raise PluginPathError(f"invalid committed plugin path: {error}") from error
    link_node_modules(root, tree, config_dir, unavailable)
    # Load installed modules from their live paths; archived symlinks may be dangling in the snapshot.
    missing = {str(p) for p in installed.values() if not (root / p).is_file()}
    if missing:
        raise PluginPathError(f"missing installed plugin entrypoints: {', '.join(sorted(missing))} (run the package manager's install)")
    specifiers = {spec: str(root / installed[path]) for spec, path in paths.items() if path in installed}
    return specifiers, UnavailablePlugins(unavailable, scope_lookup_paths(root, tree, unavailable))
