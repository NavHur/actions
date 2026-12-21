"""Plan revision-owned JS plugin archives and link installed-only dependencies."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import BinaryIO, NamedTuple

from revision import git, run

SCOPE_PATH = "node_modules/@*"
SCOPE_LOG_FAILURE = "PBP_SCOPE_LOG_FAILURE "
MAX_SYMLINKS = 40


def make_directories_until_link(tree: Path, path: Path) -> Path | None:
    directory = tree
    for index, part in enumerate(path.parts):
        # Consume '..' only after creating the directory it steps out of.
        directory = Path(os.path.normpath(directory / part))
        if not directory.is_relative_to(tree):
            raise ValueError(f"Cannot create {directory} outside the scratch tree")
        if directory.is_symlink():
            return (directory.parent / directory.readlink()).joinpath(*path.parts[index + 1:])
        directory.mkdir(exist_ok=True)
    return None


def make_link_parent(tree: Path, path: Path) -> None:
    tree = tree.resolve()
    pending = tree / path
    for _ in range(MAX_SYMLINKS + 1):
        link_target = make_directories_until_link(tree, pending.relative_to(tree))
        if link_target is None:
            return
        pending = link_target
    raise ValueError(f"Too many symlinks in the scratch tree for {path}")


def link_into_tree(root: Path, tree: Path, path: Path) -> None:
    source, target = root / path, tree / path
    if not source.exists() or target.exists():
        return
    make_link_parent(tree, path.parent)
    if not target.parent.is_dir():
        raise FileNotFoundError(f"Cannot traverse the scratch directory {target.parent}")
    target.unlink(missing_ok=True)  # An archived sibling may have included a dangling entrypoint symlink.
    target.symlink_to(source)


def link_node_modules(root: Path, tree: Path, config_dir: str) -> None:
    for directory in {".", config_dir}:
        link_into_tree(root, tree, Path(directory) / "node_modules")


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


def revision_plugin_dirs(root: Path, head: str, path: str) -> list[str]:
    """Archive the symlinks and linked package directories for a revision-owned module."""
    dirs: list[str] = []
    pending = PurePosixPath(path)
    for _ in range(MAX_SYMLINKS + 1):
        entry, mode, remaining = revision_path_entry(root, head, pending)
        dirs.append(str(entry.parent))
        if mode in ("100644", "100755") and not remaining:
            return dirs
        if mode != "120000":
            return []
        target, linked_dirs = linked_plugin_target(root, head, entry)
        dirs += linked_dirs
        pending = target.joinpath(*remaining)
    return []


def linked_plugin_target(root: Path, head: str, entry: PurePosixPath) -> tuple[PurePosixPath, list[str]]:
    """Resolve a symlink's target and, when it is a directory, that directory to archive."""
    target = entry.parent / git(root, "show", f"{head}:{entry}")
    directory, mode, _ = revision_path_entry(root, head, target)
    return target, [str(directory)] if mode == "040000" else []


def plugin_locations(root: Path, head: str | None, paths: list[str]) -> tuple[list[str], list[str]]:
    archive_dirs, installation_paths = [], []
    for path in paths:
        if "node_modules" not in PurePosixPath(path).parts:
            archive_dirs.append(str(PurePosixPath(path).parent))
        elif head and (dirs := revision_plugin_dirs(root, head, path)):
            archive_dirs.extend(dirs)
        else:
            installation_paths.append(path)
    return archive_dirs, installation_paths


def link_installed_plugins(root: Path, tree: Path, plugin_paths: list[str]) -> list[str]:
    """Link installed plugin entrypoints and return the directories of those missing."""
    missing = []
    for path in map(Path, plugin_paths):
        if not (root / path).is_file():
            missing.append(str(path.parent))
            continue
        parts = path.parts
        modules = Path(*parts[:parts.index("node_modules") + 1])
        link_into_tree(root, tree, modules)
        # When the prefix contains archived sources, link only the missing entrypoint.
        link_into_tree(root, tree, path)
    return list(dict.fromkeys(missing))


def link_dependency(root: Path, tree: Path, path: Path, unavailable: dict[Path, str]) -> None:
    source, target = root / path, tree / path
    if not source.exists() or target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)  # An archived sibling may have included a dangling plugin link.
    directory = target.resolve()
    blocked = {entry.name for entry in unavailable if entry.parent == directory}
    if not blocked:
        target.symlink_to(source)
        return
    target.mkdir()
    for entry in (entry for entry in source.iterdir() if entry.name not in blocked):
        (target / entry.name).symlink_to(entry)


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
    materialize_blobs(root / path, tree / path, [entry for entry in entries if entry.mode != b"160000"])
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
    tree = tree.resolve()
    for path in unavailable:
        if path.match(SCOPE_PATH):
            live = root / path.relative_to(tree)
            for lookup in (path, live, live.parent.resolve() / live.name):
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
    output = plain_report(output)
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
