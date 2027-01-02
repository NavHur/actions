"""Ensure BASE and merge-base(BASE, HEAD) are available locally for shallow or partial checkouts.

Usage: ensure_base.py, in the checkout, with BASE set (and optional GH_TOKEN for private remotes).

On a full clone (`fetch-depth: 0`), `git merge-base BASE HEAD` already succeeds and this exits
immediately with zero network calls. On a shallow clone (`fetch-depth: 1`), it fetches only the
missing commit/tree history with `--filter=blob:none` (falling back to a regular fetch when the
remote does not support partial clone filters), then pre-fetches the blobs of files changed
between merge-base and HEAD so later steps can run without network credentials or GH_TOKEN.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys

NO_COMMIT = "0" * 40
ZERO_OID = "0" * 40
DEEPEN_STEPS = (8, 32, 128, 512)
FETCH_BATCH = 500
GITLINK_MODE = "160000"


def git(
    *args: str, env: dict[str, str] | None = None, stdin: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], input=stdin, capture_output=True, check=False, env=env)


def merge_base(base: str) -> str | None:
    result = git("merge-base", base, "HEAD")
    return result.stdout.decode().strip() if result.returncode == 0 else None


def is_shallow() -> bool:
    result = git("rev-parse", "--is-shallow-repository")
    return result.returncode == 0 and result.stdout.decode().strip() == "true"


def is_promisor() -> bool:
    result = git("config", "--bool", "--get", "remote.origin.promisor")
    return result.returncode == 0 and result.stdout.decode().strip() == "true"


def has_auth_header(server: str) -> bool:
    key = f"http.{server}/.extraheader"
    return git("config", "--get-all", key).returncode == 0


def fetch_env() -> dict[str, str]:
    """Build a git env with GH_TOKEN auth only when origin points at GITHUB_SERVER_URL and has no header."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    token = env.pop("GH_TOKEN", "")
    if not token:
        return env
    origin = git("remote", "get-url", "origin")
    server = env.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    if origin.returncode != 0 or not origin.stdout.decode().strip().startswith(f"{server}/"):
        return env
    if has_auth_header(server):
        return env
    encoded = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = f"http.{server}/.extraheader"
    env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {encoded}"
    return env


def head_ref() -> str:
    """The remote ref or commit SHA representing the checked-out HEAD."""
    github_ref = os.environ.get("GITHUB_REF", "")
    if github_ref.startswith("refs/"):
        return github_ref
    return git("rev-parse", "HEAD").stdout.decode().strip()


def filter_rejected(stderr: bytes) -> bool:
    text = stderr.decode(errors="replace").lower()
    return "filter" in text or "does not support" in text


def run_fetch(args: list[str], env: dict[str, str], use_filter: bool) -> tuple[bool, bool]:
    """Run git fetch; returns (succeeded, filter_supported). Falls back without filter if remote rejects it."""
    prefix = ["fetch", "--no-tags", "--no-write-fetch-head"]
    if use_filter:
        filtered = git(*prefix, "--filter=blob:none", *args, env=env)
        if filtered.returncode == 0 or not filter_rejected(filtered.stderr):
            return filtered.returncode == 0, True
    plain = git(*prefix, *args, env=env)
    return plain.returncode == 0, False


def fetch_history(base: str, env: dict[str, str]) -> str | None:
    """Fetch minimal history until merge-base(base, HEAD) exists locally."""
    ref = head_ref()
    use_filter = True
    # Pull-request synthetic merge commits put BASE at HEAD^1; depth=2 gets it in one round trip.
    _, use_filter = run_fetch(["--depth=2", "origin", ref], env, use_filter)
    if found := merge_base(base):
        return found
    _, use_filter = run_fetch(["--depth=1", "origin", base], env, use_filter)
    if found := merge_base(base):
        return found
    for depth in DEEPEN_STEPS:
        _, use_filter = run_fetch([f"--deepen={depth}", "origin", ref, base], env, use_filter)
        if found := merge_base(base):
            return found
    run_fetch(["--unshallow", "origin"], env, use_filter)
    return merge_base(base)


def add_entry_blobs(entry: bytes, oids: set[str]) -> None:
    if not entry.startswith(b":"):
        return
    parts = entry.decode().split()
    old_mode, new_mode, old_oid, new_oid = parts[0].lstrip(":"), parts[1], parts[2], parts[3]
    if old_mode != GITLINK_MODE and old_oid != ZERO_OID:
        oids.add(old_oid)
    if new_mode != GITLINK_MODE and new_oid != ZERO_OID:
        oids.add(new_oid)


def changed_blobs(base: str) -> list[str]:
    """Blob OIDs for files added, deleted, modified, or type-changed between base and HEAD."""
    result = git("diff", "--raw", "--no-abbrev", "--no-renames", "--diff-filter=ADMT", "-z", base, "HEAD")
    if result.returncode != 0:
        return []
    oids: set[str] = set()
    for entry in result.stdout.split(b"\0")[0::2]:
        add_entry_blobs(entry, oids)
    return sorted(oids)


def missing_oids(oids: list[str]) -> list[str]:
    if not oids:
        return []
    stdin = ("\n".join(oids) + "\n").encode()
    result = git("rev-list", "--objects", "--missing=print", "--no-walk", "--stdin", stdin=stdin)
    if result.returncode != 0:
        return oids
    return [line[1:] for line in result.stdout.decode().splitlines() if line.startswith("?")]


def prefetch_diff_blobs(base: str, env: dict[str, str]) -> None:
    """Batch-fetch missing blobs needed by file-size and complexity before dropping GH_TOKEN."""
    needed = missing_oids(changed_blobs(base))
    for start in range(0, len(needed), FETCH_BATCH):
        chunk = needed[start : start + FETCH_BATCH]
        git("fetch", "--no-tags", "--no-write-fetch-head", "origin", *chunk, env=env)


def ensure_base(base: str) -> None:
    found = merge_base(base)
    promisor = is_promisor()
    if found is not None and not promisor:
        return
    env = fetch_env()
    if found is None and is_shallow():
        found = fetch_history(base, env)
        promisor = is_promisor()
    if found is not None and promisor:
        prefetch_diff_blobs(found, env)


def main() -> int:
    base = os.environ.get("BASE", "")
    if base not in ("", NO_COMMIT):
        ensure_base(base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
