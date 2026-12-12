import io
import urllib.error

import pytest

from content_loop import http, web
from content_loop.llm import AnthropicLLM, parse_json
from content_loop.serp import Serper


def test_serper_maps_results_and_requires_key(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SERPER_API_KEY"):
        Serper().search("q")
    seen = {}

    def transport(method, url, headers, body):
        seen.update(headers=headers, body=body)
        return {"organic": [{"title": "T", "link": "https://a.example", "snippet": "s"}]}

    (r,) = Serper("k", transport).search("vector db", 3)
    assert (r.position, r.url) == (1, "https://a.example")
    assert seen["headers"]["x-api-key"] == "k" and seen["body"] == {"q": "vector db", "num": 3}


def test_parse_json_variants():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json("Sure! [1, 2] done") == [1, 2]
    assert parse_json("no json") is None
    assert parse_json("{broken") is None


def test_anthropic_wrapper_joins_text_blocks():
    class Block:
        def __init__(self, type, text=""):
            self.type, self.text = type, text

    class Client:
        class messages:
            @staticmethod
            def create(**kw):
                assert kw["model"] and kw["system"] == "sys"
                return type(
                    "M",
                    (),
                    {"content": [Block("text", "a"), Block("tool_use"), Block("text", "b")]},
                )

    assert AnthropicLLM(client=Client()).complete("sys", "hi") == "ab"


def test_transport_rejects_plain_http():
    with pytest.raises(ValueError, match="https"):
        http.urllib_transport("GET", "http://x.example", {}, None)


def test_fetch_html_follows_redirects_safely(monkeypatch):
    monkeypatch.setattr(web, "check_public_url", lambda url: None)
    hops = []

    class Resp(io.BytesIO):
        headers = type("H", (), {"get_content_charset": staticmethod(lambda: "utf-8")})()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class Opener:
        def open(self, req, timeout):
            hops.append(req.full_url)
            if len(hops) == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 302, "found", {"location": "/final"}, None
                )
            return Resp(b"<h1>ok</h1>")

    monkeypatch.setattr(web.urllib.request, "build_opener", lambda *a: Opener())
    assert web.fetch_html("https://a.example/start") == "<h1>ok</h1>"
    assert hops == ["https://a.example/start", "https://a.example/final"]


def test_redirect_loop_is_cut_off(monkeypatch):
    monkeypatch.setattr(web, "check_public_url", lambda url: None)

    class Opener:
        def open(self, req, timeout):
            raise urllib.error.HTTPError(req.full_url, 301, "m", {"location": "/again"}, None)

    monkeypatch.setattr(web.urllib.request, "build_opener", lambda *a: Opener())
    with pytest.raises(web.UnsafeUrl, match="redirects"):
        web.fetch_html("https://a.example/")


def test_markdown_to_page_detects_structure():
    p = web.markdown_to_page(
        "# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- x\n\n```py\nx\n```\n", "/a"
    )
    assert p.has_table and p.has_code and p.list_count == 1
