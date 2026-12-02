"""The page fetcher: SSRF guards, DNS pinning, redirects, limits and errors. No network."""

from __future__ import annotations

import socket
from email.message import Message

import pytest

from geo_gate import fetch as f


def headers(content_type: str = "text/html; charset=utf-8", **extra: str) -> Message:
    msg = Message()
    if content_type:
        msg["Content-Type"] = content_type
    for key, value in extra.items():
        msg[key] = value
    return msg


def ok(body: bytes, content_type: str = "text/html; charset=utf-8") -> f._Reply:
    return f._Reply(200, headers(content_type), body)


def redirect(location: str, status: int = 301) -> f._Reply:
    return f._Reply(status, headers(Location=location), b"")


@pytest.fixture
def net(monkeypatch):
    """Fake DNS plus a fake transport keyed by URL; records every lookup and request."""
    dns = {
        "good.example": ["93.184.216.34"],
        "other.example": ["93.184.216.35"],
        "evil.example": ["10.0.0.7"],
        "mixed.example": ["93.184.216.36", "127.0.0.1"],
        "v6.example": ["2606:2800:220:1:248:1893:25c8:1946"],
    }
    lookups: list[str] = []
    sent: list[f._Target] = []
    replies: dict[str, object] = {}

    def getaddrinfo(host, port, type=0):
        lookups.append(host)
        if host not in dns:
            raise socket.gaierror("unknown host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in dns[host]]

    def request(target, deadline):
        sent.append(target)
        reply = replies[target.url]
        if isinstance(reply, BaseException):
            raise reply
        return reply

    monkeypatch.setattr(f.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(f, "_request", request)
    return type("Net", (), {"dns": dns, "lookups": lookups, "sent": sent, "replies": replies})


def test_follows_public_redirects(net):
    net.replies["https://good.example/a"] = redirect("/b")
    net.replies["https://good.example/b"] = redirect("https://other.example/", 308)
    net.replies["https://other.example/"] = ok("<h1>café</h1>".encode())
    assert f.fetch("https://good.example/a") == "<h1>café</h1>"
    assert [t.ip for t in net.sent] == ["93.184.216.34", "93.184.216.34", "93.184.216.35"]


def test_connects_to_the_address_it_checked(net):
    """DNS rebinding: the host is looked up once per hop and that exact IP is used."""
    net.replies["https://good.example/"] = ok(b"<p>hi</p>")
    f.fetch("https://good.example/")
    assert net.lookups == ["good.example"]
    assert net.sent[0].ip == "93.184.216.34" and net.sent[0].host == "good.example"


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("https://evil.example/", "non-public"),
        ("https://mixed.example/", "non-public"),  # one bad address is enough to refuse
        ("https://good.example:22/", "Port 22"),
        ("https://good.example:99999/", "invalid port"),
        ("ftp://good.example/", "Only http"),
        ("file:///etc/passwd", "Only http"),
        ("https://nowhere.example/", "Cannot resolve"),
    ],
)
def test_refuses(net, url, message):
    with pytest.raises(f.FetchError, match=message):
        f.fetch(url)
    assert net.sent == []


def test_ipv6_public_hosts_are_allowed(net):
    net.replies["https://v6.example/"] = ok(b"ok", "text/plain")
    assert f.fetch("https://v6.example/") == "ok"


def test_refuses_redirect_to_private_address(net):
    net.replies["https://good.example/a"] = redirect("https://evil.example/")
    with pytest.raises(f.FetchError, match="non-public"):
        f.fetch("https://good.example/a")
    assert len(net.sent) == 1


def test_too_many_redirects(net):
    net.replies["https://good.example/loop"] = redirect("/loop")
    with pytest.raises(f.FetchError, match="Too many redirects"):
        f.fetch("https://good.example/loop")
    assert len(net.sent) == f.MAX_REDIRECTS + 1


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (f._Reply(404, headers(), b""), "HTTP 404"),
        (ok(b"%PDF", "application/pdf"), "application/pdf, not an HTML page"),
        (f.FetchError("https://good.example/x is larger than 3 MB."), "larger than"),
        (ConnectionRefusedError("refused"), "Could not fetch"),
        (TimeoutError(), "Timed out"),
    ],
)
def test_errors_become_fetch_errors(net, reply, message):
    net.replies["https://good.example/x"] = reply
    with pytest.raises(f.FetchError, match=message):
        f.fetch("https://good.example/x")


def test_charset_from_headers_and_unknown_charsets(net):
    net.replies["https://good.example/latin"] = ok(
        "café".encode("latin-1"), "text/html; charset=latin-1"
    )
    net.replies["https://good.example/odd"] = ok(b"plain", "text/html; charset=no-such-charset")
    assert f.fetch("https://good.example/latin") == "café"
    assert f.fetch("https://good.example/odd") == "plain"


# --------------------------------------------------------------------------- transport


class FakeSocket:
    def __init__(self, response: bytes) -> None:
        self.response = response
        self.sent = b""

    def sendall(self, data: bytes) -> None:
        self.sent += data

    def makefile(self, mode: str, *args, **kwargs):
        import io

        return io.BytesIO(self.response)

    def close(self) -> None:
        pass


def transport(monkeypatch, response: bytes) -> tuple[list, FakeSocket]:
    sock = FakeSocket(response)
    addresses: list = []

    def create_connection(address, timeout=None, *args):
        addresses.append(address)
        return sock

    monkeypatch.setattr(f.socket, "create_connection", create_connection)
    return addresses, sock


def target(path: str = "/page?q=1") -> f._Target:
    return f._Target(
        "http://good.example" + path, "http", "good.example", 80, path, "93.184.216.34"
    )


def test_request_dials_the_pinned_ip_and_sends_the_host_header(monkeypatch):
    raw = b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 5\r\n\r\nhello"
    addresses, sock = transport(monkeypatch, raw)
    reply = f._request(target(), deadline=float("inf"))
    assert addresses == [("93.184.216.34", 80)]
    assert sock.sent.startswith(b"GET /page?q=1 HTTP/1.1\r\n")
    assert b"Host: good.example\r\n" in sock.sent
    assert reply.status == 200 and reply.body == b"hello"


def test_request_enforces_the_size_cap_while_reading(monkeypatch):
    monkeypatch.setattr(f, "MAX_BYTES", 10)
    raw = b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n" + b"x" * 50
    transport(monkeypatch, raw)
    with pytest.raises(f.FetchError, match="larger than"):
        f._request(target(), deadline=float("inf"))


def test_request_enforces_the_overall_deadline(monkeypatch):
    raw = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"
    transport(monkeypatch, raw)
    with pytest.raises(f.FetchError, match="Timed out"):
        f._request(target(), deadline=0)


def test_https_connection_verifies_the_host_name(monkeypatch):
    addresses, _ = transport(monkeypatch, b"")
    wrapped = {}

    def wrap_socket(sock, server_hostname=None):
        wrapped["host"] = server_hostname
        return sock

    conn = f._PinnedHTTPSConnection("good.example", 443, "93.184.216.34", timeout=5)
    monkeypatch.setattr(conn._tls, "wrap_socket", wrap_socket)
    conn.connect()
    assert addresses == [("93.184.216.34", 443)]
    assert wrapped == {"host": "good.example"}
    assert conn._tls.verify_mode.name == "CERT_REQUIRED" and conn._tls.check_hostname
