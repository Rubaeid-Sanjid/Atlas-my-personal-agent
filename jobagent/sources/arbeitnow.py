"""Arbeitnow public job board API (mostly Europe; remote + visa-sponsorship roles are useful)."""
from __future__ import annotations

from ..models import Job
from .base import http_get, is_relevant, iso_from_unix

URL = "https://www.arbeitnow.com/api/job-board-api"


def fetch(cfg: dict) -> list[Job]:
    terms = cfg["sources"]["search_terms"]
    jobs: list[Job] = []
    for page in (1, 2):
        data = http_get(URL, params={"page": page}).json()
        for j in data.get("data", []):
            if not j.get("remote"):
                continue
            tags = j.get("tags") or []
            if not is_relevant(f"{j.get('title', '')} {' '.join(tags)}", terms):
                continue
            jobs.append(Job(
                title=j.get("title", ""), company=j.get("company_name", ""), url=j.get("url", ""),
                source="arbeitnow", location=f"{j.get('location', '')} (remote)".strip(),
                description=j.get("description", ""), posted_at=iso_from_unix(j.get("created_at")),
                tags=tags,
            ))
    return jobs
