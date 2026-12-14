"""Read job-alert emails (LinkedIn, Bdjobs, ...) from Gmail and turn them into Job objects.

Why email instead of scraping LinkedIn: scraping/automating LinkedIn violates its terms and risks
your account. LinkedIn already emails you matching jobs; we just read those emails (read-only scope).
"""
from __future__ import annotations

import base64
import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup

from ..models import Job

log = logging.getLogger("jobagent")

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]  # read-only: cannot send or delete

_GENERIC_TEXT = {
    "view job", "view jobs", "apply", "apply now", "easy apply", "see all jobs", "see more jobs",
    "view all jobs", "unsubscribe", "help", "learn why we included this", "see jobs",
}
_NOISE = re.compile(
    r"(\bago\b|applicants?\b|easy apply|actively (hiring|recruiting)|alumni|connections?\b|"
    r"promoted|be an early|\bnew\b$|school|view job|^\$|/yr|/hr)", re.I)


# ---------------------------------------------------------------- Gmail plumbing
def get_service(secrets_dir: Path):
    """OAuth desktop flow. First run opens a browser on YOUR machine; later runs reuse token.json."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    token_file, cred_file = secrets_dir / "token.json", secrets_dir / "credentials.json"
    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES) if token_file.exists() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not cred_file.exists():
                raise FileNotFoundError(
                    f"{cred_file} not found. Follow 'Gmail setup' in README.md to download it.")
            creds = InstalledAppFlow.from_client_secrets_file(str(cred_file), SCOPES).run_local_server(port=0)
        secrets_dir.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def extract_html(payload: dict) -> str:
    """Find the text/html body in a Gmail message payload (breadth-first through MIME parts)."""
    queue = [payload]
    while queue:
        part = queue.pop(0)
        data = (part.get("body") or {}).get("data")
        if part.get("mimeType") == "text/html" and data:
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
        queue.extend(part.get("parts") or [])
    return ""


def _header(msg: dict, name: str) -> str:
    for h in msg.get("payload", {}).get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


# ---------------------------------------------------------------- HTML parsing
def _strings(tag) -> list[str]:
    return [s.strip() for s in tag.stripped_strings if s.strip()]


def _is_generic(text: str) -> bool:
    return not text or text.lower() in _GENERIC_TEXT


def parse_alert_html(html: str, rule: dict, subject: str = "") -> list[Job]:
    """Best-effort parser. Layout of alert emails changes; use `dump-email` to debug and tune the rule."""
    soup = BeautifulSoup(html, "html.parser")
    pat = re.compile(rule["link_regex"])

    anchors: dict[str, list] = {}
    for a in soup.find_all("a", href=True):
        m = pat.search(a["href"])
        if m:
            key = m.group(1) if m.groups() else a["href"]
            anchors.setdefault(key, []).append(a)

    def job_keys_in(tag) -> set[str]:
        keys = set()
        for a in tag.find_all("a", href=True):
            m = pat.search(a["href"])
            if m:
                keys.add(m.group(1) if m.groups() else a["href"])
        return keys

    jobs: list[Job] = []
    for key, links in anchors.items():
        # the anchor carrying the real title (logo / "View job" anchors have no good text)
        texts = [(" ".join(_strings(a)), a) for a in links]
        texts = [(t, a) for t, a in texts if not _is_generic(t)]
        if not texts:
            continue
        title, anchor = max(texts, key=lambda ta: len(ta[0]))

        # climb until the container would hold a second job, then read lines after the title
        container = anchor
        while container.parent is not None and container.parent.name not in ("body", "html", "[document]"):
            if len(job_keys_in(container.parent)) > 1:
                break
            container = container.parent
        lines = _strings(container)
        tail = _strings(anchor)
        if tail and tail[-1] in lines:
            lines = lines[lines.index(tail[-1]) + 1:]
        lines = [ln for ln in lines if not _is_generic(ln) and not _NOISE.search(ln)][:4]

        company = location = ""
        if lines:
            first = lines[0]
            if " · " in first:  # "Company · Location"
                company, _, location = first.partition(" · ")
            else:
                company = first
                location = lines[1] if len(lines) > 1 else ""

        href = anchor["href"]
        url = rule["url_template"].format(id=key) if rule.get("url_template") else href
        jobs.append(Job(
            title=title, company=company.strip(), url=url, source=f"{rule['name']}-alert",
            location=location.strip(),
            description=f"(from email alert: {subject})" if subject else "",
        ))
    return jobs


# ---------------------------------------------------------------- fetch
def _query(rule: dict, days: int) -> str:
    return f"from:({rule['from']}) newer_than:{days}d"


def fetch(cfg: dict, secrets_dir: Path, days: int | None = None) -> list[Job]:
    g = cfg["gmail"]
    service = get_service(secrets_dir)
    jobs: list[Job] = []
    for rule in g["rules"]:
        listing = service.users().messages().list(
            userId="me", q=_query(rule, days or g.get("days", 7)), maxResults=g.get("max_messages", 50)
        ).execute()
        for ref in listing.get("messages", []):
            msg = service.users().messages().get(userId="me", id=ref["id"], format="full").execute()
            html = extract_html(msg.get("payload", {}))
            parsed = parse_alert_html(html, rule, subject=_header(msg, "Subject"))
            log.info("gmail[%s] %s -> %d jobs", rule["name"], _header(msg, "Subject")[:60], len(parsed))
            jobs.extend(parsed)
    return jobs


def dump_latest(cfg: dict, secrets_dir: Path, rule_name: str, out: Path) -> Path:
    """Save the newest matching email's HTML so you can inspect it and tune the rule."""
    rule = next(r for r in cfg["gmail"]["rules"] if r["name"] == rule_name)
    service = get_service(secrets_dir)
    listing = service.users().messages().list(
        userId="me", q=_query(rule, 30), maxResults=1).execute()
    refs = listing.get("messages", [])
    if not refs:
        raise RuntimeError(f"No email found for rule '{rule_name}' in the last 30 days.")
    msg = service.users().messages().get(userId="me", id=refs[0]["id"], format="full").execute()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(extract_html(msg.get("payload", {})), encoding="utf-8")
    return out
