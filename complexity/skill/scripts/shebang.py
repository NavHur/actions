"""Whether a script's shebang line runs Python."""

from __future__ import annotations

import re
import shlex
from pathlib import PurePosixPath

PYTHON_COMMAND = re.compile(r"(?:\S*/)?(?:(?:python|pypy)[\d.]*t?|uv(?: -\S+)* run)(?!\S)")
ENV_SPLIT_STRING = re.compile(r"^(?:-[i0v]*S|--split-string=?)")
# The `env` options that take the next word as their value.
ENV_TAKES_VALUE = re.compile(r"-[i0v]*[uCa]|--(?:unset|chdir|argv0)")
# Quoted text and other escapes are `kept`. The rest is an unquoted `\_` separator, a `\c` that ends the string,
# or a comment that starts a word.
ENV_SPACING = re.compile(r"""(?P<kept>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|\\[^_c])|\\_(?:#.*)?|\\c.*|(?<!\S)#.*""")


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
