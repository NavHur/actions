"""List the complexity analyzers needed for a NUL-separated list of file paths at HEAD.

Usage: python3 needed_analyzers.py < files.nul

Prints space-separated analyzer names chosen from `godot-guard`, `pbp-complexity`, and `oxlint`.
Uses the same language suffixes and Python shebang detection as `complexity/skill/scripts/revision.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

SCRIPTS = Path(__file__).resolve().parent / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from revision import LANGUAGES, in_node_modules, read_blobs, runs_python, tree_entries  # noqa: E402

SUFFIX_ANALYZER = {
    **dict.fromkeys(LANGUAGES["js"], "oxlint"),
    **dict.fromkeys(LANGUAGES["gdscript"], "godot-guard"),
    **dict.fromkeys(LANGUAGES["python"] | LANGUAGES["php"] | LANGUAGES["rust"], "pbp-complexity"),
}
REGULAR_FILE_PREFIX = "100"


def has_python_script(root: Path, candidates: list[str]) -> bool:
    """Whether any extensionless regular file at HEAD starts with a Python shebang."""
    if not candidates:
        return False
    entries = tree_entries(root, "HEAD")
    oids = [
        entries[path][1] for path in candidates if path in entries and entries[path][0].startswith(REGULAR_FILE_PREFIX)
    ]
    if not oids:
        return False
    return any(runs_python(content) for content in read_blobs(root, oids))


def record_path(path: str, needed: set[str], extensionless: list[str]) -> None:
    if not path or in_node_modules(path):
        return
    suffix = PurePosixPath(path).suffix
    if analyzer := SUFFIX_ANALYZER.get(suffix):
        needed.add(analyzer)
    elif not suffix:
        extensionless.append(path)


def classify(paths: list[str], root: Path) -> list[str]:
    needed: set[str] = set()
    extensionless: list[str] = []
    for path in paths:
        record_path(path, needed, extensionless)
    if "pbp-complexity" not in needed and has_python_script(root, extensionless):
        needed.add("pbp-complexity")
    return sorted(needed)


def main() -> int:
    raw = sys.stdin.buffer.read().decode("utf-8", errors="surrogateescape")
    paths = [path for path in raw.split("\0") if path]
    print(" ".join(classify(paths, Path.cwd())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
