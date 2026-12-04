from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from pirobust.agent.backends.base import BackendError

RETRYABLE = {429, 500, 502, 503, 504}


class HttpError(BackendError):
    """A non-retryable HTTP error; keeps the status and body for callers that can recover."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


def _retry_after(r: httpx.Response) -> float | None:
    raw = r.headers.get("retry-after")
    try:
        return min(float(raw), 120.0) if raw is not None else None
    except ValueError:
        return None


def post_json(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    max_retries: int = 6,
    sleep: Callable[[float], None] = time.sleep,
    redact: tuple[str, ...] = (),
) -> dict[str, Any]:
    """POST JSON with retry on rate limits, 5xx and network errors. Never echoes headers."""
    last = "unknown"
    for attempt in range(max_retries + 1):
        wait = float(min(2**attempt, 60))
        try:
            r = client.post(url, headers=headers, json=payload, timeout=120)
        except httpx.HTTPError as e:
            last = f"network error ({type(e).__name__})"
        else:
            if r.status_code == 200:
                return r.json()
            if r.status_code not in RETRYABLE:
                body = r.text
                for secret in redact:
                    if secret:
                        body = body.replace(secret, "[REDACTED]")
                raise HttpError(r.status_code, body)
            last = f"HTTP {r.status_code}"
            wait = _retry_after(r) or wait
        if attempt < max_retries:
            sleep(wait)
    raise BackendError(f"giving up after {max_retries + 1} attempts ({last})")
