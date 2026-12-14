from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

import requests

log = logging.getLogger("jobagent")

USER_AGENT = "job-agent/0.1 (personal job search tool; contact: owner)"


def http_get(url: str, *, params: dict | None = None, headers: dict | None = None,
             timeout: int = 25) -> requests.Response:
    h = {"User-Agent": USER_AGENT, "Accept": "application/json, application/xml, text/xml, */*"}
    if headers:
        h.update(headers)
    resp = requests.get(url, params=params, headers=h, timeout=timeout)
    resp.raise_for_status()
    return resp


def is_relevant(text: str, terms: list[str]) -> bool:
    """Cheap pre-filter for sources that return *every* job (RemoteOK, Arbeitnow)."""
    t = text.lower()
    return any(re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", t) for term in terms)


def iso_from_unix(ts) -> str:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return ""
