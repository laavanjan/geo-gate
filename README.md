# content-loop

[![CI](https://github.com/laavanjan/content-loop/actions/workflows/ci.yml/badge.svg)](https://github.com/laavanjan/content-loop/actions/workflows/ci.yml)
![Python 3.11 | 3.12 | 3.13](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Two agents that keep a content site from losing traffic, working as one closed loop.**

| Agent | What it does |
|---|---|
| **Content Refresh & Decay Agent** | Finds pages whose Search Console performance is slipping, compares them with what ranks now, and drafts small, reviewable edits as a diff. |
| **Automated Internal Linking Agent** | Embeds every article and, for a new or updated page, suggests links in both directions with natural anchor text and an exact before/after paragraph. |

## 1. Content Refresh & Decay Agent

1. **Decay detection** (`gsc.py`). `searchanalytics.query` over two rolling windows (last 30 days
   vs the 30 before, or `--yoy`). A URL is flagged when
   - impressions are stable (within 10%) but clicks or CTR fell 20%+: **snippet fatigue**; or
   - impressions fell 20%+ and average position is 1.0+ worse: **staleness or stronger competitors**.

   The queries that lost the most clicks are attached to each URL.
2. **SERP and competitors** (`serp.py`, `web.py`). The top declining queries go to a SERP API
   (Serper built in; any `SerpProvider` works). The top results are fetched through an SSRF-safe
   fetcher and cleaned into Markdown with heading trees, lists, tables, code blocks and entities.
3. **Gap analysis** (`gaps.py`): *missing subtopics* that most competitors cover, *outdated facts*
   (old years, dated statistics, deprecated markers), and *format mismatches* (tables, code,
   lists, a short opening definition).
4. **Diff-based drafting** (`draft.py`). Claude proposes surgical edits only: new `H2`/`H3`
   sections inserted after a named heading, exact-text replacements, a new title or meta
   description. Edits whose anchors do not match the page are dropped, never guessed. You get a
   `.patch` and a `.review.md` per page. Nothing is written unless you pass `--apply`.

## 2. Automated Internal Linking Agent

1. **Index** (`indexer.py`). Sitemap or a Markdown/MDX folder, embedded with
   `text-embedding-3-small` (or offline with `--embedder hashing`) into a vector store
   (`store.py`: file-backed; implement `VectorStore` for Qdrant, Chroma or pgvector).
   Unchanged articles are not re-embedded.
2. **Bi-directional matching** (`linking.py`). One similarity search gives outbound links (new
   page to older ones) and inbound links (older pages to the new one). Neighbours under the
   threshold (default cosine 0.78) and pages already linked are skipped.
3. **Anchor and paragraph** (`linking.py`). The best-fitting prose paragraph is chosen, then
   Claude picks anchor text that already appears in it. Generic anchors ("click here"), anchors
   inside existing links or code, and a repeated anchor for the same target are rejected. The
   output is the exact before/after paragraph with `[anchor](/target-slug)`.

## 3. The closed loop (`loop.py`)

- **Trigger chain.** With `--apply`, a refreshed page is re-embedded and sent straight to the
  linking agent, so it picks up links to newer related posts.
- **Cannibalization guardrail.** If a declining query is ranked by two URLs that overlap
  semantically (cosine 0.85+), the loop recommends merging and redirecting the weaker URL and
  skips refreshing both.

## Use it

```powershell
uv venv; uv pip install -e ".[dev]"
$env:GSC_ACCESS_TOKEN = "..."   # OAuth token, webmasters.readonly
$env:SERPER_API_KEY   = "..."
$env:OPENAI_API_KEY   = "..."   # embeddings
$env:ANTHROPIC_API_KEY = "..."  # drafting and anchors

content-loop index   --content-dir content --base-url https://example.com
content-loop detect  --site sc-domain:example.com
content-loop refresh --site sc-domain:example.com --content-dir content --base-url https://example.com
content-loop refresh ... --apply          # write edits, then run the linking agent
content-loop link content/new-post.md --apply
```

`--no-llm` uses heuristics only. `--gsc-export CURRENT PREVIOUS` reads saved API responses
instead of calling Search Console. `examples/` has a small offline demo.

## Design notes

- Standard library HTTP; the only runtime dependencies are `anthropic` and `pyyaml`.
- Every external service sits behind a `Protocol` or an injectable transport, so tests need no
  network or keys.
- Competitor pages are fetched only over http(s), only from public addresses, with every
  redirect re-checked.
- mypy (`disallow_untyped_defs`), Ruff with bandit rules, 90% coverage enforced.
