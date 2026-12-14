"""Generic RSS/Atom source for ANY job-circular feed you trust (govt, banks, private). Configure in profile.yaml:
sources.rss_feeds: [{name: mysite, url: https://example.com/feed/}]. No relevance filter: scoring decides."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ..models import Job
from .base import http_get


def _text(el, *names: str) -> str:
    for n in names:
        found = el.find(n) if el.find(n) is not None else el.find("{*}" + n)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def parse_feed(xml_text: str, name: str = "rss") -> list[Job]:
    root = ET.fromstring(xml_text)
    jobs: list[Job] = []
    for item in [e for e in root.iter() if e.tag == "item" or e.tag == "entry" or e.tag.endswith("}entry")]:
        link = _text(item, "link")
        if not link:  # Atom: <link href="...">
            ln = item.find("{*}link")
            link = ln.get("href", "") if ln is not None else ""
        desc = _text(item, "description", "summary", "content", "encoded")
        title = _text(item, "title")
        company = ""
        m = re.match(r"^(.{3,60}?)\s+(?:is hiring|নিয়োগ বিজ্ঞপ্তি)", title, re.I)
        if m:
            company = m.group(1)
        jobs.append(Job(title=title, company=company or name, url=link, source=f"rss-{name}",
                        location="Bangladesh", description=desc, posted_at=_text(item, "pubDate", "published", "updated")))
    return jobs


def fetch(cfg: dict) -> list[Job]:
    out: list[Job] = []
    for feed in cfg["sources"].get("rss_feeds") or []:
        out.extend(parse_feed(http_get(feed["url"]).text, feed.get("name", "rss")))
    return out
