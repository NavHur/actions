"""Compare two pbp-complexity executables on every tracked source file.

Run from anywhere inside the repository: python3 crates/pbp-complexity/compare.py BEFORE AFTER
Both executables run from the repository root and see the same working-tree files,
including deliberately invalid fixtures.
The comparison includes stdout bytes, stderr bytes, and exit status, also for CLI errors.
"""

import argparse
from pathlib import Path
import subprocess


LANGUAGES = {"python": ".py", "php": ".php", "rust": ".rs"}


def repository_root():
    return subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()


def run(binary, arguments, root):
    result = subprocess.run([str(binary), *arguments], capture_output=True, cwd=root)
    return result.returncode, result.stdout, result.stderr


def cases(root):
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    for language, extension in LANGUAGES.items():
        paths = [path for path in tracked if path.endswith(extension)]
        yield f"{language}: {len(paths)} files", [language, *paths]
    yield "missing language", []
    yield "unknown language", ["unknown"]
    yield "missing file", ["python", "does-not-exist.py"]
    yield "empty report", ["rust"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    root = repository_root()
    failures = 0
    for label, arguments in cases(root):
        identical = run(args.before.resolve(), arguments, root) == run(args.after.resolve(), arguments, root)
        print(f"{'PASS' if identical else 'FAIL'} {label}")
        failures += not identical
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
