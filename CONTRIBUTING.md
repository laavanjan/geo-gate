# Contributing

Small, focused pull requests are easiest to review.

## Set up

```powershell
uv venv; uv pip install -e ".[dev]"
uv run pre-commit install
```

## Before opening a pull request

```powershell
uv run pytest -q --cov         # coverage must stay at 90% or more
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

Tests never touch the network or need an API key: the Search Console, SERP, embedding and
Claude clients are all faked through small `Protocol`s and injectable transports.

## Where things live

| Step | Module |
|---|---|
| Decay detection (GSC) | `content_loop/gsc.py` |
| SERP + competitor scraping | `content_loop/serp.py`, `content_loop/web.py` |
| Gap analysis | `content_loop/gaps.py` |
| Diff-based drafting | `content_loop/draft.py` |
| Indexing + vector store | `content_loop/indexer.py`, `embeddings.py`, `store.py` |
| Link matching + anchors | `content_loop/linking.py` |
| Closed loop + guardrail | `content_loop/loop.py` |

A new SERP provider, embedder or vector store only needs to satisfy the matching `Protocol`.
