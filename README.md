# geo-gate

[![CI](https://github.com/laavanjan/geo-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/laavanjan/geo-gate/actions/workflows/ci.yml)
[![CodeQL](https://github.com/laavanjan/geo-gate/actions/workflows/codeql.yml/badge.svg)](https://github.com/laavanjan/geo-gate/actions/workflows/codeql.yml)
![Python 3.11 | 3.12 | 3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![Coverage 90%+](https://img.shields.io/badge/coverage-90%25%2B%20enforced-brightgreen)
![Types: mypy](https://img.shields.io/badge/types-mypy-informational)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Pre-publish content checks and AI-search visibility tracking for a B2B marketing team.**

**In plain words:**

1. Before a company publishes a blog post or web page, geo-gate checks it for mistakes that
   make it harder to find on Google or in AI answers, like a missing description, broken
   links or claims without a source.
2. It gives the page a score out of 100 and tells you exactly what to fix.
3. Every week, it also asks AI assistants like ChatGPT the questions customers ask, and
   reports how often your company gets mentioned compared with competitors.

**Try it:** [paste a draft or check any page](https://ygqimgbiftdv65gdxfbuus6oja0qclnr.lambda-url.us-east-1.on.aws/)
· [see a draft with problems](https://ygqimgbiftdv65gdxfbuus6oja0qclnr.lambda-url.us-east-1.on.aws/?example)
· [weekly report](https://ygqimgbiftdv65gdxfbuus6oja0qclnr.lambda-url.us-east-1.on.aws/report)

<p align="center">
  <img src="docs/img/try-it.png" width="49%" alt="The Try-it page scoring a draft with problems: 0 out of 100, five errors and eight warnings, grouped by area">
  <img src="docs/img/report.png" width="49%" alt="The weekly report: visits from AI assistants, their share of all traffic, and a per-day chart">
</p>

Marketing teams publish blogs, press releases and case studies every week. Two questions
come up every time:

1. *Is this draft ready?* Title and meta description, one H1, valid structured data, no
   leftover TODOs, and no claims that legal or a journalist will pick apart.
2. *Are we showing up in AI search?* When a buyer asks ChatGPT, Perplexity or Claude "what
   are the best platforms for building AI agents on private data?", is our brand in the
   answer, and is our site cited?

geo-gate answers both: from the command line, a GitHub pull request check, a pre-commit
hook, any MCP client such as Claude Code, a Docker container, and a small API on AWS that
rebuilds a report every week.

## Engineering highlights

| | |
|---|---|
| **One app, three runtimes** | The HTTP API is a framework-free `App` behind a small `Backend` protocol. The same routes run on AWS Lambda (S3 + SSM), in Docker, and on a laptop (`geo-gate serve`, SQLite), and are tested once. |
| **LLM features built to be trusted** | Claude returns schema-validated JSON; quotes it did not take from the draft are dropped; a labelled **eval set** measures precision, recall and F1 so prompt or model changes are judged by numbers. |
| **Security** | SSRF-safe fetcher with **DNS-rebinding protection** (connects to the IP it checked), constant-time token check, hash-based CSP, request-size limits, non-root container, OIDC deploys with no stored keys, SHA-pinned actions, CodeQL. See [SECURITY.md](SECURITY.md). |
| **Quality gates** | mypy (`disallow_untyped_defs`), Ruff with bandit rules, **94% branch coverage** enforced at 90%, **Hypothesis** property tests on the parser, tests that keep the README, OpenAPI spec and rule registry in sync with the code. |
| **Built for teams** | Per-project settings (`geo-gate.toml`), inline ignore comments, **SARIF** for GitHub code scanning, a reusable **GitHub Action**, a **pre-commit** hook, an **MCP** server. |
| **Operable** | Request ids on every response, one structured log line per request, CloudWatch alarms, custom metrics via the Embedded Metric Format, versioned **SQLite migrations**, conditional S3 writes so two runs never overwrite each other. |

## How it works

**Before publishing**: the Try-it page, the CLI, a pull request check or an MCP client.

```mermaid
flowchart LR
    A["Draft or URL<br/>post, release, page"] --> B["Rule checks<br/>SEO, schema, GEO"]
    B --> C["Claim review<br/>Claude, optional"]
    C --> D["Score and fixes<br/>ready or not"]
    classDef check fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    class A,B,C,D check
```

**Every week**: an AWS Lambda on a schedule.

```mermaid
flowchart LR
    E["Weekly run<br/>EventBridge"] --> F["Ask AI search<br/>buyer questions"]
    F --> G["Store results<br/>SQLite on S3"]
    H["GA4 export<br/>AI-referred traffic"] --> G
    G --> I["Weekly report<br/>share of voice"]
    classDef track fill:#E1F5EE,stroke:#0F6E56,color:#085041
    class E,F,G,H,I track
```

**Code structure**: every entry point goes through one service function, and the HTTP API
goes through one app.

```mermaid
flowchart TB
    subgraph Entry["Entry points"]
        CLI["CLI<br/>geo-gate check"]
        MCP["MCP server"]
        GHA["GitHub Action<br/>pre-commit"]
        HTTP["HTTP App<br/>api.py"]
    end
    subgraph Adapters["HTTP adapters"]
        LAM["Lambda<br/>S3, SSM"]
        SRV["geo-gate serve<br/>Docker, SQLite"]
    end
    LAM --> HTTP
    SRV --> HTTP
    CLI --> SVC
    MCP --> SVC
    GHA --> CLI
    HTTP --> SVC["service.check_content"]
    SVC --> FETCH["fetch.py<br/>SSRF guard"]
    SVC --> PARSE["content.py<br/>Markdown, HTML"]
    SVC --> CHECKS["checks.py<br/>rules.py, config.py"]
    SVC --> CLAIMS["claims.py<br/>Claude"]
    classDef box fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
    class CLI,MCP,GHA,HTTP,LAM,SRV,SVC,FETCH,PARSE,CHECKS,CLAIMS box
```

## What it does

| Part | What | Where |
|---|---|---|
| Rule checks | Title/description length, one H1, heading order, slug and canonical URL, thin content, placeholders, link hygiene, image alt text, JSON-LD validity and required Article fields, answer-first opening, question headings, statistics without sources | [`checks.py`](geo_gate/checks.py), [`rules.py`](geo_gate/rules.py) |
| Settings | Turn rules off, change severities and limits per project; ignore rules in one draft with a comment | [`config.py`](geo_gate/config.py) |
| Claim review | Claude flags statistics, superlatives, comparisons and compliance claims that need a source or softer wording; quotes it did not find in the draft are dropped | [`claims.py`](geo_gate/claims.py) |
| Evals | Labelled drafts; precision, recall, F1, kind accuracy and risk agreement for the claim review | [`evaluation.py`](geo_gate/evaluation.py), [`evals/`](evals/claims.yaml) |
| Visibility tracker | Asks each buyer question with the web search tool, records which companies are named, in what order, and which domains are cited | [`visibility.py`](geo_gate/visibility.py), [`config/tracker.yaml`](config/tracker.yaml) |
| GA4 | Imports a GA4 CSV export or pulls from the GA4 Data API; separates sessions from AI assistants (chatgpt.com, perplexity.ai, claude.ai, …) | [`ga4.py`](geo_gate/ga4.py) |
| Report | SQL over SQLite: share of voice with change vs last run, by-topic rates, "competitors named, we were not" gaps, most-cited domains, AI-referred traffic and landing pages, run cost | [`report.py`](geo_gate/report.py) |
| HTTP API | Try-it page, report, token-protected check and tracker routes, OpenAPI document | [`api.py`](geo_gate/api.py), [`server.py`](geo_gate/server.py) |
| Integrations | MCP server, GitHub Action, pre-commit hook, SARIF output | [`mcp_server.py`](geo_gate/mcp_server.py), [`action.yml`](action.yml), [`sarif.py`](geo_gate/sarif.py) |
| CI/CD | Lint, types, tests on 3 Pythons, package and Docker builds, CodeQL, dependency review; `main` deploys to AWS after CI passes; tags publish a release and a container image | [`.github/workflows/`](.github/workflows/) |
| AWS | Two Lambdas, S3, EventBridge, SSM, CloudWatch alarms and metrics | [`infra/template.yaml`](infra/template.yaml) |

## The rules

Each finding is an **error** (blocks publishing), a **warning** or a **tip**. The score
starts at 100 and loses 15 per error and 5 per warning; tips cost nothing. A page passes
when it has no errors. `geo-gate rules` prints this list; every limit below can be changed
in [settings](#settings).

| Area | Check | Severity | Rule |
|---|---|---|---|
| Search basics | `seo.title` | error | The page has a title |
| | `seo.title_length` | warning | Title is 30-60 characters |
| | `seo.description` | error | The page has a meta description |
| | `seo.description_length` | warning | Description is 70-160 characters |
| | `seo.h1` | error | Exactly one H1 (in Markdown, the front-matter title counts as the H1) |
| | `seo.heading_order` | warning | Headings don't skip levels (H2 then H4) |
| | `seo.slug`, `seo.slug_length` | warning | Slug is lowercase-with-hyphens and 75 characters or fewer |
| | `seo.canonical` | warning | HTML pages have a full https canonical URL |
| Content | `content.length` | warning | At least 300 words |
| | `content.placeholder` | error | No TODO, TBD, FIXME, lorem ipsum, `[link]` or similar left in |
| Links | `links.empty` | error | Every link has a target (not empty or `#`) |
| | `links.insecure` | warning | Links use https |
| | `links.no_text`, `links.vague_text` | warning | Anchor text exists and says where it goes (not "click here", "read more", "learn more") |
| | `links.no_internal` | tip | At least one link to your own site |
| Accessibility | `a11y.image_alt` | warning | Images have alt text; decorative images (`alt=""`) and placeholders without an address are skipped |
| Structured data | `schema.missing` | warning | The page has JSON-LD |
| | `schema.invalid_json` | error | The JSON-LD parses |
| | `schema.context`, `schema.type` | error | It uses schema.org and has an `@type` |
| | `schema.article_field` | error | Article, BlogPosting, NewsArticle, TechArticle and PressRelease have `headline`, `datePublished` and `author` |
| | `schema.headline_length` | warning | `headline` is 110 characters or fewer |
| | `schema.article_image` | warning | Articles have an `image` |
| | `schema.faq` | error | FAQPage has questions (`mainEntity`) |
| AI search (GEO) | `geo.unsourced_stats` | warning | Paragraphs with statistics (%, "10x", "3 times") link to a source |
| | `geo.answer_first` | tip | The opening paragraph is 80 words or fewer, so it can be quoted as an answer |
| | `geo.question_headings` | tip | With 3+ sub-headings, at least one is phrased as a question |
| Claims (Claude, optional) | `claims.*` | error / warning / tip | Statistics, superlatives, comparisons, customer results, capabilities and compliance claims, rated high / medium / low risk |
| Settings | `suppress.unknown` | warning | A `geo-gate-ignore` comment names a rule that does not exist (a typo) |

## Quick start

```powershell
uv venv; uv pip install -e ".[dev,mcp,aws]"
uv run geo-gate check content/                            # every draft in a folder: passes, 100/100
uv run geo-gate check examples/bad-draft.md               # fails with 5 errors, exit code 1
uv run geo-gate rules                                     # every rule and its severity
uv run geo-gate serve                                     # Try-it page and API on http://127.0.0.1:8000
```

With an Anthropic API key (`$env:ANTHROPIC_API_KEY = "..."`):

```powershell
uv run geo-gate check examples/bad-draft.md --llm         # adds the claim review
uv run geo-gate track --limit 3                           # 3 questions, a few cents
uv run geo-gate import-ga4 examples/ga4-sample.csv        # synthetic sample data
uv run geo-gate report --format html --out build/report.html
uv run geo-gate eval                                      # score the claim review
```

`--format json` prints machine-readable results and `--format sarif -o geo.sarif` writes
SARIF; `--fail-on warn` makes warnings block too, and `--min-score 85` fails any page
scoring below 85. In GitHub Actions, findings appear as inline annotations on the pull
request. If the `geo-gate` script is not on PATH, use `python -m geo_gate` instead.

## Settings

Put a `geo-gate.toml` next to your drafts (or a `[tool.geo-gate]` table in
`pyproject.toml`); geo-gate finds the nearest one above the current folder. Every key is
optional:

```toml
ignore = ["geo.question_headings"]   # rule ids, or whole areas: "geo", "claims"
fail-on = "error"                    # or "warn"
min-score = 85

[severity]                           # error, warn, info, or off
"seo.title_length" = "error"
"links.no_internal" = "off"

[limits]
title-length = [30, 60]
description-length = [70, 160]
min-words = 300                      # e.g. 150 for press releases
answer-first-words = 80
slug-length = 75
```

Unknown keys, rule ids and severities are errors, so a typo never silently turns a rule
off. Command-line flags win over the file.

To opt one draft out of a rule, add a comment anywhere in it:

```markdown
<!-- geo-gate-ignore: content.length, geo.answer_first -->
```

Ignored findings are counted in the result's `suppressed` field, so they stay visible.

## Use it in your repository

**GitHub Action.** Check the drafts a pull request changes, with findings as inline
annotations:

```yaml
on: pull_request
jobs:
  content:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with: { fetch-depth: 0 }
      - uses: laavanjan/geo-gate@main
        with:
          paths: content            # files or folders
          min-score: 80             # optional
          sarif: geo-gate.sarif     # optional: then upload it to code scanning
```

This repository's own [content gate](.github/workflows/content-gate.yml) uses the action the
same way.

**pre-commit.**

```yaml
- repo: https://github.com/laavanjan/geo-gate
  rev: v0.2.0
  hooks:
    - id: geo-gate
      files: ^content/
```

## Run it as a service

```powershell
uv run geo-gate serve --port 8000            # http://127.0.0.1:8000
docker build -t geo-gate .
docker run --rm -p 8000:8000 -v geo-gate-data:/data geo-gate
```

The container runs as a non-root user with a health check, keeps its SQLite database in the
`/data` volume, and starts with model features off. Pass `-e GEO_GATE_API_TOKEN=...` to turn
on the token routes, and `-e ANTHROPIC_API_KEY=... -e GEO_GATE_PROVIDER=anthropic` for the
claim review and tracker. Tagged releases publish the image to
`ghcr.io/laavanjan/geo-gate`.

### API

`GET /openapi.json` returns an OpenAPI 3.1 description of these routes.

| Route | Auth | Does |
|---|---|---|
| `GET /` | public | "Try it" page: paste a draft or enter a URL and see the score and fixes. `/?url=https://…` runs a check on load, so a result can be shared as a link; `/?example` runs the sample draft |
| `POST /api/try` | public | The same check as JSON; rule checks only (never calls a model), bodies up to 200 KB |
| `GET /report` | public | Latest HTML report |
| `GET /report.json` | public | Same data as JSON |
| `GET /health` | public | Liveness and version |
| `GET /openapi.json` | public | API description |
| `POST /check` | bearer token | `{"content": "...", "format": "markdown"}` or `{"url": "..."}`, plus `"review_claims": true` for the Claude review |
| `POST /track` | bearer token | Starts a tracker run in the background (409 if one is running) |

Every response carries an `x-request-id`; a 500 returns it in the body so the matching log
line can be found. Bad input is a 400 with a message saying which field is wrong.

## Using it from an MCP client

`geo-gate mcp` runs an MCP server over stdio. To use it from Claude Code, register it
from the project folder:

```powershell
claude mcp add geo-gate -- uv run --extra mcp geo-gate mcp
```

For other clients, add a server whose command is `uv` with the arguments
`run --extra mcp geo-gate mcp`. Then ask something like "check content/my-post.md and
fix what fails": the assistant calls `check_file`, edits the draft, and re-checks until
it passes. The tools use the project's `geo-gate.toml`. Set `GEO_GATE_DB` if your database
is not at `data/geo_gate.db`.

## Measuring the claim review

The claim review is a prompt, so it is tested like one. [`evals/claims.yaml`](evals/claims.yaml)
holds drafts with the claims a careful editor would flag, labelled by kind and risk, plus
drafts with nothing to flag. `geo-gate eval` runs the review over them and reports:

- **precision** and **recall** (did it flag the right sentences, and all of them), and F1;
- **kind accuracy** and **risk agreement** on the claims both flagged;
- **false positives** on the clean drafts.

```powershell
uv run geo-gate eval                  # table per case, then the totals
uv run geo-gate eval --min-f1 0.8     # exit 1 below the bar: a regression gate
```

A predicted claim matches a label when the quotes overlap, so small differences in how
much of the sentence the model quotes do not count against it. Add a case whenever the
review gets something wrong in real use. The scoring itself is unit-tested offline.

## Deploying to AWS

Claude is called through **Claude Platform on AWS**: Anthropic runs the API, AWS signs
the requests with each Lambda's IAM role, and usage is billed through AWS Marketplace on
the AWS bill. There is no API key to store or rotate. (A regular Anthropic API key also
works: leave `-WorkspaceId` out and run `setup-secrets.ps1 -WithAnthropicKey`.)

Costs: the AWS infrastructure fits the free tier (two small Lambdas, one bucket, one
weekly schedule, SSM standard parameters). Claude usage is billed separately through AWS
Marketplace; a full tracker run (24 questions, up to 3 searches each, `claude-opus-5-5`)
is roughly $1-2. Pass `-Model claude-sonnet-5-5` to `deploy.ps1`, or lower `max_searches`
in the config, to bring that down, and set a monthly spend limit in the Claude Console.

One-time account setup (AWS Console, as an account admin):

1. Open **Claude Platform on AWS** in the AWS Console, click **Sign up**, accept the terms,
   and finish the Anthropic organization setup it redirects you to.
2. Create a workspace in **us-east-1** (the stack's region) and copy its ID (`wrkspc_...`).
3. Allow AWS to issue the identity tokens Claude Platform on AWS uses:
   `aws iam enable-outbound-web-identity-federation`

Then:

```powershell
aws login --profile admin
.\infra\setup-secrets.ps1 -Profile admin                              # generates the API token
.\infra\deploy.ps1 -Profile admin -WorkspaceId wrkspc_XXXXXXXX        # builds and deploys
```

The deploy prints the function URL. Then:

```powershell
$url = "<ApiUrl from the deploy output>"
$token = aws ssm get-parameter --name /geo-gate/api-token --with-decryption --query Parameter.Value --output text --profile admin
Invoke-RestMethod "$url/health"
Invoke-RestMethod -Method Post "$url/check" -Headers @{Authorization = "Bearer $token"} -ContentType application/json -Body (@{ url = "https://h2o.ai/" } | ConvertTo-Json)
Invoke-RestMethod -Method Post "$url/track" -Headers @{Authorization = "Bearer $token"}   # first run now instead of Monday
```

### Continuous deployment

Every push to `main` that passes CI is deployed by
[`.github/workflows/deploy.yml`](.github/workflows/deploy.yml), followed by a smoke test
(`/health` answers, `POST /check` without a token gets 401, the page, the public check and
the OpenAPI document respond). It can also be started by hand from the Actions tab.

GitHub signs in to AWS with OIDC, so no AWS keys are stored in the repository. The roles
come from [`infra/github-oidc.yaml`](infra/github-oidc.yaml) and are created once:

```powershell
aws cloudformation deploy --template-file infra/github-oidc.yaml --stack-name geo-gate-github-oidc --capabilities CAPABILITY_NAMED_IAM --profile admin
```

- `github-deploy-geo-gate` can only be assumed by workflows on `main` of this repository,
  and can only drive the `geo-gate` stack.
- CloudFormation then works through `cfn-exec-geo-gate`, which can only touch resources
  named `geo-gate-*`. Both role names sit outside that pattern, so a template change cannot
  widen its own permissions.

Operating it:

- **Edit the questions or competitors** without redeploying: upload a changed
  `config/tracker.yaml` to `s3://<DataBucketName>/config/tracker.yaml`.
- **Add GA4 data**: drop a GA4 CSV export into `s3://<DataBucketName>/ga4/`; the next run
  imports it and moves it to `ga4/imported/`.
- **Alerts**: pass `-AlertEmail you@example.com` to `deploy.ps1` to get an email when a run
  fails or the API errors.
- **Metrics**: each tracker run publishes `BrandMentionRate`, `BrandCitations`,
  `AnswersCollected`, `PromptErrors` and `RunCostUSD` to CloudWatch (namespace `geo-gate`),
  ready for a dashboard or an alarm when visibility drops.

## Design notes

- **One HTTP app, thin adapters.** Routing, auth, validation, headers and error handling
  live in `api.App`, which only knows a `Backend` protocol (token, report, tracker trigger).
  Lambda and the local server are a few dozen lines each, so behaviour cannot drift between
  production and a laptop.
- **SQLite on S3, not a database server.** One weekly writer and a few reads a day
  don't need RDS. The tracker writes back with an S3 conditional put (`If-Match` on the
  ETag), so an overlapping run fails loudly instead of overwriting data. The schema is
  versioned with `PRAGMA user_version` and migrates itself, one transaction per step.
- **The API fetches URLs for callers**, so `fetch.py` is treated as an SSRF boundary: it
  refuses non-public addresses and connects to the address it checked, which closes the
  DNS-rebinding gap between "check" and "connect".
- **No model API key in production.** On Claude Platform on AWS each Lambda signs its
  Claude requests with its own IAM role, scoped to one workspace. The only secret, the
  API token for the POST routes, lives in SSM Parameter Store (SecureString) and is
  compared in constant time.
- **The model is asked for structured JSON** (`output_config.format` with a JSON schema)
  rather than parsing prose, and every claim it returns is checked against the draft
  text, so hallucinated quotes never reach the report. An eval set keeps the prompt honest.
- **Refusal fallbacks are on** (`fallbacks: "default"`), so a request a safety classifier
  declines is retried on a fallback model inside the same call instead of failing the run.
- **Failures are partial, not total.** If the claim review fails, the rule checks are
  still returned with the error next to them; if one tracker question fails, the run
  stores the error and carries on.
- **Rules are data.** The registry in `rules.py` drives settings validation, SARIF rule
  metadata, `geo-gate rules`, and a test that fails when this README's rule table drifts.
- **The tracker measures a proxy.** Claude with web search is a stand-in for AI search
  engines, not a copy of ChatGPT or Perplexity. Its value is the trend week over week and
  the list of questions where competitors appear and the brand does not.

## Limitations

- **The tracker is a proxy.** It asks Claude with web search, not ChatGPT, Perplexity or
  Google AI Overviews, and answers vary between runs. Use the trend over several weeks,
  not one run; the report flags runs with too few answers.
- **Mention matching is by name.** Aliases in the config catch product names, but a
  company described without its name is missed, and a common word used as an alias can
  match by accident.
- **The rule checks are heuristics.** Length ranges and GEO hints are guidance; a press
  release or a product page can reasonably break them, which is what settings are for.
- **No model on the current demo deployment.** The public instance runs with
  `Provider=none`, so the claim review and tracker are off there until a model is
  configured.

## Project layout

```
geo_gate/        parser, checks, rules, settings, claim review, evals, tracker, store,
                 GA4, report, HTTP app, Lambda and local adapters, CLI, MCP, SARIF
config/          tracker questions, brand and competitors
content/         drafts checked by the content-gate workflow
evals/           labelled drafts for the claim-review eval
examples/        a failing draft and synthetic GA4 data
infra/           CloudFormation/SAM template, build and deploy scripts
docs/img/        screenshots
tests/           pytest suite (no network, no API key needed)
action.yml       the reusable GitHub Action
Dockerfile       the container image
```

## Development

```powershell
uv venv; uv pip install -e ".[dev,mcp,aws]"
uv run pre-commit install           # ruff, mypy and file hygiene on every commit
uv run pytest -q --cov              # fails below 90% coverage
uv run ruff check .; uv run ruff format --check .; uv run mypy
```

The suite fakes the Anthropic client, S3 and the network, so it runs offline and in CI
without secrets. See [CONTRIBUTING.md](CONTRIBUTING.md) for adding a rule and cutting a
release, and [CHANGELOG.md](CHANGELOG.md) for what changed.
