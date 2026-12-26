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

NO_COMMIT = "0" * 40
API_TIMEOUT_SECONDS = 30
RUNS_PER_PAGE = 100  # GitHub's maximum; the wanted run is nearly always among the first few
# How GitHub refuses a token without `actions: read`.
REFUSED = (403, 404)


class RunsUnreadable(Exception):
    """The job's token may not list this repository's workflow runs."""


def passing_commits() -> list[str]:
    """The commits of this workflow's passing push runs on this branch, newest first."""
    # GITHUB_WORKFLOW_REF is owner/repo/.github/workflows/<file>@<ref>.
    workflow = os.environ["GITHUB_WORKFLOW_REF"].split("@")[0].rsplit("/", 1)[1]
    query = urllib.parse.urlencode(
        {"branch": os.environ["GITHUB_REF_NAME"], "event": "push", "status": "success", "per_page": RUNS_PER_PAGE}
    )
    repository = f"{os.environ['GITHUB_API_URL']}/repos/{os.environ['GITHUB_REPOSITORY']}"
    request = urllib.request.Request(
        f"{repository}/actions/workflows/{urllib.parse.quote(workflow)}/runs?{query}",
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT_SECONDS) as response:
            runs = json.load(response)["workflow_runs"]
    except urllib.error.HTTPError as error:
        if error.code in REFUSED:
            raise RunsUnreadable(str(error)) from error
        raise
    return [run["head_sha"] for run in runs]


def is_earlier(commit: str, head: str) -> bool:
    """Whether `commit` is an ancestor of HEAD. A commit that a force push dropped may not be in the checkout."""
    command = ["git", "merge-base", "--is-ancestor", commit, "HEAD"]
    return commit != head and subprocess.run(command, capture_output=True, check=False).returncode == 0


def last_passing_commit() -> str | None:
    # A rerun can be older than the newest passing run, so take the newest one behind HEAD.
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    return next((commit for commit in passing_commits() if is_earlier(commit, head)), None)


def push_base(replaced: str) -> str:
    try:
        passing = last_passing_commit()
    except RunsUnreadable as error:
        print(
            "::warning title=checks::Comparing only with the commit this push replaced, so an earlier push that "
            f"failed is not rechecked. Give this job `actions: read` to compare with the last passing one. ({error})",
            file=sys.stderr,
        )
        return replaced
    if passing is None:
        print(f"no earlier push run of this workflow passed; comparing with {replaced}", file=sys.stderr)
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
