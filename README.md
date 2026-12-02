# actions

Composite GitHub Actions shared by NavHur's repositories.

Pin an action to a commit SHA with its version as a comment, and let
Dependabot's `github-actions` updates bump it. Dependabot only moves SHA
pins toward semver tags, so a pin with a `# main` comment would never update.
Once a push to `main` passes the full Test suite (pull requests run only
light checks), `.github/workflows/tag.yml` tags the pushed commit with the
next patch of the highest stable `vX.Y.Z` tag; a commit whose Test a newer
push cancelled is left untagged. Major bumps are
manual. Commits bearing a `v[0-9]*` tag are skipped; prerelease and mirrored
`pbp-complexity-*` tags are not bump sources. Up to 100 pending runs wait
without replacing one another; additional runs are canceled if the queue
is full. Queue order can differ from push order: an untagged run fails
if the highest stable tag's commit is not an ancestor of the pushed commit.
That push may remain untagged rather than publishing a newer version on
older code.

- `file-size`: fail when a change adds a file over 20,000 bytes (about 5,000
  tokens) or grows one already over. Check out with `fetch-depth: 0` first.

  ```yaml
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      fetch-depth: 0
  - uses: NavHur/actions/file-size@2d0e59c1ba0d73b1a4a7b08d0db5c8e67292ea98 # v1.0.0
  ```

- `complexity`: fail when a change leaves a function it touches over Pedro's
  complexity limits (NavHur repositories: cognitive 6, cyclomatic 18; other
  owners: 8 and 16), or when an analyzer is missing or fails. Excesses in
  untouched functions never fail it, and files that don't parse are listed
  without failing it. Check out with `fetch-depth: 0` first.

  ```yaml
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      fetch-depth: 0
  - uses: NavHur/actions/complexity@2d0e59c1ba0d73b1a4a7b08d0db5c8e67292ea98 # v1.0.0
  ```

- `checks`: `file-size` and `complexity` in one job, so a repository bills
  one rounded-up runner minute per push instead of two. Both checks run even
  when the first fails, each failure gets an annotation titled with its
  check's name, and the job fails when either check did. It replaces a
  repository's separate `file-size` and `complexity` jobs; rename any
  required status checks to the new job when you switch.

  ```yaml
  jobs:
    checks:
      name: File size and complexity
      runs-on: ubuntu-latest
      steps:
        - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
          with:
            fetch-depth: 0
        - uses: NavHur/actions/checks@2d0e59c1ba0d73b1a4a7b08d0db5c8e67292ea98 # v1.0.0
  ```

- `ci-cache`: runner-local CI state for self-hosted runners. Inputs `command`
  (`passed-check`, `passed-record`, `godot-restore`, `godot-save`) and `key`.

`file-size/file_size.py`, `complexity/binaries.py`, `complexity/skill/` and the
pins in `complexity/binaries.json` are copies of NavHur/fleet's, written by its
`lib/actions-copy/actions_copies.py`. Fleet's CI fails when they differ, so
change them there and rewrite the copies here. `pbp-complexity` releases are
mirrored here from fleet's, so public and private CI can download them.

## Development

`make format` (ruff format at 120 columns), `make lint` (ruff check), `make typecheck` (ty check) and `make test`
(the five unittest suites; `complexity` and `checks` need `GH_TOKEN`) are the gate's steps, and CI runs them. The
copies of fleet's code are left out of the formatter and of ty, so their findings are fixed in fleet.
