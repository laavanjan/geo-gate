import pytest

from content_loop.embeddings import HashingEmbedder, OpenAIEmbedder, cosine, make_embedder
from content_loop.indexer import docs_from_markdown_dir, index_docs, sitemap_urls, slug_for
from content_loop.linking import (
    LinkAgent,
    apply_suggestions,
    linked_slugs,
    paragraphs,
    usable_anchor,
)
from content_loop.store import Doc, JsonStore

EMB = HashingEmbedder()

RAG = (
    "# RAG pipelines\n\nRetrieval augmented generation pipelines combine a vector database with "
    "a language model so answers cite your own documents and stay current over time.\n"
)
VEC = (
    "# Vector database guide\n\nA vector database stores embeddings and makes similarity search "
    "fast, which is the retrieval step behind most retrieval augmented generation pipelines today.\n"
)
COOK = "# Sourdough\n\nFlour water and salt make a loaf after a long slow fermentation in a warm kitchen.\n"


@pytest.fixture
def content(tmp_path):
    (tmp_path / "rag.md").write_text(
        "---\ntitle: RAG pipelines\nkeywords: [rag, retrieval]\n---\n" + RAG.split("\n", 1)[1]
    )
    (tmp_path / "vectors.md").write_text(VEC)
    (tmp_path / "bread").mkdir()
    (tmp_path / "bread" / "sourdough.md").write_text(COOK)
    return tmp_path


def test_cosine_and_embedder_determinism():
    a, b = EMB.embed(["vector database"]), EMB.embed(["vector database"])
    assert a == b and cosine(a[0], b[0]) > 0.999
    assert (
        cosine(EMB.embed(["vector database search"])[0], EMB.embed(["bread flour yeast"])[0]) < 0.2
    )


def test_make_embedder_and_openai_batches():
    assert isinstance(make_embedder("hashing"), HashingEmbedder)
    with pytest.raises(ValueError, match="unknown embedder"):
        make_embedder("nope")
    seen = []

    def transport(method, url, headers, body):
        seen.append(body["model"])
        return {
            "data": [{"index": i, "embedding": [1.0]} for i in reversed(range(len(body["input"])))]
        }

    out = OpenAIEmbedder(api_key="k", transport=transport).embed(["a"] * 70)
    assert len(out) == 70 and len(seen) == 2


def test_sitemap_and_slug():
    xml = "<urlset><url><loc>https://x.com/a/</loc></url><url><loc> https://x.com/b </loc></url></urlset>"
    assert sitemap_urls(xml) == ["https://x.com/a/", "https://x.com/b"]
    assert slug_for("https://x.com/blog/post/") == "/blog/post"
    assert slug_for("blog/index") == "/blog"


def test_index_is_incremental_and_persists(content, tmp_path):
    store = JsonStore(tmp_path / "s.json")
    docs = docs_from_markdown_dir(content, "https://x.com")
    assert {d.slug for d in docs} == {"/rag", "/vectors", "/bread/sourdough"}
    assert index_docs(docs, store, EMB) == 3
    assert index_docs(docs_from_markdown_dir(content, "https://x.com"), store, EMB) == 0
    store.save()
    assert len(JsonStore(tmp_path / "s.json").all()) == 3


def test_linked_slugs_and_paragraphs():
    body = "See [x](/a) and <a href='https://s.com/b/'>y</a>.\n\n```\ncode block here that is long enough to be counted as words ok\n```\n\n- list\n"
    assert linked_slugs(body) == {"/a", "/b"}
    assert paragraphs(body) == []


def test_usable_anchor_rules():
    p = "Read about the vector database [here](/x) and `vector database` too."
    assert not usable_anchor(p, "click here")
    assert not usable_anchor(p, "missing phrase")
    assert not usable_anchor("a [vector database](/x) b", "vector database")  # already a link
    assert usable_anchor("We use a vector database daily.", "vector database")


def test_bidirectional_suggestions_and_dedupe(content):
    store = JsonStore()
    index_docs(docs_from_markdown_dir(content, ""), store, EMB)
    agent = LinkAgent(store, EMB, threshold=0.2)
    rag = store.get("/rag")
    suggestions = agent.suggest(rag)
    pairs = {(s.direction, s.source_url, s.target_url) for s in suggestions}
    assert ("outbound", "/rag", "/vectors") in pairs
    assert ("inbound", "/vectors", "/rag") in pairs
    assert not any("sourdough" in s.target_url or "sourdough" in s.source_url for s in suggestions)
    for s in suggestions:
        assert f"]({store.get(s.target_url).slug})" in s.after
        assert s.anchor.lower() not in {"here", "click here"}


def test_already_linked_is_not_suggested(content):
    store = JsonStore()
    docs = docs_from_markdown_dir(content, "")
    for d in docs:
        if d.slug == "/rag":
            d.body = d.body.replace("vector database", "[vector database](/vectors)")
    index_docs(docs, store, EMB)
    out = LinkAgent(store, EMB, threshold=0.2).suggest(store.get("/rag"))
    assert not [s for s in out if s.direction == "outbound" and s.target_url == "/vectors"]


def test_llm_anchor_must_be_in_paragraph(content):
    class Bad:
        def complete(self, system, prompt, max_tokens=0):
            return '{"anchor": "totally invented"}'

    store = JsonStore()
    index_docs(docs_from_markdown_dir(content, ""), store, EMB)
    assert LinkAgent(store, EMB, Bad(), threshold=0.2).suggest(store.get("/rag")) == []


def test_apply_suggestions(content):
    store = JsonStore()
    index_docs(docs_from_markdown_dir(content, ""), store, EMB)
    s = [
        x
        for x in LinkAgent(store, EMB, threshold=0.2).suggest(store.get("/rag"))
        if x.direction == "outbound"
    ]
    new = apply_suggestions(store.get("/rag").body, s)
    assert "](/vectors)" in new
    assert Doc("/z", "/z", "z", "").vector == []
