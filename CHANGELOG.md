# Changelog

## Unreleased

### Added
- `--min-score` to fail a check when a page scores below a threshold.
- Slug and canonical URL checks.
- Tracker config validation: duplicate prompts, empty prompts, distinct company names,
  and safe limits for `max_searches` and `workers`.
- Small-sample warning in the weekly report.
- `python -m geo_gate` entry point.
- Tests for the tracker Lambda, API routes, page fetcher, SQLite store, CLI and MCP tools.
- CI: Python 3.13, uv cache, coverage report, and a job that builds the Lambda bundle.
- License, security notes, Dependabot, and issue and pull request templates.

### Changed
- The Lambda bundle is built with `uv pip` when uv is available.
- Line endings are normalized with `.gitattributes`.
- The README explains how to register the MCP server instead of linking local config.

## 0.1.0 - 2026-11-28

First version: content checks, Claude claim review, AI-search visibility tracker, GA4
import, weekly report, CLI, MCP server, GitHub Actions and the AWS deployment.
