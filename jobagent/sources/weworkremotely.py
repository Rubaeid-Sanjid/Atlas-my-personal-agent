"""We Work Remotely RSS feeds (no API key needed)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from ..models import Job
from .base import http_get, is_relevant


def parse_feed(xml_text: str) -> list[Job]:
    root = ET.fromstring(xml_text)
    jobs: list[Job] = []
    for item in root.iter("item"):
        raw_title = (item.findtext("title") or "").strip()
        company, sep, title = raw_title.partition(": ")  # WWR format: "Company: Job title"
        if not sep:
            company, title = "", raw_title
        region = (item.findtext("region") or item.findtext("{*}region") or "").strip()
        jobs.append(Job(
            title=title, company=company, url=(item.findtext("link") or "").strip(),
            source="weworkremotely", location=region or "Worldwide",
            description=item.findtext("description") or "", posted_at=item.findtext("pubDate") or "",
        ))
    return jobs


def fetch(cfg: dict) -> list[Job]:
    terms = cfg["sources"]["search_terms"]
    out: list[Job] = []
    for feed in cfg["sources"].get("we_work_remotely_feeds", []):
        for job in parse_feed(http_get(feed).text):
            if is_relevant(f"{job.title} {job.description[:600]}", terms):
                out.append(job)
    return out
