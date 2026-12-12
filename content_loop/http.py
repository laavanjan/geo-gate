"""Tiny HTTP helper: JSON in/out over urllib so the package has no HTTP dependency."""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from typing import Any

#: ``(method, url, headers, json_body) -> parsed JSON``. Tests and callers can swap it.
JsonTransport = Callable[[str, str, dict[str, str], Any], Any]


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: Any, timeout: float = 30
) -> Any:
    if not url.startswith("https://"):
        raise ValueError(f"refusing non-https API url: {url}")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(  # noqa: S310 - scheme checked above
        url, data=data, method=method, headers={"content-type": "application/json", **headers}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read())
