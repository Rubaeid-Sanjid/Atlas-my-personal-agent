"""Jobicy public API (remote jobs)."""
from __future__ import annotations

from ..models import Job
from .base import http_get

URL = "https://jobicy.com/api/v2/remote-jobs"


def fetch(cfg: dict) -> list[Job]:
    jobs: list[Job] = []
    for term in cfg["sources"]["search_terms"]:
        data = http_get(URL, params={"count": 50, "tag": term}).json()
        for j in data.get("jobs", []):
            jobs.append(Job(
                title=j.get("jobTitle", ""), company=j.get("companyName", ""), url=j.get("url", ""),
                source="jobicy", location=j.get("jobGeo", "") or "",
                description=j.get("jobDescription") or j.get("jobExcerpt", ""),
                posted_at=j.get("pubDate", ""),
            ))
    return jobs
