"""Install the pinned release binaries in binaries.json into ~/.local/bin.

    python3 binaries.py MANIFEST BACKUP [--apply] [--only NAME[,NAME...]]

Each entry names a GitHub repository, a release tag, and the sha256 of the
`<name>-<target>.tar.gz` asset for each target this fleet runs. The binary is
the archive's top-level `<name>`, or the entry's `member` path, where `{target}`
stands for the target. It unpacks to
~/.local/share/fleet/bin/<name>/<tag>/<name>, and ~/.local/bin/<name>
links to it, so changing the tag swaps the binary and keeps the old one for a
rollback. A file already at ~/.local/bin/<name> that is not this link (a
`cargo install`, a manual copy) moves to BACKUP first.

Prints one plan line per change, in bin/sync's format. A download whose
checksum differs from the manifest is refused and nothing is installed.
Public releases download directly over HTTPS; private releases (HTTP 401/403/404)
fall back to `gh release download` using GH_TOKEN or the signed-in gh session.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOME = Path.home()
BIN = HOME / ".local" / "bin"
STORE = HOME / ".local" / "share" / "fleet" / "bin"
FETCH_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 1
DOWNLOAD_TIMEOUT_SECONDS = 60
TARGETS = {
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Linux", "x86_64"): "x86_64-unknown-linux-gnu",
    ("Linux", "aarch64"): "aarch64-unknown-linux-gnu",
}


def say(verb: str, text: str) -> None:
    print(f"  {verb:<10} {text}", flush=True)


def short(path: Path) -> str:
    return f"~/{path.relative_to(HOME)}" if path.is_relative_to(HOME) else str(path)


def release_url(repo: str, tag: str, asset: str) -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    return f"{server}/{repo}/releases/download/{tag}/{asset}"


def download_once(repo: str, tag: str, asset: str, archive: Path) -> bool:
    """One direct HTTPS attempt; returns False when gh fallback should run."""
    try:
        with urllib.request.urlopen(release_url(repo, tag, asset), timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
            archive.write_bytes(response.read())
        return True
    except urllib.error.HTTPError as error:
        if error.code in (401, 403, 404):
            return False
        if error.code < 500:
            raise SystemExit(f"{repo} {tag} {asset}: download failed: {error}") from error
        raise


def download_direct(repo: str, tag: str, asset: str, archive: Path) -> bool:
    """Download a public release asset directly over HTTPS with retries. Returns False for gh fallback."""
    last_error: Exception | None = None
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            return download_once(repo, tag, asset, archive)
        except (OSError, http.client.HTTPException) as error:
            last_error = error
        if attempt < FETCH_ATTEMPTS:
            time.sleep(RETRY_BACKOFF_SECONDS * 2 ** (attempt - 1))
    raise SystemExit(f"{repo} {tag} {asset}: download failed: {last_error}")


def download_via_gh(repo: str, tag: str, asset: str, archive: Path) -> None:
    fetched = subprocess.run(["gh", "release", "download", tag, "--repo", repo, "--pattern", asset,
                              "--output", str(archive), "--clobber"], capture_output=True, text=True)
    if fetched.returncode != 0:
        raise SystemExit(f"{repo} {tag} {asset}: gh release download failed: {fetched.stderr.strip()}")


def download(repo: str, tag: str, asset: str, expected: str, into: Path) -> Path:
    archive = into / "asset.tar.gz"
    if not download_direct(repo, tag, asset, archive):
        download_via_gh(repo, tag, asset, archive)
    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit(f"{repo} {tag} {asset}: sha256 {actual} does not match binaries.json ({expected})")
    return archive


def unpack(archive: Path, path: str, destination: Path) -> None:
    with tarfile.open(archive) as tar:
        member = tar.getmember(path)
        if not member.isfile():
            raise SystemExit(f"{archive}: {path} is not a regular file")
        source = tar.extractfile(member)
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_suffix(".partial")
        with open(partial, "wb") as out:
            shutil.copyfileobj(source, out)
        partial.chmod(0o755)
        partial.replace(destination)


def retire(path: Path, backup: Path) -> None:
    destination = backup / path.relative_to(HOME)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), destination)


def is_occupied(link: Path) -> bool:
    return link.exists() or link.is_symlink()


def clear_link(link: Path, backup: Path, apply: bool) -> None:
    if not is_occupied(link):
        return
    say("replace", short(link))
    if apply:
        retire(link, backup)


def binary_path(name: str, entry: dict) -> Path:
    return STORE / name / entry["tag"] / name


def needs_install(name: str, entry: dict) -> bool:
    binary = binary_path(name, entry)
    link = BIN / name
    return not (link.is_symlink() and link.readlink() == binary and binary.exists())


def fetch_binary(name: str, entry: dict, target: str) -> None:
    binary = binary_path(name, entry)
    if not binary.exists():
        asset = f"{name}-{target}.tar.gz"
        member = entry.get("member", name).replace("{target}", target)
        with tempfile.TemporaryDirectory() as scratch:
            unpack(download(entry["repo"], entry["tag"], asset, entry["sha256"][target], Path(scratch)), member, binary)


def finish_install(name: str, entry: dict, target: str, backup: Path, apply: bool) -> None:
    binary = binary_path(name, entry)
    link = BIN / name
    clear_link(link, backup, apply)
    say("binary", f"{name} {entry['tag']} ({target})")
    if not apply:
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(binary)


def only_chunk(arg: str, args: Iterator[str]) -> str:
    if arg == "--only":
        return next(args, "")
    return arg.split("=", 1)[1] if arg.startswith("--only=") else ""


def parse_only(argv: list[str]) -> set[str] | None:
    args = iter(argv)
    raw = [only_chunk(arg, args) for arg in args]
    selected = {item for chunk in raw for item in chunk.split(",") if item}
    return selected or None


def select_pending(manifest: dict, only: set[str] | None, target: str) -> list[tuple[str, dict]]:
    entries = manifest["binaries"].items()
    chosen = [(name, entry) for name, entry in entries if only is None or name in only]
    pending: list[tuple[str, dict]] = []
    for name, entry in chosen:
        if target not in entry["sha256"]:
            say("warning", f"{name} {entry['tag']} has no {target} build; skipping")
        elif needs_install(name, entry):
            pending.append((name, entry))
    return pending


def fetch_all(pending: list[tuple[str, dict]], target: str) -> None:
    if len(pending) <= 1:
        for name, entry in pending:
            fetch_binary(name, entry, target)
        return
    with ThreadPoolExecutor(len(pending)) as pool:
        list(pool.map(lambda item: fetch_binary(item[0], item[1], target), pending))


def main(argv: list[str]) -> int:
    manifest, backup, apply = json.loads(Path(argv[0]).read_text()), Path(argv[1]), "--apply" in argv
    target = TARGETS.get((platform.system(), platform.machine()))
    if target is None:
        say("warning", f"no release target for {platform.system()} {platform.machine()}; skipping binaries")
        return 0
    pending = select_pending(manifest, parse_only(argv[2:]), target)
    if apply:
        fetch_all(pending, target)
    for name, entry in pending:
        finish_install(name, entry, target, backup, apply)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
