# The gate's steps, run by fleet's pre-commit skill. CI runs the same ones.
.PHONY: format lint typecheck test hooks

format:
	ruff format .

# No ruff rule catches a conditional expression nested inside another, so lint/ adds an AST check.
lint:
	ruff check .
	python3 lint/nested_conditional.py

typecheck:
	ty check

# complexity runs the action in a scratch repository; this repository's own diff is mostly copies of fleet code.
# checks runs file-size and complexity in one run: the second still runs when the first fails, and either failure fails it.
test:
	python3 -m unittest discover -s file-size -p "test_*.py"
	python3 -m unittest discover -s ci-cache -p "test_*.py"
	python3 -m unittest discover -s complexity -p "test_*.py"
	python3 -m unittest discover -s checks -p "test_*.py"
	python3 -m unittest discover -s tag -p "test_*.py"
	python3 -m unittest discover -s run-parallel -p "test_*.py"
	python3 -m unittest discover -s setup-vp-ci -p "test_*.py"
	python3 -m unittest discover -s setup-godot -p "test_*.py"
	python3 -m unittest discover -s hooks -p "test_*.py"
	python3 -m unittest discover -s lint -p "test_*.py"

# Use .githooks: a staged-only ruff check before each commit, the full gate before each push.
hooks:
	git config core.hooksPath .githooks
