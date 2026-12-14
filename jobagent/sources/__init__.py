from __future__ import annotations

import logging
from pathlib import Path

from ..models import Job
from . import arbeitnow, gmail_alerts, jobicy, remoteok, remotive, rss, weworkremotely

log = logging.getLogger("jobagent")

WEB_SOURCES = {
    "remotive": remotive.fetch,
    "remoteok": remoteok.fetch,
    "weworkremotely": weworkremotely.fetch,
    "jobicy": jobicy.fetch,
    "arbeitnow": arbeitnow.fetch,
    "rss": rss.fetch,
}


def fetch_all(cfg: dict, names: list[str] | None = None, use_gmail: bool | None = None,
              secrets_dir: Path | None = None, gmail_days: int | None = None) -> tuple[list[Job], dict]:
    """Run every enabled source. One failing source never stops the others.

    Returns (jobs, report) where report maps source name -> count or error string.
    """
    names = names if names is not None else cfg["sources"]["enabled"]
    report: dict[str, str] = {}
    jobs: list[Job] = []

    for name in names:
        fn = WEB_SOURCES.get(name)
        if fn is None:
            report[name] = "unknown source"
            continue
        try:
            got = fn(cfg)
            jobs.extend(got)
            report[name] = f"{len(got)} jobs"
        except Exception as exc:  # noqa: BLE001 - report and continue
            log.warning("source %s failed: %s", name, exc)
            report[name] = f"FAILED: {str(exc)[:110]}"

    if use_gmail if use_gmail is not None else cfg["gmail"].get("enabled", False):
        try:
            got = gmail_alerts.fetch(cfg, secrets_dir, gmail_days)
            jobs.extend(got)
            report["gmail"] = f"{len(got)} jobs"
        except Exception as exc:  # noqa: BLE001
            log.warning("gmail failed: %s", exc)
            report["gmail"] = f"FAILED: {str(exc)[:110]}"

    return jobs, report
