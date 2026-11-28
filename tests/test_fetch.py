"""The page fetcher: redirects, size limit and error handling, without touching the network."""

from __future__ import annotations

import io
import socket
from email.message import Message
from urllib.error import HTTPError, URLError

import pytest

from geo_gate import fetch as f


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, charset: str = "utf-8") -> None:
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = f"text/html; charset={charset}"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_dns(mapping):
    def getaddrinfo(host, port, type=0):  # noqa: A002 - mirrors socket's signature
        if host not in mapping:
            raise socket.gaierror("unknown host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (mapping[host], 0))]
    return getaddrinfo


@pytest.fixture
def net(monkeypatch):
    monkeypatch.setattr(f.socket, "getaddrinfo", fake_dns({
        "good.example": "93.184.216.34",
        "other.example": "93.184.216.35",
        "evil.example": "10.0.0.7",
    }))
    responses = {}

    def open_(request, timeout):
        result = responses[request.full_url]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(f._opener, "open", open_)
    return responses


def redirect(url, location):
    headers = Message()
    headers["Location"] = location
    return HTTPError(url, 301, "Moved", headers, None)


def test_follows_public_redirects(net):
    net["https://good.example/a"] = redirect("https://good.example/a", "/b")
    net["https://good.example/b"] = redirect("https://good.example/b", "https://other.example/")
    net["https://other.example/"] = FakeResponse("<h1>café</h1>".encode())
    assert f.fetch("https://good.example/a") == "<h1>café</h1>"


def test_refuses_redirect_to_private_address(net):
    net["https://good.example/a"] = redirect("https://good.example/a", "https://evil.example/")
    with pytest.raises(f.FetchError, match="non-public"):
        f.fetch("https://good.example/a")


def test_too_many_redirects(net):
    net["https://good.example/loop"] = redirect("https://good.example/loop", "/loop")
    with pytest.raises(f.FetchError, match="Too many redirects"):
        f.fetch("https://good.example/loop")


def test_size_limit(net, monkeypatch):
    monkeypatch.setattr(f, "MAX_BYTES", 10)
    net["https://good.example/big"] = FakeResponse(b"x" * 50)
    with pytest.raises(f.FetchError, match="larger than"):
        f.fetch("https://good.example/big")


@pytest.mark.parametrize("error, message", [
    (HTTPError("https://good.example/x", 404, "Not Found", Message(), None), "HTTP 404"),
    (URLError("connection refused"), "Could not fetch"),
    (TimeoutError(), "Timed out"),
])
def test_errors_become_fetch_errors(net, error, message):
    net["https://good.example/x"] = error
    with pytest.raises(f.FetchError, match=message):
        f.fetch("https://good.example/x")


def test_unknown_host(net):
    with pytest.raises(f.FetchError, match="Cannot resolve"):
        f.fetch("https://nowhere.example/")
