"""Remotive public API. Be polite: they ask for only a few requests per day, so fetch once daily."""
from __future__ import annotations

from ..models import Job
from .base import http_get

URL = "https://remotive.com/api/remote-jobs"


def fetch(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    for term in cfg["sources"]["search_terms"]:
        data = http_get(URL, params={"search": term, "limit": 50}).json()
        for j in data.get("jobs", []):
            jobs.append(Job(
                title=j.get("title", ""), company=j.get("company_name", ""), url=j.get("url", ""),
                source="remotive", location=j.get("candidate_required_location", ""),
                description=j.get("description", ""), posted_at=j.get("publication_date", ""),
                tags=j.get("tags") or [], salary=j.get("salary", "") or "",
            ))
    return jobs
