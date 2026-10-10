"""Shared HTTP client for the free search APIs: polite User-Agent, timeouts, light backoff."""

import logging
import random
import time
from collections.abc import Callable
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class WebSearchError(Exception):
    """A search API failed after retries."""


def user_agent(contact_email: str = "") -> str:
    """Wikimedia's User-Agent policy format: name/version (contact) library/version.

    Wikipedia rejects requests (HTTP 403) whose User-Agent has no contact details.
    """
    contact = f"; {contact_email}" if contact_email else ""
    return f"StudyBot/0.1 (personal study assistant{contact}) httpx/{httpx.__version__}"


def make_client(contact_email: str = "", timeout: float = 10.0) -> httpx.Client:
    """httpx client with a descriptive User-Agent (Wikipedia and arXiv ask for one)."""
    return httpx.Client(
        headers={"User-Agent": user_agent(contact_email)},
        timeout=timeout,
        follow_redirects=True,
    )


def get_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retries: int = 2,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """GET with exponential backoff on 429/5xx and network errors; raises WebSearchError."""
    for attempt in range(retries + 1):
        try:
            response = client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            error: str = f"network error: {exc}"
        else:
            if response.status_code < 400:
                return response
            error = f"HTTP {response.status_code}"
            if response.status_code not in _RETRY_STATUSES:
                break
        if attempt < retries:
            delay = 2**attempt + random.uniform(0, 0.5)
            logger.info("%s from %s; retrying in %.1fs", error, url, delay)
            sleep(delay)
    raise WebSearchError(f"{url}: {error}")
