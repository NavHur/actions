# actions

Composite GitHub Actions shared by NavHur's repositories.

Pin an action to a commit SHA with its version as a comment, and let
Dependabot's `github-actions` updates bump it. Dependabot only moves SHA
pins toward semver tags, so a pin with a `# main` comment would never update.
Once a push to `main` passes the full Test suite (pull requests ready for
review run it too; drafts skip it), `.github/workflows/tag.yml` tags the
pushed commit with the next patch of the highest stable `vX.Y.Z` tag; a commit
whose Test a newer push cancelled is left untagged. Major bumps are manual. Commits bearing a `v[0-9]*` tag are skipped; prerelease tags and the
`pbp-complexity-*` and `oxlint-rules-*` release tags are not bump sources. Up to 100 pending runs wait
without replacing one another; additional runs are canceled if the queue
is full. Queue order can differ from push order: an untagged run fails
if the highest stable tag's commit is not an ancestor of the pushed commit.
That push may remain untagged rather than publishing a newer version on
older code.

`file-size`, `complexity` and `checks` compare a pull request with its base,
and a merge queue run with the commit it merges onto. They compare a branch
push with the newest earlier ancestor whose push run of the same workflow
passed on that branch, so a push that failed or was cancelled is checked again
with the next one. In a private repository this needs `actions: read` in the
job's `permissions`, next to `contents: read`. Without that permission, or with
no usable passing ancestor, they warn and
compare with the commit the push replaced, so earlier failures may be skipped.
GitHub's filtered run search covers up to 1,000 successful push runs, so the
same warning and fallback apply when no usable ancestor is within that cap.

- `file-size`: fail when a change adds a file over 20,000 bytes (about 5,000
  tokens) or grows one already over. Shallow checkouts (`fetch-depth: 1`, the
  default) fetch missing base history and changed blobs on demand; `fetch-depth: 0`
  skips that fetch.

  ```yaml
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      fetch-depth: 0
  - uses: NavHur/actions/file-size@2d0e59c1ba0d73b1a4a7b08d0db5c8e67292ea98 # v1.0.0
  ```

- `complexity`: fail when a change leaves a function it touches over Pedro's
  complexity limits (NavHur repositories: cognitive 6, cyclomatic 18; other
  owners: 8 and 16), or when an analyzer is missing, fails, or leaves out a
  file. Excesses in untouched functions never fail it. Files that don't parse
  (`UNPARSED`) and files where no function got a score (`UNSCORED`) are listed
  without failing it. A file oxlint itself skips, such as `*.min.js`, counts as
  left out. Symlinks and submodules hold no code and are not checked. Marking a
  file `complexity-exempt`, such as a deliberately complex test fixture or
  generated code, is the only way to exempt it: it is listed and skipped.
  JS and TS are always scored by this action's own oxlint and rules, so
  lint-disable comments (`eslint-disable`, `oxlint-disable`) and a
  `.oxlintrc.json`'s `ignorePatterns`, plugins or rules set to `off` don't hide
  functions or change scores. The complexity rules in that config count only
  where they are stricter. Limits in a file it `extends` aren't read. Git reads
  `.gitattributes` from the measured commit. Local `.git/info/attributes` can
  override its rules, and `core.attributesFile` can supply defaults for
  unspecified paths. A `.oxlintrc.json` that loads `jsPlugins` from
  `node_modules` needs those packages installed before this step (for example
  `pnpm install --frozen-lockfile`). If the config sets a complexity rule, the
  run loads its string `jsPlugins` entries, and named ones that supply such a
  rule. A config with a plugin it loads needs every submodule checked out,
  nested ones included, because a plugin can load files from any of them.
  Otherwise that config's files are reported as not measured and the check
  fails. A committed plugin named by a relative path, or by an absolute path
  into the repository, is read from the measured commit, submodules at their
  recorded commits. One named by package, and an uncommitted one under
  `node_modules`, run from the checked-out files. Use Git 2.40 or later;
  shallow checkouts (`fetch-depth: 1`) fetch missing base history and changed
  blobs on demand, and `fetch-depth: 0` skips that fetch.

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
  Use Git 2.40 or later; shallow checkouts (`fetch-depth: 1`) fetch missing
  base history and changed blobs on demand, and `fetch-depth: 0` skips that
  fetch.

  Input `scope` (default `diff`) picks what complexity measures. `diff`
  checks the pull request's changes, or a push's changes from the base
  described above. `tree` measures every
  tracked file at the same limits. It also runs on events without a base
  commit, such as manual runs. file-size checks only the change in both
  scopes, and it's skipped when there's no base commit. A scope other than
  these two fails the job. To check pull requests by their diff and pushes
  and manual runs by the whole tree, replace both placeholders below with
  the full commit SHA and version of a release that supports `scope`.

  ```yaml
  on:
    pull_request:
    push:
      branches: [main]
    workflow_dispatch:
  jobs:
    checks:
      name: File size and complexity
      runs-on: ubuntu-latest
      steps:
        - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
          with:
            fetch-depth: 0
        - uses: NavHur/actions/checks@<SCOPE_RELEASE_SHA> # <SCOPE_RELEASE_VERSION>
          with:
            scope: ${{ github.event_name == 'pull_request' && 'diff' || 'tree' }}
  ```

- `ci-cache`: runner-local CI state for self-hosted runners. Inputs `command`
  (`godot-restore`, `godot-save`) and `key`.

- `run-parallel`: run `name=command` lines (input `commands`) at once, wait
  for all of them, print each in its own log group with its exit status and
  time, annotate each failure, and fail when any lane did. Lanes run with
  pipefail, so a pipeline fails when any of its stages does. A lane passes or
  fails by its shell's exit status.

- `setup-vp-ci`: `voidzero-dev/setup-vp` plus `vp install --frozen-lockfile`
  in `working-directory`. `cache` defaults to `'false'` for Blacksmith; public
  GitHub-hosted repositories pass `'true'`. `expose-cache-runtime: 'true'`
  serves `@useblacksmith/vitest`; `install-playwright: 'true'` installs the
  cached chromium headless shell for the project's `@playwright/test`.

- `setup-godot`: Godot (checksummed and cached, x86_64 or arm64) and the
  `godot-guard` pinned in `complexity/binaries.json`, on `PATH`, then the
  import cache restored. `install-godot: 'false'` installs only
  `godot-guard`. Pass the `import-cache-key` output to `actions/cache/save`
  with the same `path` (`.godot` and `**/*.import`, one per line) when
  `import-cache-key != '' && import-cache-hit != 'true'`. A skipped restore
  leaves the key empty.

This repository owns the shared lint and complexity tooling that NavHur/fleet
and the other repositories consume:

- `crates/pbp-complexity`: the Rust scorer for Python, PHP, and Rust
  functions, released as binaries for `binaries.json` pins.
- `oxlint-rules/`: the `@navhur/oxlint-rules` npm package. See its [README](oxlint-rules/README.md).
- `parity/`: the probe functions both of them score, and the tests that hold
  the cognitive-complexity rule to the Rust scorer.
- `file-size/file_size.py`, `complexity/binaries.py`, and `complexity/skill/`,
  the measurer the `complexity` action runs.

## Releases

Both release from a tag pushed on a `main` commit, and each workflow first
checks that the tag names the version on that commit:

- `pbp-complexity-vX.Y.Z`: bump `[workspace.package] version` in
  `Cargo.toml`, refresh `Cargo.lock` with `cargo update -p pbp-complexity`,
  commit both files, merge, and push the tag.
  `.github/workflows/release-pbp-complexity.yml` builds
  `pbp-complexity-<target>.tar.gz` for x86_64 and aarch64 Linux and aarch64
  macOS and attaches them with `SHA256SUMS`. Then pin the new tag and
  checksums in each `binaries.json`. Rerunning a failed run keeps the assets
  already published.
- `oxlint-rules-vX.Y.Z`: bump `oxlint-rules/package.json`'s version, merge,
  and push the tag. `.github/workflows/publish-oxlint-rules.yml` runs
  `make parity rules max-props plugin-typecheck` in one job. A second job,
  which installs no dependencies, publishes `@navhur/oxlint-rules` from a
  fresh checkout through npm trusted publishing (OIDC, with provenance); no
  npm token is stored here. The npm trusted publisher entry names this
  repository and workflow file. Check whether the version was published
  before retrying a failed run.

These tags never count toward the actions' own `vX.Y.Z` versions.

## Development

`make format` (ruff format at 120 columns), `make lint` (ruff check plus the
nested-conditional AST check), `make typecheck` (ty check) and `make test` are
the gate's steps, and CI runs them. The `complexity` and `checks` suites need
`GH_TOKEN`, Node 24 and the npm registry, for the pinned oxlint. Install PyYAML
with `python3 -m pip install pyyaml==6.0.3` in the environment running
`make test`.

The Godot fixture tests need Bash 4+ and GNU sha256sum. The release tests
need Bash 4.4+, GNU sha256sum, jq and Python 3.11+ as `python3`. On macOS, run
`brew install bash coreutils jq python` and put `$(brew --prefix)/bin` before
system tools on PATH.

`make rust` checks the crate (cargo fmt, clippy, cargo test). `make parity`
builds the release scorer and runs `parity/` and `oxlint-rules/`'s Python
tests, `make rules` runs `oxlint-rules/test/`'s `node:test` suites, and
`make max-props plugin-typecheck` runs the max-props fixtures, the packed
package check, and tsc. `make parity`, `make rules` and
`make max-props plugin-typecheck` need `pnpm install --frozen-lockfile` in
`oxlint-rules/max-props` first.
CI runs all these checks separately from the Python gate.

For standalone use of `complexity/skill/scripts/measure_complexity.py`,
build the scorer with `cargo build --release --locked -p pbp-complexity`
or install the pinned pbp-complexity and godot-guard from this checkout:
`python3 complexity/binaries.py complexity/binaries.json <backup-dir> --apply`.
Put `~/.local/bin` on PATH for the installed analyzers. The action installs
the pins into a scratch directory automatically.

`make hooks`, once per clone, points Git at `.githooks/`. Before each commit,
staged Python goes through ruff and staged Rust through rustfmt. Before each
push, the Python gate runs, plus `make rust` when the branch changes the crate
and `make plugin-typecheck rules` when it changes `oxlint-rules/`. Run
`make parity` and `make max-props` separately.

`scripts/ci-heavy.sh` runs everything CI runs, from a full clone with uv, Node
24, rustup and a signed-in `gh`. buildbox runs it when `main` has changed
(NavHur/fleet#454).

The measurer that came from fleet
(`file_size.py`, `binaries.py`, `complexity/skill/`) is still left out of the
formatter and of ty; bringing it in is its own change.
