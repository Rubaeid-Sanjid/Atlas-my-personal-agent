"""Find a salary in job text and normalise it to MONTHLY BDT. Handles BDT / USD, k-suffix,
Bengali digits, Indian-style commas (1,05,900), yearly / hourly periods and govt pay scales."""
from __future__ import annotations

import re

from html import unescape

_TAG = re.compile(r"<[^>]+>")


def clean_text(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(_TAG.sub(" ", html or ""))).strip()


_BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_CUR = r"(?:\$|usd|bdt|tk\.?|৳|taka|টাকা)"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_RANGE = re.compile(
    rf"(?P<c1>{_CUR})?\s*(?P<a>{_NUM})\s*(?P<ka>k)?\s*(?P<c1b>{_CUR})?\s*(?:-|–|—|to)\s*"
    rf"(?P<c2>{_CUR})?\s*(?P<b>{_NUM})\s*(?P<kb>k)?\s*(?P<c2b>{_CUR})?(?P<tail>[^\n]{{0,40}})",
    re.I,
)
_SINGLE = re.compile(
    rf"(?P<c1>{_CUR})?\s*(?P<a>{_NUM})\s*(?P<ka>k)?\s*(?P<c1b>{_CUR})?(?P<tail>[^\n]{{0,40}})",
    re.I,
)
_CONTEXT = re.compile(r"(salary|pay\b|compensation|stipend|package|remuneration|বেতন|সম্মানী)", re.I)


def _to_float(s: str, k: str | None) -> float:
    v = float(s.replace(",", ""))
    return v * 1000 if k else v


def _currency(*parts: str | None) -> str | None:
    for p in parts:
        if not p:
            continue
        p = p.lower().rstrip(".")
        if p in ("$", "usd"):
            return "USD"
        return "BDT"
    return None


def _period_factor(tail: str, lo: float, cur: str) -> float:
    """multiplier -> monthly amount."""
    t = tail.lower()
    if re.search(r"/\s*h(ou)?r|per hour|hourly", t):
        return 160.0
    if re.search(r"/\s*y(ea)?r|per year|annual|yearly|p\.a\.", t):
        return 1 / 12
    if re.search(r"/\s*(mo|month)|per month|monthly", t):
        return 1.0
    if cur == "USD" and lo >= 15000:  # "$60,000" with no period -> yearly
        return 1 / 12
    return 1.0


def parse_salary(text: str, usd_to_bdt: float = 122.0, require_context: bool = False) -> tuple[int, int] | None:
    """Return (min_monthly_bdt, max_monthly_bdt) or None. Needs an explicit currency to avoid false hits."""
    text = (text or "").translate(_BN)
    if require_context:
        m = _CONTEXT.search(text)
        if not m:
            return None
        text = text[m.start(): m.start() + 160]

    m = _RANGE.search(text)
    lo = hi = None
    cur = tail = None
    if m:
        cur = _currency(m["c1"], m["c1b"], m["c2"], m["c2b"])
        if cur:
            lo, hi, tail = _to_float(m["a"], m["ka"]), _to_float(m["b"], m["kb"]), m["tail"]
            if m["kb"] and not m["ka"] and lo < 1000:  # "50-80k" means 50k-80k
                lo *= 1000
    if lo is None:
        s = next((x for x in _SINGLE.finditer(text) if x["c1"] or x["c1b"]), None)
        if not s:
            return None
        cur = _currency(s["c1"], s["c1b"])
        lo = hi = _to_float(s["a"], s["ka"])
        tail = s["tail"]
    if lo > hi:
        lo, hi = hi, lo
    f = _period_factor(tail or "", lo, cur)
    rate = usd_to_bdt if cur == "USD" else 1.0
    lo_m, hi_m = lo * f * rate, hi * f * rate
    if hi_m < 3000:  # not a real monthly salary (e.g. "$5 fee")
        return None
    return int(lo_m), int(hi_m)


def find_salary(job, usd_to_bdt: float = 122.0) -> tuple[int, int] | None:
    """Salary field is trusted; in free text only accept numbers right after words like 'salary'."""
    if job.salary:
        got = parse_salary(job.salary, usd_to_bdt)
        if got:
            return got
    return parse_salary(clean_text(job.description)[:6000], usd_to_bdt, require_context=True)


def representative(sal: tuple[int, int]) -> int:
    """Pay *scales* (govt: 44,000-1,05,900) start at the bottom; normal ranges use the midpoint."""
    lo, hi = sal
    return lo if hi > 2 * lo else (lo + hi) // 2
