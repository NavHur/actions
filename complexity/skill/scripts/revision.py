"""The revision being measured: the files and lines it changes, their contents, and a temporary copy to run tools on."""

from __future__ import annotations

import errno
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tokenize
from codecs import BOM_UTF8
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

HOST_CHECK = os.path.expanduser("~/.local/bin/host-check")
LANGUAGES = {
    "js": {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".svelte", ".vue", ".astro"},
    "python": {".py", ".pyw"},
    "gdscript": {".gd"},
    "php": {".php"},
    "rust": {".rs"},
}


PYTHON_COMMAND = re.compile(r"(?:\S*/)?(?:(?:python|pypy)[\d.]*t?|uv(?: -\S+)* run)(?!\S)")
ENV_SPLIT_STRING = re.compile(r"^(?:-[i0v]*S|--split-string=?)")
# The `env` options that take the next word as their value.
ENV_TAKES_VALUE = re.compile(r"-[i0v]*[uCa]|--(?:unset|chdir|argv0)")
# Quoted text and other escapes are `kept`. The rest is an unquoted `\_` separator, a `\c` that ends the string,
# or a comment that starts a word.
ENV_SPACING = re.compile(r"""(?P<kept>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|\\[^_c])|\\_(?:#.*)?|\\c.*|(?<!\S)#.*""")


def language_of(path: str) -> str | None:
    """The language a file's suffix names; `python_scripts` finds the Python files without one."""
    suffix = PurePosixPath(path).suffix
    return next((name for name, suffixes in LANGUAGES.items() if suffix in suffixes), None)


def git_bytes(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    result = subprocess.run(["git", "-C", str(root), *args], input=stdin, capture_output=True, check=False)
    if result.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {result.stderr.decode().strip()}")
    return result.stdout


def git(root: Path, *args: str) -> str:
    """Git's output as text, in which a path that is not UTF-8 still names its file."""
    return os.fsdecode(git_bytes(root, *args))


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
SYMLINK_MODE = "120000"
EXECUTABLE_MODE = "100755"


def holds_no_code(raw_entry: str) -> bool:
    """A submodule or a symlink. A link has no code of its own: its target is measured when the target changes."""
    # --raw prints ":<old mode> <new mode> <old id> <new id> <status>".
    return raw_entry.split(" ")[1] in (GITLINK_MODE, SYMLINK_MODE)


def untracked_files(root: Path) -> list[str]:
    others = git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    # A trailing slash is a nested repository.
    return [path for path in others if not path.endswith("/") and not (root / path).is_symlink()]


def in_node_modules(path: str) -> bool:
    return "node_modules" in PurePosixPath(path).parts


def changed_paths(root: Path, base: str, head: str | None) -> list[str]:
    """Every changed or (for the working tree) untracked file outside node_modules, whatever its language."""
    fields = git(root, "diff", "--raw", "--no-renames", "--diff-filter=d", "-z", base,
                 *([head] if head else [])).split("\0")
    # -z prints each entry, then its path.
    files = [path for entry, path in zip(fields[0::2], fields[1::2]) if not holds_no_code(entry)]
    if head is None:
        files += untracked_files(root)
    return sorted({f for f in files if f and not in_node_modules(f)})


def changed_files(root: Path, base: str, head: str | None) -> list[str]:
    paths = changed_paths(root, base, head)
    scripts = python_scripts(root, head, [path for path in paths if not PurePosixPath(path).suffix])
    return [path for path in paths if language_of(path) or path in scripts]


def python_scripts(root: Path, head: str | None, paths: list[str]) -> set[str]:
    """The files among `paths` whose shebang runs Python."""
    if not paths:
        return set()
    if head:
        entries = tree_entries(root, head)
        contents = read_blobs(root, [entries[path][1] for path in paths])
    else:
        contents = [first_line(root / path) for path in paths]
    return {path for path, content in zip(paths, contents) if runs_python(content)}


def runs_python(content: bytes) -> bool:
    """Whether the first line is a shebang that runs Python, directly or through `env`."""
    line = content.split(b"\n", 1)[0]
    if not line.startswith(b"#!"):
        return False
    text = line[2:].decode(errors="replace").strip()
    words = text.split()
    if words and PurePosixPath(words[0]).name == "env":
        words = env_command(text.removeprefix(words[0]))
    return bool(PYTHON_COMMAND.match(" ".join(words)))


def keep_or_space(match: re.Match[str]) -> str:
    return match["kept"] or " "


def env_command(arguments: str) -> list[str]:
    """The command that follows `env`'s options and assignments, with its arguments; empty if quoting is broken."""
    try:
        words = iter(shlex.split(ENV_SPACING.sub(keep_or_space, arguments)))
    except ValueError:
        return []
    for word in words:
        word = ENV_SPLIT_STRING.sub("", word)
        if ENV_TAKES_VALUE.fullmatch(word):
            next(words, None)
        elif word and not word.startswith("-") and "=" not in word:
            return [word, *words]
    return []


def first_line(path: Path) -> bytes:
    """An unreadable file raises, so it cannot pass as having no shebang."""
    with path.open("rb") as script:
        return script.readline()


EXEMPT_ATTRIBUTE = "complexity-exempt"


def exempt_files(root: Path, files: list[str], head: str | None = None) -> list[str]:
    """Return files marked complexity-exempt.

    Git reads .gitattributes from `head` (`--source`, Git 2.40+) or the working tree if omitted.
    Local .git/info/attributes overrides rules and core.attributesFile supplies defaults.
    """
    # With a revision, Git runs even for no files, so a Git without `check-attr --source` fails the run.
    if not files and not head:
        return []
    stdin = os.fsencode("\0".join(files) + "\0") if files else b""
    source = [f"--source={head}"] if head else []
    output = git_bytes(root, "check-attr", *source, "-z", "--stdin", EXEMPT_ATTRIBUTE, stdin=stdin)
    fields = os.fsdecode(output).split("\0")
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
    # No deletions: one still on disk is untracked, and its base entry may be a submodule.
    fields = git(root, "diff", "-M", "--name-status", "--diff-filter=d", "-z", base,
                 *([head] if head else [])).split("\0")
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
    # The scorer numbers converted lines, and a codec such as unicode_escape moves them.
    converted = converted_python(root, head, path)
    if converted is not None:
        old = git_bytes(root, "show", f"{base}:{source}")
        with tempfile.TemporaryDirectory(prefix="revision-new-") as tmp:
            after = Path(tmp) / "after"
            after.write_bytes(converted)
            return hunks_against(Path(tmp), utf8_or_none(old) or old, after)
    if head:
        return hunk_rows(git_bytes(root, *DIFF_FLAGS, f"{base}:{source}", f"{head}:{path}"))
    # --no-index reads .gitattributes (eol, clean filters) from the repository it runs in.
    return hunks_against(root, git_bytes(root, "show", f"{base}:{source}"), root / path)


def converted_python(root: Path, head: str | None, path: str) -> bytes | None:
    """A Python file's content as UTF-8 where that differs from its bytes; None for any other file."""
    if language_of(path) not in (None, "python"):  # no suffix: a script
        return None
    content = read_file_bytes(root, head, path)
    converted = None if content is None else utf8_or_none(content)
    return None if converted == content else converted


def utf8_or_none(content: bytes) -> bytes | None:
    try:
        return as_utf8("python", content)
    except (SyntaxError, LookupError, UnicodeError):
        return None


def hunks_against(cwd: Path, old: bytes, after: Path) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="revision-old-") as tmp:
        before = Path(tmp) / "before"
        before.write_bytes(old)
        result = subprocess.run(["git", "-C", str(cwd), *DIFF_FLAGS, "--no-index", "--", str(before), str(after)],
                                capture_output=True, check=False)
    if result.returncode not in (0, 1):  # git diff --no-index exits 1 when the files differ
        sys.exit(f"git diff --no-index failed for {after}: {result.stderr.decode().strip()}")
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


def tree_entries(root: Path, head: str) -> dict[str, tuple[str, bytes]]:
    """Each path at head with its mode and object id."""
    found = {}
    for record in git_bytes(root, "ls-tree", "-r", "-z", "--full-tree", head).split(b"\0")[:-1]:
        metadata, path = record.split(b"\t", 1)
        mode, _, oid = metadata.split()
        found[os.fsdecode(path)] = (mode.decode(), oid)
    return found


def read_blobs(root: Path, oids: list[bytes]) -> list[bytes]:
    output = git_bytes(root, "cat-file", "--batch", stdin=b"".join(oid + b"\n" for oid in oids))
    blobs, start = [], 0
    for _ in oids:
        end = output.index(b"\n", start)
        header = output[start:end].split()
        if len(header) != 3:  # "<id> missing", with exit status 0
            sys.exit(f"git cat-file --batch failed: {output[start:end].decode()}")
        start, size = end + 1, int(header[2])
        blobs.append(output[start:start + size])
        start += size + 1
    return blobs


def extract(root: Path, head: str, files: list[str], tree: Path) -> None:
    """Write the files' committed bytes at head into tree. A checkout or `git archive` would apply attributes
    (`working-tree-encoding`, `export-ignore`) that can hide a function from the analyzers."""
    entries = tree_entries(root, head)
    for path, content in zip(files, read_blobs(root, [entries[path][1] for path in files])):
        target, mode = tree / path, entries[path][0]
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == SYMLINK_MODE:
            target.symlink_to(os.fsdecode(content))
            continue
        target.write_bytes(content)
        if mode == EXECUTABLE_MODE:
            target.chmod(0o755)


def points_nowhere(path: Path) -> bool:
    """A dangling or looping symlink. An unreadable target is neither: copying it still fails."""
    if not path.is_symlink():
        return False
    try:
        path.stat()
    except OSError as error:
        return error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)
    return False


def left_out(directory: str, names: list[str]) -> set[str]:
    """The entries `copytree` skips. Its `ignore_dangling_symlinks` resolves a relative link from the process's
    working directory, so it would skip working links."""
    dangling = {name for name in names if points_nowhere(Path(directory, name))}
    return dangling | shutil.ignore_patterns("node_modules", ".eslintignore")(directory, names)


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
            shutil.copytree(source, target, dirs_exist_ok=True, ignore=left_out)
        elif source.exists():
            shutil.copy2(source, target)


def replace_file(path: Path, content: bytes) -> None:
    path.unlink(missing_ok=True)  # a copy of a read-only file is read-only too
    path.write_bytes(content)


def python_encoding(content: bytes) -> str:
    """The declared encoding, read from an ASCII view of the first two lines: `detect_encoding` in Python 3.12 and
    3.13 rejects a non-ASCII byte there that the compiler accepts."""
    mark = BOM_UTF8 if content.startswith(BOM_UTF8) else b""
    lines = content.removeprefix(BOM_UTF8).split(b"\n", 2)[:2]
    view = mark + re.sub(rb"[^\x00-\x7f]", b"?", b"\n".join(lines))
    return tokenize.detect_encoding(io.BytesIO(view).readline)[0]


def as_utf8(language: str, content: bytes) -> bytes:
    """The content as its compiler reads it, in the scorers' encoding: UTF-8 without a byte-order
    mark. Python that cannot be decoded raises SyntaxError, LookupError or UnicodeError."""
    if language == "php":  # PHP reads bytes, whatever their encoding
        return content.decode(errors="replace").encode()
    if language != "python":
        return content.removeprefix(BOM_UTF8)
    return content.decode(python_encoding(content)).encode()


def stage_utf8_names(tree: Path, paths: list[str]) -> dict[str, str]:
    """Rename copies whose names are not UTF-8, which the scorers reject. Returns each path by its name in tree."""
    names = {}
    for index, path in enumerate(paths):
        name = os.fsencode(path).decode(errors="replace")
        if name != path:
            name = str(PurePosixPath(name).with_name(f"{index}~{PurePosixPath(name).name}"))
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / path).rename(tree / name)
        names[name] = path
    return names


def rewrite_copy(language: str, copy: Path) -> str | None:
    """Apply `as_utf8`; why, if it fails."""
    if not copy.exists():
        return None
    content = copy.read_bytes()
    try:
        converted = as_utf8(language, content)
    except (SyntaxError, LookupError, UnicodeError) as error:
        return str(error)
    if converted != content:
        replace_file(copy, converted)
    return None


def copy_utf8(root: Path, head: str | None, language: str, paths: list[str],
              tree: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Copy one language's files into tree, rewritten as its scorer reads them: contents by `as_utf8`, names by
    `stage_utf8_names`. Returns the paths to score by their names in tree, and why the others cannot be decoded."""
    materialize(root, head, paths, tree)
    errors = {path: rewrite_copy(language, tree / path) for path in paths}
    undecodable = {path: error for path, error in errors.items() if error is not None}
    return stage_utf8_names(tree, [path for path in paths if path not in undecodable]), undecodable


def read_file(root: Path, head: str | None, path: str) -> str | None:
    if head:
        result = subprocess.run(["git", "-C", str(root), "show", f"{head}:{path}"],
                                capture_output=True, text=True, errors="replace")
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
