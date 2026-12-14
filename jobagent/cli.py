from __future__ import annotations

import argparse
import logging
import os
from datetime import date

from . import db, llm
from pathlib import Path

from .config import CV_MASTER, CVS_DIR, DEFAULT_DB, REPORTS_DIR, SECRETS_DIR, load_env, load_profile
from .models import Job
from .scoring import score_job
from .sources import fetch_all, gmail_alerts


def _print_table(rows: list[tuple[str, "db.Job"]]) -> None:
    if not rows:
        print("(no jobs match)")
        return
    print(f"{'ID':<13}{'SCORE':>5}  {'TITLE / COMPANY':<62} {'WHERE':<22} SRC")
    for jid, j in rows:
        head = f"{j.title[:38]} @ {j.company[:20]}"
        print(f"{jid:<13}{int(j.score or 0):>5}  {head:<62} {j.location[:21]:<22} {j.source}")


def cmd_fetch(args, conn, profile) -> None:
    names = args.sources.split(",") if args.sources else None
    jobs, report = fetch_all(profile, names=names, use_gmail=False if args.no_gmail else None,
                             secrets_dir=SECRETS_DIR, gmail_days=args.gmail_days)
    new, dup = db.add_jobs(conn, jobs)
    for name, status in report.items():
        print(f"  {name:<16}{status}")
    print(f"fetched {len(jobs)} -> {new} new, {dup} already known")


def cmd_score(args, conn, profile) -> None:
    pending = db.jobs_to_score(conn, rescore=args.rescore)
    for jid, job in pending:
        res = score_job(job, profile)
        db.save_score(conn, jid, res.score, res.reason_text)
    print(f"scored {len(pending)} jobs (keyword rules)")

    if args.llm:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("--llm needs ANTHROPIC_API_KEY (see .env.example). Skipping LLM step.")
            return
        top = db.top_jobs(conn, min_score=args.llm_min, limit=args.llm_top)
        for jid, job in top:
            try:
                fit, reason = llm.judge(job, profile)
            except Exception as exc:  # noqa: BLE001
                print(f"  LLM failed for {jid}: {exc}")
                continue
            db.save_score(conn, jid, llm.blend(job.score or 0, fit), f"LLM: {reason} || {job.score_reason}")
        print(f"LLM re-ranked top {len(top)}")


def cmd_list(args, conn, profile) -> None:
    min_score = args.min_score if args.min_score is not None else profile["scoring"]["shortlist_threshold"]
    _print_table(db.top_jobs(conn, min_score=min_score, limit=args.limit, status=args.status))


def cmd_show(args, conn, profile) -> None:
    found = db.get_job(conn, args.id)
    if not found:
        print("not found")
        return
    jid, j = found
    print(f"{j.title} @ {j.company}\nid={jid}  score={j.score}  status={j.status}  source={j.source}")
    print(f"location: {j.location}\nsalary: {j.salary or 'n/a'}\nurl: {j.url}\nwhy: {j.score_reason}")


def cmd_mark(args, conn, profile) -> None:
    print("ok" if db.set_status(conn, args.id, args.status) else "not found")


def cmd_report(args, conn, profile) -> None:
    min_score = profile["scoring"]["shortlist_threshold"]
    rows = db.top_jobs(conn, min_score=min_score, limit=args.limit)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"jobs_{date.today().isoformat()}.md"
    lines = [f"# Job matches {date.today().isoformat()}  (score >= {min_score})", ""]
    for jid, j in rows:
        lines += [f"## {int(j.score or 0)} - {j.title} @ {j.company}",
                  f"- id: `{jid}` | {j.location or 'location n/a'} | {j.source} | {j.salary or 'salary n/a'}",
                  f"- {j.url}", f"- why: {j.score_reason}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {path} ({len(rows)} jobs)")


def cmd_cv(args, conn, profile) -> None:
    """Tailor an ATS-friendly CV (DOCX + PDF) for one job."""
    from . import cv as cvmod

    if args.id:
        found = db.get_job(conn, args.id)
        if not found:
            print("job id not found (run `list` to see ids)")
            return
        jid, job = found
    else:
        if not (args.title and args.jd_file):
            print("give a job id, or both --title and --jd-file")
            return
        jid, job = "adhoc", Job(title=args.title, company=args.company or "Company", url="https://adhoc.local/x", source="manual")
    if args.jd_file:
        job.description = Path(args.jd_file).read_text(encoding="utf-8")
    elif not job.description.strip() or job.description.startswith("(from email alert"):
        print("note: no job description stored (LinkedIn emails don't include it). Keyword matching will be weak.\n"
              "      Paste the JD into a .txt file and re-run with --jd-file jd.txt for a properly tailored CV.\n")

    client = None
    if args.llm:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("--llm needs ANTHROPIC_API_KEY; using the built-in template summary instead.")
        else:
            import anthropic
            client = anthropic.Anthropic()

    master = cvmod.load_master(CV_MASTER)
    res = cvmod.generate(job, master, CVS_DIR / jid, track=args.track, llm_client=client, want_pdf=not args.no_pdf)
    cv = res["cv"]
    print(f"job: {job.title} @ {job.company}\ntrack: {cv['track']}")
    print(f"JD keywords you HAVE (put first): {', '.join(cv['matched']) or '-'}")
    print(f"JD keywords you do NOT have (not added): {', '.join(cv['missing']) or '-'}")
    print(f"docx: {res['docx']}")
    if res["pdf"]:
        print(f"pdf : {res['pdf']}  ({res['pages']} page{'s' if res['pages'] != 1 else ''})")
    print("ATS check: " + ("clean" if not res["problems"] else "; ".join(res["problems"])))


def cmd_run(args, conn, profile) -> None:
    cmd_fetch(args, conn, profile)
    cmd_score(args, conn, profile)
    cmd_list(args, conn, profile)


def cmd_gmail_auth(args, conn, profile) -> None:
    gmail_alerts.get_service(SECRETS_DIR)
    print("Gmail connected (read-only). token saved in secrets/token.json")


def cmd_dump_email(args, conn, profile) -> None:
    out = gmail_alerts.dump_latest(profile, SECRETS_DIR, args.rule, SECRETS_DIR.parent / "data" / f"{args.rule}_latest.html")
    print(f"saved {out}. Open it in a browser or editor and adjust link_regex/parsing in config/profile.yaml")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jobagent", description="Job search agent (step 1: find + score)")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_fetch_flags(sp):
        sp.add_argument("--sources", help="comma list, default = enabled in profile.yaml")
        sp.add_argument("--no-gmail", action="store_true", help="skip Gmail alert emails")
        sp.add_argument("--gmail-days", type=int)

    def add_score_flags(sp):
        sp.add_argument("--rescore", action="store_true")
        sp.add_argument("--llm", action="store_true", help="re-rank top matches with Claude API")
        sp.add_argument("--llm-top", type=int, default=15)
        sp.add_argument("--llm-min", type=float, default=40)

    def add_list_flags(sp):
        sp.add_argument("--min-score", type=float)
        sp.add_argument("--limit", type=int, default=25)
        sp.add_argument("--status", choices=sorted(db.VALID_STATUS))

    sp = sub.add_parser("fetch"); add_fetch_flags(sp); sp.set_defaults(fn=cmd_fetch)
    sp = sub.add_parser("score"); add_score_flags(sp); sp.set_defaults(fn=cmd_score)
    sp = sub.add_parser("list"); add_list_flags(sp); sp.set_defaults(fn=cmd_list)
    sp = sub.add_parser("run", help="fetch + score + list")
    add_fetch_flags(sp); add_score_flags(sp); add_list_flags(sp); sp.set_defaults(fn=cmd_run)
    sp = sub.add_parser("show"); sp.add_argument("id"); sp.set_defaults(fn=cmd_show)
    sp = sub.add_parser("mark"); sp.add_argument("id")
    sp.add_argument("status", choices=sorted(db.VALID_STATUS)); sp.set_defaults(fn=cmd_mark)
    sp = sub.add_parser("cv", help="tailor an ATS-friendly CV for one job")
    sp.add_argument("id", nargs="?")
    sp.add_argument("--jd-file", help="text file with the full job description")
    sp.add_argument("--title"); sp.add_argument("--company")
    sp.add_argument("--track", choices=["shopify", "frontend", "fullstack", "govt_it", "graduate"])
    sp.add_argument("--llm", action="store_true", help="rewrite summary with Claude (facts-only guard)")
    sp.add_argument("--no-pdf", action="store_true")
    sp.set_defaults(fn=cmd_cv)
    sp = sub.add_parser("report"); sp.add_argument("--limit", type=int, default=50); sp.set_defaults(fn=cmd_report)
    sp = sub.add_parser("gmail-auth"); sp.set_defaults(fn=cmd_gmail_auth)
    sp = sub.add_parser("dump-email"); sp.add_argument("--rule", default="linkedin"); sp.set_defaults(fn=cmd_dump_email)
    return p


def main(argv: list[str] | None = None) -> int:
    load_env()
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    conn = db.connect(args.db)
    args.fn(args, conn, load_profile())
    return 0
