"""Materialize revision-owned JS plugins, and link installed dependencies into the scratch tree."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import BinaryIO, NamedTuple

from revision import git, materialize


def link_dependency(root: Path, tree: Path, path: Path) -> None:
    source, target = root / path, tree / path
    if not source.is_dir() or target.is_symlink() or target.is_file():
        return
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)
        return
    for entry in source.iterdir():
        link_installed_sibling(root, tree, path / entry.name)


def link_installed_sibling(root: Path, tree: Path, path: Path) -> None:
    target = tree / path
    if target.is_symlink():
        return
    if not target.exists():
        target.symlink_to(root / path)
    elif path.match("node_modules/@*"):
        link_dependency(root, tree, path)


def config_ancestors(config_dir: str) -> tuple[PurePosixPath, ...]:
    """The config's directory and each one above it up to the repository root, nearest first."""
    directory = PurePosixPath(config_dir)
    return (directory, *directory.parents)


def link_node_modules(root: Path, tree: Path, config_dir: str) -> None:
    tree = tree.resolve()
    for directory in config_ancestors(config_dir):
        link_dependency(root, tree, Path(directory) / "node_modules")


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


def uninitialized_error(path: Path) -> PluginPathError:
    return PluginPathError(f"submodule {path} is not initialized (a plugin can load files from any "
                           "submodule: run `git submodule update --init --recursive`)")


def verify_submodule_checkout(checkout: Path, path: Path) -> None:
    if os.path.lexists(checkout) and not checkout.is_dir():
        raise PluginPathError(f"submodule {path} is not a directory: move what is there aside and check it out")
    if not checkout.is_dir():
        raise uninitialized_error(path)
    result = subprocess.run(["git", "-C", str(checkout), "rev-parse", "--show-toplevel"],
                            capture_output=True, text=True, check=False)
    if result.returncode:
        raise PluginPathError(f"submodule {path}: {result.stderr.strip()}")
    if result.stdout.rstrip("\n") != str(checkout.resolve()):
        raise uninitialized_error(path)


class TreeEntry(NamedTuple):
    mode: bytes
    oid: bytes
    path: str


def parse_tree_entry(record: bytes) -> TreeEntry:
    metadata, path = record.split(b"\t", 1)
    mode, _, oid = metadata.split()
    return TreeEntry(mode, oid, os.fsdecode(path))


def listed_entries(checkout: Path, *command: str) -> list[TreeEntry]:
    listing = subprocess.run(["git", "-C", str(checkout), *command], capture_output=True, check=True)
    return [parse_tree_entry(record) for record in listing.stdout.split(b"\0") if record]


def recorded_entries(checkout: Path, commit: str) -> list[TreeEntry]:
    return listed_entries(checkout, "ls-tree", "-rz", commit)


def staged_entries(root: Path) -> list[TreeEntry]:
    """The index's entries, listed in `ls-tree`'s record layout."""
    return listed_entries(root, "ls-files", "-z", "--format=%(objectmode) %(objecttype) %(objectname)%x09%(path)")


def read_blob(entry: TreeEntry, shown: Path, requests: BinaryIO, responses: BinaryIO) -> bytes:
    requests.write(entry.oid + b"\n")
    requests.flush()
    header = responses.readline().split()
    if len(header) != 3:
        raise PluginPathError(f"could not read recorded blob for {shown}: {b' '.join(header).decode()}")
    size = int(header[2])
    content = responses.read(size)
    if len(content) != size or responses.read(1) != b"\n":
        raise PluginPathError(f"truncated recorded blob for {shown}")
    return content


def write_blob(target: Path, mode: bytes, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == b"120000":
        target.symlink_to(os.fsdecode(content))
        return
    target.write_bytes(content)
    if mode == b"100755":
        target.chmod(0o755)


def materialize_blobs(root: Path, tree: Path, path: Path, entries: list[TreeEntry]) -> None:
    with subprocess.Popen(["git", "-C", str(root / path), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as blobs:
        assert blobs.stdin is not None and blobs.stdout is not None
        for entry in entries:
            content = read_blob(entry, path / entry.path, blobs.stdin, blobs.stdout)
            write_blob(tree / path / entry.path, entry.mode, content)


def materialize_recorded_tree(root: Path, commit: str, tree: Path, path: Path) -> None:
    entries = recorded_entries(root / path, commit)
    (tree / path).mkdir(parents=True, exist_ok=True)
    # oxlint would skip the files a tracked .eslintignore lists, hiding their scores, so none is written.
    blobs = [e for e in entries if e.mode != b"160000" and PurePosixPath(e.path).name != ".eslintignore"]
    materialize_blobs(root, tree, path, blobs)
    for entry in entries:
        if entry.mode == b"160000":
            materialize_submodule(root, tree, path / entry.path, entry.oid.decode())


@contextmanager
def submodule_git_failures(path: Path, commit: str) -> Iterator[None]:
    try:
        yield
    except subprocess.CalledProcessError as error:
        raise PluginPathError(f"submodule {path} at {commit}: {error.stderr.decode(errors='replace').strip()}") from error


def verify_submodules(root: Path, path: Path, entries: list[TreeEntry]) -> None:
    """Fail unless every submodule in `entries`, nested ones included, is checked out and has its commit."""
    for entry in entries:
        if entry.mode != b"160000":
            continue
        submodule, recorded = path / entry.path, entry.oid.decode()
        verify_submodule_checkout(root / submodule, submodule)
        with submodule_git_failures(submodule, recorded):
            verify_submodules(root, submodule, recorded_entries(root / submodule, recorded))


def verify_superproject_submodules(root: Path, head: str | None) -> None:
    try:
        entries = recorded_entries(root, head) if head else staged_entries(root)
    except subprocess.CalledProcessError as error:
        raise PluginPathError(f"could not list submodules: {error.stderr.decode(errors='replace').strip()}") from error
    verify_submodules(root, Path("."), entries)


def materialize_submodule(root: Path, tree: Path, path: Path, commit: str) -> None:
    """Write the submodule's recorded files, or fail the group: a plugin can reach any recorded path through
    imports, symlinks and directory reads, so without them its scores may come from other rules."""
    verify_submodule_checkout(root / path, path)
    with submodule_git_failures(path, commit):
        materialize_recorded_tree(root, commit, tree, path)
    link_dependency(root, tree, path / "node_modules")


# oxlint colors its report and frames it with box drawing when CI is set, whatever NO_COLOR says.
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def plain_report(output: str) -> str:
    return ANSI_ESCAPE.sub("", output).replace("\u2502", "|")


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


def verify_recorded_entrypoints(tree: Path, paths: set[str]) -> None:
    for path in sorted(paths):
        if not (tree / path).is_file():
            raise PluginPathError(f"missing committed plugin entrypoint: {path}")


def installed_package(root: Path, config_dir: str, specifier: str) -> PurePosixPath | None:
    """The node_modules directory a package specifier names, searched where `link_node_modules` links."""
    name_parts = 2 if specifier.startswith("@") else 1
    name = PurePosixPath(*PurePosixPath(specifier).parts[:name_parts])
    for directory in config_ancestors(config_dir):
        package = directory / "node_modules" / name
        if os.path.lexists(root / package):
            return package
    return None


def links_into_repository(root: Path, installed: PurePosixPath) -> bool:
    """Whether node_modules only links to this plugin, as package managers do for a workspace package."""
    # realpath, unlike Path.resolve before Python 3.13, does not raise on a symlink loop.
    target, repository = Path(os.path.realpath(root / installed)), root.resolve()
    return target.is_relative_to(repository) and "node_modules" not in target.relative_to(repository).parts


def materialize_plugin_tree(root: Path, head: str | None, tree: Path, owned: set[str],
                            installed: list[PurePosixPath], group: list[str]) -> None:
    if head and owned:
        materialize_recorded_tree(root, head, tree.resolve(), Path("."))
        verify_recorded_entrypoints(tree, owned)
        return
    if owned or any(links_into_repository(root, path) for path in installed):
        # These plugins load live files, which can come from any submodule.
        verify_superproject_submodules(root, head)
    plugin_dirs = sorted({str(PurePosixPath(path).parent) for path in owned})
    materialize(root, head, group + plugin_dirs, tree)


def installed_entrypoints(root: Path, head: str | None, paths: set[str]) -> dict[str, PurePosixPath]:
    """The paths that load from node_modules, each with the live path to load."""
    return {path: entry for path in sorted(paths)
            if (entry := plugin_installation(root, head, path)) is not None}


def prepare_plugins(root: Path, head: str | None, tree: Path, config_dir: str,
                    specifiers: list[str], group: list[str]) -> dict[str, str]:
    paths = {s: os.path.normpath(str(PurePosixPath(config_dir, s))) for s in specifiers if s.startswith(".")}
    packages = [installed_package(root, config_dir, s) for s in specifiers if not s.startswith(".")]
    try:
        installed = installed_entrypoints(root, head, set(paths.values()))
        materialize_plugin_tree(root, head, tree, set(paths.values()) - set(installed),
                                [*installed.values(), *filter(None, packages)], group)
    except PluginPathError as error:
        raise PluginPathError(f"cannot load a plugin: {error}") from error
    link_node_modules(root, tree, config_dir)
    # Load installed modules from their live paths; archived symlinks may be dangling in the snapshot.
    missing = {str(p) for p in installed.values() if not (root / p).is_file()}
    if missing:
        raise PluginPathError(f"missing installed plugin entrypoints: {', '.join(sorted(missing))} (run the package manager's install)")
    return {spec: str(root / installed[path]) for spec, path in paths.items() if path in installed}
