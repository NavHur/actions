"""Fail when a Python conditional expression nests inside another (`a if b else (c if d else e)`).

Usage: python3 lint/nested_conditional.py [FILE...]  (default: every tracked *.py file)

No ruff rule covers this, so `make lint` runs it next to `ruff check`.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys


class NestedConditionals(ast.NodeVisitor):
    """Collects every conditional expression found inside another one."""

    def __init__(self) -> None:
        self.depth = 0
        self.found: list[ast.IfExp] = []

    def visit_IfExp(self, node: ast.IfExp) -> None:
        if self.depth:
            self.found.append(node)
        self.depth += 1
        self.generic_visit(node)
        self.depth -= 1

    def _fresh_scope(self, node: ast.AST) -> None:
        """A lambda, comprehension, or call separates conditionals, as in ESLint's `no-nested-ternary`."""
        outer, self.depth = self.depth, 0
        self.generic_visit(node)
        self.depth = outer

    visit_Lambda = visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_Call = _fresh_scope


def nested_conditionals(source: bytes, filename: str) -> list[str]:
    """One `file:line:col` message per conditional expression nested inside another."""
    visitor = NestedConditionals()
    visitor.visit(ast.parse(source, filename))
    return [
        f"{filename}:{node.lineno}:{node.col_offset + 1}: conditional expression nested inside another; "
        "use an if statement or a named helper"
        for node in visitor.found
    ]


def tracked_python_files() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z", "*.py"], capture_output=True, check=True).stdout
    return [path for path in os.fsdecode(listed).split("\0") if path]


def main(argv: list[str]) -> int:
    messages = []
    for path in argv or tracked_python_files():
        with open(path, "rb") as file:
            messages += nested_conditionals(file.read(), path)
    for message in messages:
        print(message)
    return 1 if messages else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
