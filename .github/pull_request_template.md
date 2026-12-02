## What and why

<!-- One or two sentences: what changes and what problem it solves. -->

## How I tested it

- [ ] `uv run pytest -q --cov` (coverage stays at 90% or more)
- [ ] `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`
- [ ] `uv run geo-gate eval` before and after, if the claim review prompt or model changed
- [ ] Ran the changed command or endpoint by hand (say which)

## Checklist

- [ ] README and CHANGELOG updated if behaviour or setup changed
- [ ] No secrets, API keys or real customer data in the diff
- [ ] AI-written code reviewed line by line before opening this PR
