"""UTF-8 names for the copies the scorers read."""

from __future__ import annotations

import itertools
import os
from pathlib import Path, PurePosixPath

NAME_MAX_BYTES = 255  # one path component
KEPT_END_CHARS = 16  # of a cut stem: holds `.min` and `.d`, which say how a file is read


def clipped(text: str, limit: int) -> str:
    """The longest start of the text that takes at most `limit` bytes."""
    return text.encode()[:limit].decode(errors="ignore")


def shortened(stem: str, limit: int) -> str:
    """The stem in at most `limit` bytes. A long one loses its middle."""
    if len(stem.encode()) <= limit:
        return stem
    end = stem[-KEPT_END_CHARS:]
    return clipped(stem, limit - len(end.encode())) + end


def fitted_name(prefix: str, name: str) -> str:
    """prefix + name, cut to the length a file system accepts. Keeps the suffix, which picks the scorer."""
    suffix = PurePosixPath(name).suffix
    return prefix + shortened(name.removesuffix(suffix), NAME_MAX_BYTES - len((prefix + suffix).encode())) + suffix


def directory_name(parent: Path, part: str) -> str:
    """A name near `part` that no file in parent holds, so a directory can stand there."""
    name = clipped(part, NAME_MAX_BYTES)
    for attempt in itertools.count(1):
        if not os.path.lexists(parent / name) or (parent / name).is_dir():
            return name
        name = clipped(f"{attempt}~{part}", NAME_MAX_BYTES)


def free_directory(tree: Path, directory: PurePosixPath) -> PurePosixPath:
    """A directory near `directory` that can be made: no file in tree stands on its way."""
    free = PurePosixPath()
    for part in directory.parts:
        free /= directory_name(tree / free, part)
    return free


def free_name(tree: Path, index: int, name: str) -> str:
    """A path near `name` that no file in tree holds, so a rename never lands on another file's copy."""
    staged = PurePosixPath(name)
    parent = free_directory(tree, staged.parent)
    for attempt in itertools.count():
        prefix = f"{index}~{attempt}~" if attempt else f"{index}~"
        candidate = str(parent / fitted_name(prefix, staged.name))
        if not os.path.lexists(tree / candidate):
            return candidate


def stage_utf8_names(tree: Path, paths: list[str]) -> dict[str, str]:
    """Rename copies whose names are not UTF-8, which the scorers reject. Returns each path by its name in tree."""
    names = {}
    for index, path in enumerate(paths):
        name = os.fsencode(path).decode(errors="replace")
        if name != path:
            name = free_name(tree, index, name)
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / path).rename(tree / name)
        names[name] = path
    return names
