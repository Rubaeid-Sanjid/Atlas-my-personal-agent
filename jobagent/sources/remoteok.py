"""RemoteOK public API. Terms of use: link back to the original job URL (we always keep it)."""
from __future__ import annotations

from ..models import Job
from .base import http_get, is_relevant

URL = "https://remoteok.com/api"


def fetch(cfg: dict) -> list[Job]:
    terms = cfg["sources"]["search_terms"]
    data = http_get(URL).json()
    jobs: list[Job] = []
    for j in data:
        if not isinstance(j, dict) or "position" not in j:  # first element is a legal notice
            continue
        tags = j.get("tags") or []
        if not is_relevant(f"{j.get('position', '')} {' '.join(tags)}", terms):
            continue
        sal = ""
        if j.get("salary_min") and j.get("salary_max"):
            sal = f"${j['salary_min']:,}-${j['salary_max']:,}"
        jobs.append(Job(
            title=j.get("position", ""), company=j.get("company", ""), url=j.get("url", ""),
            source="remoteok", location=j.get("location", "") or "Worldwide",
            description=j.get("description", ""), posted_at=j.get("date", ""), tags=tags, salary=sal,
        ))
    return jobs
