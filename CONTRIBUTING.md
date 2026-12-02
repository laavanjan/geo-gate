# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Set up

```powershell
uv venv; uv pip install -e ".[dev,mcp,aws]"
uv run pre-commit install
```

`pre-commit` runs Ruff (lint and format), mypy and file-hygiene checks on every commit, and
checks any draft you change in `content/` with geo-gate itself.

## Before opening a pull request

```powershell
uv run pytest -q --cov         # must stay at 90% coverage or more
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

CI runs the same commands on Python 3.11, 3.12 and 3.13, builds the package, the Docker
image and the Lambda bundle, and runs CodeQL. Tests never touch the network or need an API
key: the Anthropic client, S3 and DNS are faked.

## Adding a rule

1. Register it in [`geo_gate/rules.py`](geo_gate/rules.py): id (`area.name`), default
   severity, area and a one-line summary.
2. Write the check in [`geo_gate/checks.py`](geo_gate/checks.py) with the `@check`
   decorator. It receives the parsed `Document` and the `Settings`; put any threshold in
   `Settings` (and `config.py`'s `[limits]`) rather than hard-coding it.
3. Point the finding at a line when you can (`_line`, `line_of_text`), and write the `fix`
   as an instruction the author can follow.
4. Add tests for a passing and a failing draft in `tests/test_checks.py`.
5. Add the rule to the table in the README. `tests/test_config.py` fails until the table
   and the registry agree.

## Changing the claim review prompt or model

Run the eval before and after, and put both numbers in the pull request:

```powershell
uv run geo-gate eval
```

If the change fixes a real mistake, add that draft to [`evals/claims.yaml`](evals/claims.yaml)
first, so the eval shows the fix.

## Changing the database schema

Append a migration to `MIGRATIONS` in [`geo_gate/store.py`](geo_gate/store.py); never edit
one that has shipped. Add a test that opens a database at the previous version and checks
the upgrade.

## Releasing

1. Move the "Unreleased" notes in [CHANGELOG.md](CHANGELOG.md) under the new version.
2. Bump `__version__` in [`geo_gate/__init__.py`](geo_gate/__init__.py).
3. Merge, then tag `main`: `git tag v0.2.0` and `git push origin v0.2.0`.

The release workflow checks that the tag matches the version, then publishes the GitHub
release, the container image to GHCR and, if enabled, the package to PyPI.

## Commit messages

Say what changes and why in the first line, in plain words ("Point findings at their
line"), and explain anything surprising in the body.
