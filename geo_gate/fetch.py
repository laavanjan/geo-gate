"""Fetch a public web page for checking, with guards for running behind an API.

The API accepts a URL from the caller, so the fetch refuses anything that is
not a public http(s) address (no localhost, private ranges or cloud metadata
endpoints), re-checks every redirect, and caps size and time.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.request
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse

MAX_BYTES = 3 * 1024 * 1024
TIMEOUT = 10
MAX_REDIRECTS = 4
USER_AGENT = "geo-gate/0.1 (+content checker)"


class FetchError(ValueError):
    pass


def _assert_public(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise FetchError("Only http(s) URLs with a host name can be checked.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"Cannot resolve {parsed.hostname}.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:
            raise FetchError(f"{parsed.hostname} resolves to a non-public address.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401 - urllib hook
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def fetch(url: str) -> str:
    for _ in range(MAX_REDIRECTS + 1):
        _assert_public(url)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with _opener.open(request, timeout=TIMEOUT) as response:
                body = response.read(MAX_BYTES + 1)
                charset = response.headers.get_content_charset() or "utf-8"
        except HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308) and exc.headers.get("Location"):
                url = urljoin(url, exc.headers["Location"])
                continue
            raise FetchError(f"{url} returned HTTP {exc.code}.") from exc
        except URLError as exc:
            raise FetchError(f"Could not fetch {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise FetchError(f"Timed out fetching {url}.") from exc
        if len(body) > MAX_BYTES:
            raise FetchError(f"{url} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
        return body.decode(charset, errors="replace")
    raise FetchError(f"Too many redirects from {url}.")
