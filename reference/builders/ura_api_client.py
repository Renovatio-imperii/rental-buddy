"""Small shared URA API client for sales and rental fetchers."""

from __future__ import annotations

import importlib.util
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


CONFIG_PATH = os.environ.get("URA_CONFIG_PATH", "/Users/propertyagent/ura-data/config.py")
TOKEN_URL = "https://eservice.ura.gov.sg/uraDataService/insertNewToken/v1"
USER_AGENT = "Mozilla/5.0"


class UraApiClient:
    def __init__(self, config_path: str = CONFIG_PATH, timeout: int = 90, retries: int = 2) -> None:
        self.config_path = config_path
        self.timeout = timeout
        self.retries = retries
        config = self._load_config(Path(config_path))
        self.access_key = config.URA_ACCESS_KEY
        self.base_url = config.URA_BASE_URL
        self.token = self.get_token()

    def _load_config(self, path: Path) -> Any:
        spec = importlib.util.spec_from_file_location("ura_config", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Could not load URA config from {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def request_json(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        request_headers = {
            "User-Agent": USER_AGENT,
            **headers,
        }
        last_error: BaseException | None = None
        for attempt in range(self.retries + 1):
            request = urllib.request.Request(url, headers=request_headers, method="GET")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw_body = response.read()
                break
            except urllib.error.HTTPError:
                raise
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                if attempt >= self.retries:
                    raise
                time.sleep(1.5 * (attempt + 1))
        else:
            raise RuntimeError(f"Could not fetch URA JSON: {last_error}")
        body = decode_json_body(raw_body)
        return json.loads(body)

    def get_token(self) -> str:
        data = self.request_json(
            TOKEN_URL,
            {
                "AccessKey": self.access_key,
                "Accept": "application/json, text/plain, */*",
            },
        )
        token = data.get("Result")
        if not token:
            raise RuntimeError(f"Could not get URA token. Response status: {data.get('Status')}")
        return token

    def fetch_service(self, query: str) -> dict[str, Any]:
        url = f"{self.base_url}?{query}"
        headers = {
            "AccessKey": self.access_key,
            "Token": self.token,
            "Accept": "application/json, text/plain, */*",
        }
        try:
            return self.request_json(url, headers)
        except urllib.error.HTTPError as exc:
            if exc.code not in {401, 403}:
                raise
            self.token = self.get_token()
            headers["Token"] = self.token
            return self.request_json(url, headers)


def decode_json_body(raw_body: bytes) -> str:
    """Decode URA JSON without replacing Windows-1252 project characters.

    Most responses are UTF-8, but the sales service currently emits some
    names (for example ENCHANTÉ) with Windows-1252 bytes. Replacement decoding
    permanently damages project identity, so use the source-compatible
    fallback when strict UTF-8 fails.
    """

    try:
        return raw_body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw_body.decode("cp1252")
