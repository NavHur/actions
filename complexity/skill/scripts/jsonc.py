"""Read JSONC, the JSON with comments and trailing commas that oxlint configs are written in."""

from __future__ import annotations

import json
import re

LINE_END = re.compile("[\n\r]")


def strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments outside strings, then trailing commas."""
    out, i = [], 0
    while i < len(text):
        token, i = jsonc_token(text, i)
        out.append(token)
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def jsonc_token(text: str, start: int) -> tuple[str, int]:
    if text[start] == '"':
        end = quoted_end(text, start)
        return text[start:end], end
    if text.startswith("//", start):
        end = LINE_END.search(text, start)
        return "", end.start() if end else len(text)
    if text.startswith("/*", start):
        return "", block_comment_end(text, start)
    return text[start], start + 1


def block_comment_end(text: str, start: int) -> int:
    end = text.find("*/", start + 2)
    if end < 0:
        raise json.JSONDecodeError("Unterminated block comment", text, start)
    return end + 2


def quoted_end(text: str, start: int) -> int:
    i = start + 1
    while i < len(text):
        if text[i] == '"':
            return i + 1
        i += 2 if text[i] == "\\" else 1
    return i
