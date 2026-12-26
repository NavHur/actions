# The gate's steps, run by fleet's pre-commit skill. CI runs the same ones.
.PHONY: format lint typecheck test hooks rust parity max-props plugin-typecheck rules

format:
	ruff format .

# No ruff rule catches a conditional expression nested inside another, so lint/ adds an AST check.
lint:
	ruff check .
	python3 lint/nested_conditional.py

typecheck:
	ty check

# complexity runs the action in a scratch repository.
# checks runs file-size and complexity in one run: the second still runs when the first fails, and either failure fails it.
test:
	python3 -m unittest discover -s file-size -p "test_*.py"
	python3 -m unittest discover -s ci-cache -p "test_*.py"
	python3 -m unittest discover -s complexity -p "test_*.py"
	python3 -m unittest discover -s checks -p "test_*.py"
	python3 -m unittest discover -s tag -p "test_*.py"
	python3 -m unittest discover -s release -p "test_*.py"
	python3 -m unittest discover -s run-parallel -p "test_*.py"
	python3 -m unittest discover -s setup-vp-ci -p "test_*.py"
	python3 -m unittest discover -s setup-godot -p "test_*.py"
	python3 -m unittest discover -s hooks -p "test_*.py"
	python3 -m unittest discover -s lint -p "test_*.py"
	python3 -m unittest discover -s crates/pbp-complexity -p "test_*.py"

# The pbp-complexity crate: format, lints (clippy's cognitive_complexity at NavHur's limit), and its tests.
rust:
	cargo fmt --all --check
	cargo clippy --locked --all-targets -- -W clippy::cognitive_complexity -D warnings
	cargo test --locked

# oxlint-rules against its fixtures and the release scorer. Needs `pnpm install --frozen-lockfile` in $(MAX_PROPS).
MAX_PROPS := oxlint-rules/max-props
parity:
	cargo build --release --locked -p pbp-complexity
	python3 -m unittest discover -s parity -p "test_*.py"
	python3 -m unittest discover -s oxlint-rules -p "test_*.py"

# The max-props fixtures against both plugin files, plus the packed-package consumer check.
max-props:
	node $(MAX_PROPS)/test-boundaries.mjs
	node $(MAX_PROPS)/test-template-ternaries.mjs
	node oxlint-rules/test-package.mjs
	cd $(MAX_PROPS) && node test.mjs "$(CURDIR)/$(MAX_PROPS)/node_modules/.bin/oxlint" max-props.mjs
	cd $(MAX_PROPS) && node test.mjs "$(CURDIR)/$(MAX_PROPS)/node_modules/.bin/oxlint" max-props.ts

# The rules' node:test suites against their fixtures, with the max-props package's oxlint.
# `node --test` passes when it finds no tests, so make looks for them first.
rules:
	$(if $(wildcard oxlint-rules/test/*.test.mjs),,$(error no oxlint-rules/test/*.test.mjs to run))
	node --test "oxlint-rules/test/*.test.mjs"

plugin-typecheck:
	$(MAX_PROPS)/node_modules/.bin/tsc -p $(MAX_PROPS)/tsconfig.json

# Use .githooks: a staged-only ruff check before each commit, the Python gate before each push.
hooks:
	git config core.hooksPath .githooks
