"""UTF-8 names for the copies the scorers read."""

from __future__ import annotations

import itertools
import os
from pathlib import Path, PurePosixPath

NAME_MAX_BYTES = 255  # one path component


def clipped(text: str, limit: int) -> str:
    """The longest start of the text that takes at most `limit` bytes."""
    return text.encode()[:limit].decode(errors="ignore")


def fitted_name(prefix: str, name: str) -> str:
    """prefix + name, cut to the length a file system accepts. Keeps the suffix, which picks the scorer."""
    suffix = PurePosixPath(name).suffix
    if len(suffix.encode()) > NAME_MAX_BYTES // 2:  # no language's suffix, and it may not fit
        suffix = ""
    return prefix + clipped(name.removesuffix(suffix), NAME_MAX_BYTES - len((prefix + suffix).encode())) + suffix


def free_name(tree: Path, index: int, name: str) -> str:
    """A path near `name` that no file in tree holds, so a rename never lands on another file's copy."""
    staged = PurePosixPath(name)
    parent = PurePosixPath(*(clipped(part, NAME_MAX_BYTES) for part in staged.parent.parts))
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
