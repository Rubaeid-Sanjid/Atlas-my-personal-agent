from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_KEYS = {
    "ref", "refid", "trackingid", "trk", "midtoken", "midsig", "otptoken", "eid", "lipi",
    "source", "src", "gclid", "fbclid", "mc_cid", "mc_eid",
}


def canonical_url(url: str) -> str:
    """Drop tracking params and fragments so the same job gets the same id."""
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_KEYS
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


@dataclass
class Job:
    title: str
    company: str
    url: str
    source: str
    location: str = ""
    description: str = ""
    posted_at: str = ""
    tags: list[str] = field(default_factory=list)
    salary: str = ""
    # filled in later by the agent
    score: float | None = None
    score_reason: str = ""
    status: str = "new"  # new | shortlisted | skipped | applied

    def __post_init__(self) -> None:
        self.url = canonical_url(self.url) if self.url else ""
        self.title = (self.title or "").strip()
        self.company = (self.company or "").strip()

    @property
    def id(self) -> str:
        return hashlib.sha1(self.url.encode()).hexdigest()[:12]

    @property
    def dedupe_key(self) -> str:
        """Same title + company from two different sources = same job."""
        return f"{_norm(self.title)}|{_norm(self.company)}"
