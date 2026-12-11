"""Plan revision-owned JS plugin archives and link installed-only dependencies."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from revision import git


def link_into_tree(root: Path, tree: Path, path: Path) -> None:
    source, target = root / path, tree / path
    if source.exists() and not target.exists():
        # An archived directory link may point to a target not included in the archive.
        parent = target.parent.resolve()
        if not parent.is_relative_to(tree.resolve()):
            raise ValueError(f"Cannot link {path} outside the scratch tree")
        parent.mkdir(parents=True, exist_ok=True)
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
    max_symlinks = 40
    for _ in range(max_symlinks + 1):
        entry, mode, remaining = revision_path_entry(root, head, pending)
        dirs.append(str(entry.parent))
        if mode in ("100644", "100755") and not remaining:
            return dirs
        if mode != "120000":
            return []
        target = linked_plugin_target(root, head, entry, dirs)
        pending = target.joinpath(*remaining)
    return []


def linked_plugin_target(root: Path, head: str, entry: PurePosixPath, dirs: list[str]) -> PurePosixPath:
    target = entry.parent / git(root, "show", f"{head}:{entry}")
    directory, mode, _ = revision_path_entry(root, head, target)
    if mode == "040000":
        dirs.append(str(directory))
    return target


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
