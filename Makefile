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
# Each test file is its own target, so `make -j4 test` runs them side by side.
SUITES := file-size ci-cache complexity checks tag release run-parallel setup-vp-ci setup-godot hooks lint \
	crates/pbp-complexity
TEST_FILES := $(wildcard $(addsuffix /test_*.py,$(SUITES)))
.PHONY: $(TEST_FILES)
test: $(TEST_FILES)
$(TEST_FILES):
	python3 -m unittest discover -s $(@D) -p $(@F)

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

# The max-props fixtures against both plugin files, plus the packed-package consumer check. Each is its own target,
# so `make -j4 max-props` runs them side by side.
MAX_PROPS_CHECKS := max-props-boundaries max-props-ternaries max-props-package max-props-mjs max-props-ts
.PHONY: $(MAX_PROPS_CHECKS)
max-props: $(MAX_PROPS_CHECKS)

max-props-boundaries:
	node $(MAX_PROPS)/test-boundaries.mjs

max-props-ternaries:
	node $(MAX_PROPS)/test-template-ternaries.mjs

max-props-package:
	node oxlint-rules/test-package.mjs

max-props-mjs max-props-ts: max-props-%:
	cd $(MAX_PROPS) && node test.mjs "$(CURDIR)/$(MAX_PROPS)/node_modules/.bin/oxlint" max-props.$*

# The rules' node:test suites against their fixtures, with the max-props package's oxlint.
# `node --test` passes when it finds no tests, so make looks for them first.
rules:
	$(if $(wildcard oxlint-rules/test/*.test.mjs),,$(error no oxlint-rules/test/*.test.mjs to run))
	node --test "oxlint-rules/test/*.test.mjs"

plugin-typecheck:
	$(MAX_PROPS)/node_modules/.bin/tsc -p $(MAX_PROPS)/tsconfig.json

# Use .githooks: staged-only ruff and rustfmt checks before each commit; before each push, the Python gate and the
# tests of a changed scorer or rule.
hooks:
	git config core.hooksPath .githooks
