"""Print the commit that file-size and complexity compare this event's change with.

Usage: push_base.py, in the checkout, with BASE set to the pull request's base or the commit a push replaced.

A pull request keeps BASE. The commit a push replaced may have failed these checks, or its run may have been
cancelled, so a push is compared with the newest ancestor whose push run of the same workflow passed.
Only the commit goes to stdout; messages and annotations go to stderr.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator

NO_COMMIT = "0" * 40
API_TIMEOUT_SECONDS = 30
RUNS_PER_PAGE = 100  # GitHub's maximum; the wanted run is nearly always among the first few
MAX_SEARCH_RESULTS = 1000  # GitHub returns no more than this for a filtered run search


class RunsUnreadable(Exception):
    """The job's token may not list this repository's workflow runs."""


def is_rate_limit(error: urllib.error.HTTPError) -> bool:
    """Whether GitHub refused the request for its rate, which it can also answer with a 403."""
    if error.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in error.headers:
        return True
    return b"rate limit" in error.read().lower()


def api_request(url: str) -> dict:
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}
    )
    with urllib.request.urlopen(request, timeout=API_TIMEOUT_SECONDS) as response:
        return json.load(response)


def fetch_runs(url: str) -> list[dict]:
    try:
        return api_request(url)["workflow_runs"]
    except urllib.error.HTTPError as error:
        # How GitHub refuses a token without `actions: read`.
        if error.code == 404 or (error.code == 403 and not is_rate_limit(error)):
            raise RunsUnreadable(str(error)) from error
        raise


def compare_is_ancestor(commit: str, head: str) -> bool:
    """Whether `commit` is a strict ancestor of `head` on GitHub, for shallow checkouts lacking history."""
    repository = f"{os.environ['GITHUB_API_URL']}/repos/{os.environ['GITHUB_REPOSITORY']}"
    url = f"{repository}/compare/{urllib.parse.quote(commit)}...{urllib.parse.quote(head)}?per_page=1"
    try:
        return api_request(url).get("status") == "ahead"
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        if error.code == 403 and not is_rate_limit(error):
            raise RunsUnreadable(str(error)) from error
        raise


def passing_commits() -> Iterator[str]:
    """The commits of this workflow's passing push runs on this branch, newest first, a page at a time."""
    # GITHUB_WORKFLOW_REF is owner/repo/.github/workflows/<file>@<ref>, and <file> may contain an @.
    workflow = os.environ["GITHUB_WORKFLOW_REF"].removesuffix(f"@{os.environ['GITHUB_REF']}").rsplit("/", 1)[1]
    query = urllib.parse.urlencode(
        {"branch": os.environ["GITHUB_REF_NAME"], "event": "push", "status": "success", "per_page": RUNS_PER_PAGE}
    )
    repository = f"{os.environ['GITHUB_API_URL']}/repos/{os.environ['GITHUB_REPOSITORY']}"
    url = f"{repository}/actions/workflows/{urllib.parse.quote(workflow)}/runs?{query}"
    # Page numbers, not the Link header, so the token only goes to GITHUB_API_URL.
    for page in range(1, MAX_SEARCH_RESULTS // RUNS_PER_PAGE + 1):
        runs = fetch_runs(f"{url}&page={page}")
        yield from (run["head_sha"] for run in runs)
        if len(runs) < RUNS_PER_PAGE:
            return


def git_answers_yes(*args: str) -> bool:
    """Exit status 0 is yes and 1 is no. Any other status stops the step with git's message."""
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if result.returncode not in (0, 1):
        sys.exit(f"git {' '.join(args)} failed with status {result.returncode}: {result.stderr.strip()}")
    return result.returncode == 0


def is_shallow_repo() -> bool:
    result = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], capture_output=True, text=True, check=True)
    return result.stdout.strip() == "true"


def is_earlier(commit: str, head: str, shallow: bool = False) -> bool:
    """Whether `commit` is an ancestor of HEAD. A commit that a force push dropped may not be in the checkout."""
    if commit == head:
        return False
    if git_answers_yes("cat-file", "-e", commit) and git_answers_yes("merge-base", "--is-ancestor", commit, "HEAD"):
        return True
    if shallow and "GITHUB_API_URL" in os.environ:
        return compare_is_ancestor(commit, head)
    return False


def last_passing_commit() -> str | None:
    # A rerun can be older than the newest passing run, so take the newest one behind HEAD.
    head = subprocess.run(["git", "rev-parse", "HEAD"], stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
    shallow = is_shallow_repo()
    return next((commit for commit in passing_commits() if is_earlier(commit, head, shallow)), None)


def warn(message: str) -> None:
    print(f"::warning title=push base::{message}", file=sys.stderr)


def push_base(replaced: str) -> str:
    try:
        passing = last_passing_commit()
    except RunsUnreadable as error:
        warn(
            "Comparing only with the commit this push replaced, so an earlier push that failed is not rechecked. "
            f"Give this job `actions: read` to compare with the last passing one. ({error})"
        )
        return replaced
    if passing is None:
        warn(
            "No earlier passing push run of this workflow is available in this checkout. Comparing with the "
            f"replaced commit {replaced}, so earlier failures may be skipped. Check out with `fetch-depth: 0`."
        )
        return replaced
    print(f"comparing with {passing}, the last commit whose push run passed", file=sys.stderr)
    return passing


def main() -> None:
    base = os.environ.get("BASE", "")
    replaces_a_commit = base not in ("", NO_COMMIT)
    on_a_branch = os.environ.get("GITHUB_REF_TYPE") == "branch"
    if os.environ.get("GITHUB_EVENT_NAME") == "push" and on_a_branch and replaces_a_commit:
        base = push_base(base)
    print(base)


if __name__ == "__main__":
    main()
