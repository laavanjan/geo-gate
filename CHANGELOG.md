# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/).

## Unreleased

## 0.2.0 - 2026-12-02

### Added
- **Settings**: `geo-gate.toml` or `[tool.geo-gate]` in `pyproject.toml` turns rules off,
  changes severities, moves limits and sets `fail-on` and `min-score`. Typos are errors.
- **Inline suppressions**: `<!-- geo-gate-ignore: rule.id -->` in a draft; ignored
  findings are counted in `suppressed`. An unknown rule name is reported as
  `suppress.unknown`.
- **Rule registry** and `geo-gate rules`.
- **SARIF output** (`--format sarif`) for GitHub code scanning; `--output` writes JSON or
  SARIF to a file; folders can be checked directly.
- **`geo-gate serve`** and a **Docker image**: the Try-it page, report and API without AWS.
- **`GET /openapi.json`**: an OpenAPI 3.1 description of the API.
- **Claim-review evals**: `geo-gate eval` scores the review against labelled drafts
  (precision, recall, F1, kind accuracy, risk agreement, false positives).
- **Reusable GitHub Action** (`action.yml`) and a **pre-commit hook**.
- CloudWatch metrics from each tracker run via the Embedded Metric Format.
- `/?example` on the Try-it page runs the sample draft.
- `--version`.
- Since 0.1.0: the public Try-it page and continuous deployment to AWS with OIDC;
  `--min-score`; slug and canonical URL checks; tracker config validation; a small-sample
  warning in the report; `python -m geo_gate`; tests for the Lambdas, API, fetcher, store,
  CLI and MCP tools; CI on Python 3.13 with a Lambda bundle build; licence, security notes,
  Dependabot, and issue and pull request templates.

### Changed
- The HTTP API is one framework-free app (`api.py`) with adapters for Lambda and the local
  server. Wrong-typed fields are a 400 (were a 500), wrong methods a 405, and token routes
  answer 503 when no token is configured.
- Every response has an `x-request-id`, HSTS, COOP and Permissions-Policy headers; a 500
  returns the request id, and each request is logged once with structured fields.
- The SQLite schema is versioned and migrates itself; v2 records which file or URL a
  logged check was for.
- The claim review is split into `extract_claims` (structured) and `review_claims`
  (findings), so the eval can score it.
- The content-gate workflow uses the repository's own GitHub Action.
- Third-party GitHub Actions are pinned to commit SHAs.

### Security
- The page fetcher connects to the IP address it validated, closing a DNS-rebinding gap
  between the SSRF check and the connection. Every resolved address must be public, only
  web ports are allowed, the whole fetch has a deadline, and non-HTML responses are refused.
- CodeQL and dependency review run on pull requests; Ruff's bandit rules run in CI.

### Quality
- mypy over the whole package; the package ships `py.typed`.
- Branch coverage, enforced at 90% (currently 94%).
- Hypothesis property tests for the parser and checks.
- Tests keep the README rule table and the OpenAPI document in step with the code.
- The code base is formatted with `ruff format` and CI checks it.

## 0.1.0 - 2026-11-28

First version: content checks, Claude claim review, AI-search visibility tracker, GA4
import, weekly report, CLI, MCP server, GitHub Actions and the AWS deployment.
