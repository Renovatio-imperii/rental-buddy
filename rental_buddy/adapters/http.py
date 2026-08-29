"""Tiny stdlib HTTP JSON helper shared by the live enrichment adapters."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "RentalBuddy-Hackathon/0.1 (Daytona HackSprint demo)"


class AdapterHTTPError(Exception):
    """Raised so every adapter can convert transport failure into an unresolved state."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return _execute(request, timeout)


def post_json(
    url: str,
    body: dict[str, Any] | str,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
) -> Any:
    data = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
    content_type = (
        "application/x-www-form-urlencoded" if isinstance(body, str) else "application/json"
    )
    request = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": USER_AGENT, "Content-Type": content_type, **(headers or {})},
        method="POST",
    )
    return _execute(request, timeout)


def _execute(request: urllib.request.Request, timeout: int) -> Any:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise AdapterHTTPError(f"http_{exc.code}") from exc
    except urllib.error.URLError as exc:
        raise AdapterHTTPError(f"network_{type(exc.reason).__name__}") from exc
    except TimeoutError as exc:
        raise AdapterHTTPError("timeout") from exc
    except json.JSONDecodeError as exc:
        raise AdapterHTTPError("invalid_json") from exc
