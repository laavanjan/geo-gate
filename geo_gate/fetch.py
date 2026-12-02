"""Fetch a public web page for checking, with guards for running behind an API.

The API accepts a URL from the caller, so this is an SSRF boundary:

* Only http(s) on the usual web ports, and only hosts whose every address is public
  (no localhost, private ranges, link-local, or the 169.254.169.254 metadata endpoint).
* **No DNS rebinding.** The host is resolved once, the address is checked, and the
  connection goes to that exact address (TLS still verifies the host name). A second
  lookup that returns 127.0.0.1 never happens.
* Every redirect is checked the same way, and there are at most ``MAX_REDIRECTS``.
* The body is capped at ``MAX_BYTES`` and the whole fetch at ``DEADLINE`` seconds, so
  a server that drips one byte at a time cannot hold the function open.
* Only HTML or plain text is accepted.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from email.message import Message
from urllib.parse import urljoin, urlparse

from . import __version__

MAX_BYTES = 3 * 1024 * 1024
TIMEOUT = 10  # per socket operation
DEADLINE = 20  # for the whole fetch, redirects included
MAX_REDIRECTS = 4
ALLOWED_PORTS = frozenset({80, 443, 8080, 8443})
USER_AGENT = f"geo-gate/{__version__} (+https://github.com/laavanjan/geo-gate)"
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")


class FetchError(ValueError):
    """The page could not be fetched, or fetching it is not allowed."""


@dataclass
class _Target:
    url: str
    scheme: str
    host: str
    port: int
    path: str
    ip: str


def _resolve(url: str) -> _Target:
    """Parse ``url`` and resolve its host to one checked, public IP address."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise FetchError("Only http(s) URLs with a host name can be checked.")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise FetchError("The URL has an invalid port.") from exc
    if port not in ALLOWED_PORTS:
        raise FetchError(f"Port {port} is not allowed; use 80, 443, 8080 or 8443.")
    host = parsed.hostname
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"Cannot resolve {host}.") from exc
    if not infos:
        raise FetchError(f"Cannot resolve {host}.")
    ips = []
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        # Every address must be public: a mixed answer is how rebinding attacks start.
        if not ip.is_global or ip.is_multicast:
            raise FetchError(f"{host} resolves to a non-public address.")
        ips.append(str(ip))
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return _Target(url, parsed.scheme, host, port, path, ips[0])


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Connects to an address resolved and checked in advance, not to a fresh lookup."""

    def __init__(self, host: str, port: int, ip: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to a pinned address; the certificate is still checked against the host name."""

    def __init__(self, host: str, port: int, ip: str, timeout: float) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=self._tls)
        self._ip = ip

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._tls.wrap_socket(sock, server_hostname=self.host)


@dataclass
class _Reply:
    status: int
    headers: Message
    body: bytes


def _request(target: _Target, deadline: float) -> _Reply:
    """One GET to the pinned address. Tests replace this function."""
    cls = _PinnedHTTPSConnection if target.scheme == "https" else _PinnedHTTPConnection
    conn = cls(target.host, target.port, target.ip, timeout=TIMEOUT)
    try:
        conn.request(
            "GET",
            target.path,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,text/plain;q=0.5",
                "Accept-Encoding": "identity",
            },
        )
        response = conn.getresponse()
        body = b""
        if 200 <= response.status < 300:
            chunks: list[bytes] = []
            size = 0
            while chunk := response.read1(64 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise FetchError(f"{target.url} is larger than {MAX_BYTES // 2**20} MB.")
                if time.monotonic() > deadline:
                    raise FetchError(f"Timed out fetching {target.url}.")
                chunks.append(chunk)
            body = b"".join(chunks)
        return _Reply(response.status, response.headers, body)
    finally:
        conn.close()


def fetch(url: str) -> str:
    """Fetch ``url`` and return its text, following up to ``MAX_REDIRECTS`` redirects."""
    deadline = time.monotonic() + DEADLINE
    for _ in range(MAX_REDIRECTS + 1):
        target = _resolve(url)
        try:
            reply = _request(target, deadline)
        except FetchError:
            raise
        except TimeoutError as exc:
            raise FetchError(f"Timed out fetching {url}.") from exc
        except ssl.SSLError as exc:
            raise FetchError(f"TLS error fetching {url}: {exc.reason or exc}") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise FetchError(f"Could not fetch {url}: {exc}") from exc
        if reply.status in _REDIRECTS and reply.headers.get("Location"):
            url = urljoin(url, reply.headers["Location"])
            continue
        if not 200 <= reply.status < 300:
            raise FetchError(f"{url} returned HTTP {reply.status}.")
        content_type = reply.headers.get_content_type()
        if reply.headers.get("Content-Type") and content_type not in _TEXT_TYPES:
            raise FetchError(f"{url} is {content_type}, not an HTML page.")
        charset = reply.headers.get_content_charset() or "utf-8"
        try:
            return reply.body.decode(charset, errors="replace")
        except LookupError:  # an unknown charset name
            return reply.body.decode("utf-8", errors="replace")
    raise FetchError(f"Too many redirects from {url}.")
