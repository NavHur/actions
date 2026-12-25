"""The revision being measured: the files and lines it changes, their contents, and a temporary copy to run tools on."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

HOST_CHECK = os.path.expanduser("~/.local/bin/host-check")
LANGUAGES = {
    "js": {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".svelte", ".vue", ".astro"},
    "python": {".py"},
    "gdscript": {".gd"},
    "php": {".php"},
    "rust": {".rs"},
}


def language_of(path: str) -> str | None:
    suffix = PurePosixPath(path).suffix
    return next((name for name, suffixes in LANGUAGES.items() if suffix in suffixes), None)


def git_bytes(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    result = subprocess.run(["git", "-C", str(root), *args], input=stdin, capture_output=True, check=False)
    if result.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {result.stderr.decode().strip()}")
    return result.stdout


def git(root: Path, *args: str) -> str:
    return git_bytes(root, *args).decode()


GITHUB_HOST = r"(?:ssh\.)?github\.com"
GITHUB_OR_ALIAS_HOST = rf"(?:{GITHUB_HOST}|github-[\w.-]+)"


def origin_pattern(ssh_host: str) -> re.Pattern[str]:
    return re.compile(
        rf"^(?:(?:https?|git)://(?:[^/@]*@)?{GITHUB_HOST}(?::\d+)?/"
        rf"|ssh://(?:[^/@]*@)?{ssh_host}(?::\d+)?/"
        rf"|[^/@:]+@{ssh_host}:)([^/:]+)/", re.I)


def origin_owner(root: Path, pattern: re.Pattern[str]) -> str | None:
    result = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"],
                            capture_output=True, text=True, check=False)
    match = pattern.match(result.stdout.strip())
    return match.group(1) if result.returncode == 0 and match else None


def github_owner(root: Path) -> str | None:
    """Classify the owner for complexity limits, including GitHub SSH account aliases."""
    return origin_owner(root, origin_pattern(GITHUB_OR_ALIAS_HOST))


def literal_github_owner(root: Path) -> str | None:
    """Classify the owner for hosted CI admission, excluding SSH aliases."""
    return origin_owner(root, origin_pattern(GITHUB_HOST))


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    if os.environ.get("HOST_CHECK_ACTIVE") != "1" and os.access(HOST_CHECK, os.X_OK):
        command = [HOST_CHECK, *command]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


GITLINK_MODE = "160000"  # a submodule's entry, which is a commit and not a file


def changed_paths(root: Path, base: str, head: str | None) -> list[str]:
    """Every changed or (for the working tree) untracked file outside node_modules, whatever its language."""
    fields = git(root, "diff", "--raw", "--no-renames", "--diff-filter=d", "-z", base,
                 *([head] if head else [])).split("\0")
    # -z prints ":<old mode> <new mode> <old id> <new id> <status>", then the path.
    files = [path for entry, path in zip(fields[0::2], fields[1::2]) if entry.split(" ")[1] != GITLINK_MODE]
    if head is None:
        files += git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return sorted({f for f in files if f and "node_modules/" not in f})


def changed_files(root: Path, base: str, head: str | None) -> list[str]:
    return [f for f in changed_paths(root, base, head) if language_of(f)]


EXEMPT_ATTRIBUTE = "complexity-exempt"


def exempt_files(root: Path, files: list[str], head: str | None = None) -> list[str]:
    """Return files marked complexity-exempt.

    Git reads .gitattributes from `head` (`--source`, Git 2.40+) or the working tree if omitted.
    Local .git/info/attributes overrides rules and core.attributesFile supplies defaults.
    """
    # With a revision, Git runs even for no files, so a Git without `check-attr --source` fails the run.
    if not files and not head:
        return []
    stdin = ("\0".join(files) + "\0").encode() if files else b""
    source = [f"--source={head}"] if head else []
    fields = git_bytes(root, "check-attr", *source, "-z", "--stdin", EXEMPT_ATTRIBUTE, stdin=stdin).decode().split("\0")
    # -z prints path, attribute, value triples.
    return [path for path, value in zip(fields[0::3], fields[2::3]) if value in ("set", "true")]


@dataclass
class FileChanges:
    """Head lines a revision touches in one file; `added` None means the whole file is new."""

    added: set[int] | None = field(default_factory=set)
    # A deletion sits between head line n and n + 1; n is kept (0 is before the first line).
    gaps: set[int] = field(default_factory=set)

    def adds_to(self, line: int, end_line: int) -> bool:
        """Whether an added or edited line (or a new file) falls in the span; deletions never do."""
        return self.added is None or any(line <= n <= end_line for n in self.added)

    def touches(self, line: int, end_line: int) -> bool:
        return self.adds_to(line, end_line) or any(line <= n < end_line for n in self.gaps)

    def add_hunk(self, row: str) -> None:
        match = HUNK.match(row)
        start, count = int(match.group(1)), int(match.group(2) or 1)
        if count:
            self.added.update(range(start, start + count))
        else:
            self.gaps.add(start)


HUNK = re.compile(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@")


def sources(root: Path, base: str, head: str | None) -> dict[str, str | None]:
    """Each changed path with the base path its content came from (itself unless renamed or copied; None if
    added, or if it replaces a symlink or submodule)."""
    fields = git(root, "diff", "-M", "--name-status", "-z", base, *([head] if head else [])).split("\0")
    found: dict[str, str | None] = {}
    index = 0
    while index + 1 < len(fields):
        status = fields[index][0]
        width = 2 if status in "RC" else 1
        paths = fields[index + 1:index + 1 + width]
        found[paths[-1]] = None if status in "AT" else paths[0]
        index += 1 + width
    return found


# --text: without it a path marked `-diff` or `binary` has no hunks, so no function in it counts as changed.
DIFF_FLAGS = ["diff", "-U0", "--text", "--no-color", "--no-ext-diff", "--no-textconv"]


def hunk_rows(diff: bytes) -> list[str]:
    # Only the ASCII hunk header is read, so a file in another encoding still diffs.
    return [row.decode(errors="replace") for row in diff.split(b"\n") if row.startswith(b"@@")]


def file_hunks(root: Path, base: str, head: str | None, source: str, path: str) -> list[str]:
    """The `@@` rows of the diff between exactly two files: `source` at base and `path` at head or on disk."""
    if head:
        return hunk_rows(git_bytes(root, *DIFF_FLAGS, f"{base}:{source}", f"{head}:{path}"))
    old = git_bytes(root, "show", f"{base}:{source}")
    with tempfile.TemporaryDirectory(prefix="revision-old-") as tmp:
        before = Path(tmp) / "before"
        before.write_bytes(old)
        # Run in the repository: --no-index reads .gitattributes (eol, clean filters) from the working directory.
        result = subprocess.run(["git", "-C", str(root), *DIFF_FLAGS, "--no-index", "--", str(before), str(root / path)],
                                capture_output=True, check=False)
    if result.returncode not in (0, 1):  # git diff --no-index exits 1 when the files differ
        sys.exit(f"git diff --no-index failed for {path}: {result.stderr.decode().strip()}")
    return hunk_rows(result.stdout)


def read_changes(root: Path, base: str, head: str | None, change: FileChanges, path: str, source: str | None) -> None:
    """Fill one file's changes; no `source` means it is added, so every line is new and nothing is diffed."""
    if source is None:
        change.added = None
        return
    for row in file_hunks(root, base, head, source, path):
        change.add_hunk(row)


def mark_untracked_new(root: Path, changes: dict[str, FileChanges]) -> None:
    for path in git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", *changes).split("\0"):
        if path in changes:
            changes[path].added = None


def diff_changes(root: Path, base: str, head: str | None, files: list[str]) -> dict[str, FileChanges]:
    """Each changed file's added lines and deletion points; untracked files (working tree) are wholly new."""
    changes: dict[str, FileChanges] = {path: FileChanges() for path in files}
    for path, source in sources(root, base, head).items():
        if path in changes:
            read_changes(root, base, head, changes[path], path, source)
    if head is None:
        mark_untracked_new(root, changes)
    return changes


def extract(root: Path, head: str, files: list[str], tree: Path) -> None:
    """Write files at head into tree through a scratch index: `git archive` leaves out `export-ignore` paths."""
    with tempfile.TemporaryDirectory(prefix="revision-index-") as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        subprocess.run(["git", "-C", str(root), "read-tree", head], env=env, capture_output=True, check=True)
        subprocess.run(["git", "-C", str(root), "checkout-index", "--force", "--ignore-skip-worktree-bits",
                        f"--prefix={tree.resolve()}/", "-z", "--stdin"],
                       input=b"".join(os.fsencode(f) + b"\0" for f in files), env=env, capture_output=True, check=True)


def materialize(root: Path, head: str | None, paths: list[str], tree: Path) -> None:
    if not paths:
        return
    if head:
        extract(root, head, paths, tree)
        return
    for path in paths:
        source, target = root / path, tree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("node_modules", ".eslintignore"))
        elif source.exists():
            shutil.copy2(source, target)


def read_file(root: Path, head: str | None, path: str) -> str | None:
    if head:
        result = subprocess.run(["git", "-C", str(root), "show", f"{head}:{path}"], capture_output=True, text=True)
        return result.stdout if result.returncode == 0 else None
    target = root / path
    return target.read_text(errors="replace") if target.exists() else None


def read_file_bytes(root: Path, head: str | None, path: str) -> bytes | None:
    if head:
        result = subprocess.run(["git", "-C", str(root), "show", f"{head}:{path}"], capture_output=True, check=False)
        return result.stdout if result.returncode == 0 else None
    try:
        return (root / path).read_bytes()
    except OSError:
        return None
