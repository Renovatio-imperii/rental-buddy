"""Small Oxylabs Web Scraper API adapter using only the Python standard library."""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from typing import Any

from .base import unresolved, verified


ENDPOINT = "https://realtime.oxylabs.io/v1/queries"


def fetch_public_url(url: str, render: bool = False) -> dict[str, Any]:
    username = os.getenv("OXYLABS_USERNAME", "")
    password = os.getenv("OXYLABS_PASSWORD", "")
    if not username or not password:
        return unresolved("oxylabs", "missing_credentials", requested_url=url)
    payload: dict[str, Any] = {"source": "universal", "url": url}
    if render:
        payload["render"] = "html"
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Basic {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=150) as response:
            result = json.loads(response.read().decode("utf-8"))
        return verified("oxylabs", url, result)
    except urllib.error.HTTPError as exc:
        return unresolved("oxylabs", f"http_{exc.code}", requested_url=url)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return unresolved("oxylabs", type(exc).__name__, requested_url=url)

