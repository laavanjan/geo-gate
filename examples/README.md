The four example posts in `examples/content/` are listed on `examples/blog.html`. The chunking post
contains a dated statistic, so the refresh agent flags it.

Try it offline with the hashing embedder (no API keys):

```powershell
content-loop index --content-dir examples/content --embedder hashing --no-llm
content-loop link examples/content/rag-pipelines.md --content-dir examples/content --embedder hashing --no-llm --threshold 0.2
content-loop detect --gsc-export examples/gsc-current.json examples/gsc-previous.json
```
