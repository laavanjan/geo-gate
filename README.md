# geo-gate

[![CI](https://github.com/laavanjan/geo-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/laavanjan/geo-gate/actions/workflows/ci.yml)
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

Marketing teams publish blogs, press releases and case studies every week. Two questions
come up every time:

1. *Is this draft ready?* Title and meta description, one H1, valid structured data, no
   leftover TODOs, and no claims that legal or a journalist will pick apart.
2. *Are we showing up in AI search?* When a buyer asks ChatGPT, Perplexity or Claude "what
   are the best platforms for building AI agents on private data?", is our brand in the
   answer, and is our site cited?

geo-gate answers both, from the command line, from a GitHub pull request, from any MCP
client such as Claude Code or Claude Desktop, and from a small API on AWS that rebuilds a
report every week.

**Before publishing**: the Try-it page, the CLI, a GitHub pull request check or an MCP client.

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

## What it does

| Part | What | Where |
|---|---|---|
| Rule checks | Title/description length, one H1, heading order, slug and canonical URL, thin content, placeholders, link hygiene, image alt text, JSON-LD validity and required Article fields, answer-first opening, question headings, statistics without sources | [`geo_gate/checks.py`](geo_gate/checks.py) |
| Claim review | Claude flags statistics, superlatives, comparisons and compliance claims that need a source or softer wording; quotes it did not find in the draft are dropped | [`geo_gate/claims.py`](geo_gate/claims.py) |
| Visibility tracker | Asks each buyer question with the web search tool, records which companies are named, in what order, and which domains are cited | [`geo_gate/visibility.py`](geo_gate/visibility.py), [`config/tracker.yaml`](config/tracker.yaml) |
| GA4 | Imports a GA4 CSV export or pulls from the GA4 Data API; separates sessions from AI assistants (chatgpt.com, perplexity.ai, claude.ai, …) | [`geo_gate/ga4.py`](geo_gate/ga4.py) |
| Report | SQL over SQLite: share of voice with change vs last run, by-topic rates, "competitors named, we were not" gaps, most-cited domains, AI-referred traffic and landing pages, run cost | [`geo_gate/report.py`](geo_gate/report.py) |
| MCP server | `check_draft`, `check_file`, `check_url`, `weekly_report`, `visibility_gaps` | [`geo_gate/mcp_server.py`](geo_gate/mcp_server.py) |
| CI/CD | Lint, tests and a Lambda bundle build on every push; the content gate blocks PRs whose drafts fail; `main` deploys to AWS after CI passes | [`.github/workflows/`](.github/workflows/) |
| AWS | Two Lambdas, S3, EventBridge, SSM, CloudWatch alarms | [`infra/template.yaml`](infra/template.yaml) |

## The rules

Each finding is an **error** (blocks publishing), a **warning** or a **tip**. The score
starts at 100 and loses 15 per error and 5 per warning; tips cost nothing. A page passes
when it has no errors.

| Area | Check | Severity | Rule |
|---|---|---|---|
| Search basics | `seo.title` | error | The page has a title |
| | `seo.title_length` | warning | Title is 30-60 characters |
| | `seo.description` | error | The page has a meta description |
| | `seo.description_length` | warning | Description is 70-160 characters |
| | `seo.h1` | error | Exactly one H1 (in Markdown, the front-matter title counts as the H1) |
| | `seo.heading_order` | warning | Headings don't skip levels (H2 then H4) |
| | `seo.slug`, `seo.slug_length` | warning | Slug is lowercase-with-hyphens and under 75 characters |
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
| Claims (Claude, optional) | `claims.*` | error / warning / tip | Statistics, superlatives, comparisons, customer results and compliance claims, rated high / medium / low risk |

## Quick start

```powershell
uv venv; uv pip install -e ".[dev,mcp,aws]"
uv run geo-gate check content/sovereign-ai-guide.md       # passes, 100/100
uv run geo-gate check examples/bad-draft.md               # fails with 5 errors, exit code 1
```

With an Anthropic API key (`$env:ANTHROPIC_API_KEY = "..."`):

```powershell
uv run geo-gate check examples/bad-draft.md --llm         # adds the claim review
uv run geo-gate track --limit 3                           # 3 questions, a few cents
uv run geo-gate import-ga4 examples/ga4-sample.csv        # synthetic sample data
uv run geo-gate report --format html --out build/report.html
```

`--json` prints machine-readable results; `--fail-on warn` makes warnings block too, and
`--min-score 85` fails any page scoring below 85. In GitHub Actions, findings appear as
inline annotations on the pull request. If the `geo-gate` script is not on PATH, use
`python -m geo_gate` instead.

## Using it from an MCP client

`geo-gate mcp` runs an MCP server over stdio. To use it from Claude Code, register it
from the project folder:

```powershell
claude mcp add geo-gate -- uv run --extra mcp geo-gate mcp
```

For other clients, add a server whose command is `uv` with the arguments
`run --extra mcp geo-gate mcp`. Then ask something like "check content/my-post.md and
fix what fails": the assistant calls `check_file`, edits the draft, and re-checks until
it passes. Set `GEO_GATE_DB` if your database is not at `data/geo_gate.db`.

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

| Route | Auth | Does |
|---|---|---|
| `GET /` | public | "Try it" page: paste a draft or enter a URL and see the score and fixes. `/?url=https://…` runs a check on load, so a result can be shared as a link |
| `POST /api/try` | public | The same check as JSON; rule checks only (never calls a model), bodies up to 200 KB |
| `GET /report` | public | Latest HTML report |
| `GET /report.json` | public | Same data as JSON |
| `GET /health` | public | Liveness |
| `POST /check` | bearer token | `{"content": "...", "format": "markdown"}` or `{"url": "..."}`, plus `"review_claims": true` for the Claude review |
| `POST /track` | bearer token | Starts a tracker run in the background |

### Continuous deployment

Every push to `main` that passes CI is deployed by
[`.github/workflows/deploy.yml`](.github/workflows/deploy.yml), followed by a smoke test
(`/health` answers, `POST /check` without a token gets 401). It can also be started by
hand from the Actions tab.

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

## Design notes

- **SQLite on S3, not a database server.** One weekly writer and a few reads a day
  don't need RDS. The tracker writes back with an S3 conditional put (`If-Match` on the
  ETag), so an overlapping run fails loudly instead of overwriting data.
- **The API fetches URLs for callers**, so `fetch.py` refuses non-public addresses
  (localhost, private ranges, the 169.254.169.254 metadata endpoint), re-checks each
  redirect, and caps size and time.
- **No model API key in production.** On Claude Platform on AWS each Lambda signs its
  Claude requests with its own IAM role, scoped to one workspace. The only secret, the
  API token for the POST routes, lives in SSM Parameter Store (SecureString) and is
  compared in constant time.
- **The model is asked for structured JSON** (`output_config.format` with a JSON schema)
  rather than parsing prose, and every claim it returns is checked against the draft
  text, so hallucinated quotes never reach the report.
- **Refusal fallbacks are on** (`fallbacks: "default"`), so a request a safety classifier
  declines is retried on a fallback model inside the same call instead of failing the run.
- **Failures are partial, not total.** If the claim review fails, the rule checks are
  still returned with the error next to them; if one tracker question fails, the run
  stores the error and carries on.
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
  release or a product page can reasonably break them.
- **No model on the current demo deployment.** The public instance runs with
  `Provider=none`, so the claim review and tracker are off there until a model is
  configured.

## Project layout

```
geo_gate/        content parser, checks, claim review, tracker, store, GA4, report, CLI, MCP, Lambda
config/          tracker questions, brand and competitors
content/         drafts checked by the content-gate workflow
examples/        a failing draft and synthetic GA4 data
infra/           CloudFormation/SAM template, build and deploy scripts
tests/           pytest suite (no network, no API key needed)
```

## Tests

```powershell
uv run pytest -q
uv run ruff check .
```

The suite fakes the Anthropic client and S3, so it runs offline and in CI without secrets.
