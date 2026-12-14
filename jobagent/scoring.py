"""Rule-based job scoring (0-100). Free, fast, explainable. LLM re-ranking is optional (see llm.py)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape

from .models import Job
from .salary import find_salary, representative

_TAG = re.compile(r"<[^>]+>")
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs?)\b")


@dataclass
class ScoreResult:
    score: int
    reasons: list[str]

    @property
    def reason_text(self) -> str:
        return "; ".join(self.reasons)


def clean_text(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(_TAG.sub(" ", html or ""))).strip()


def has_term(term: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", text) is not None


def _required_years(text: str) -> int | None:
    found = [int(m.group(1)) for m in _YEARS.finditer(text)]
    found = [y for y in found if 0 < y <= 20]
    return min(found) if found else None  # "3-5 years" -> 3 (the entry requirement)


def score_job(job: Job, profile: dict) -> ScoreResult:
    sc = profile["scoring"]
    years = float(profile["candidate"]["years_experience"])
    title = job.title.lower()
    tags = " ".join(job.tags).lower()
    body = clean_text(job.description).lower()
    loc = job.location.lower()
    reasons: list[str] = []

    for kw in sc.get("exclude_title_keywords", []):
        if has_term(kw, title):
            return ScoreResult(0, [f"excluded: title has '{kw}'"])

    total = 0.0

    # 1) title match (best phrase wins)
    best_pts, best_phrase = 0, ""
    for t in sc["target_titles"]:
        if t["points"] > best_pts and has_term(t["phrase"], title):
            best_pts, best_phrase = t["points"], t["phrase"]
    total += best_pts
    reasons.append(f"title '{best_phrase}' +{best_pts}" if best_pts else "title: no target match")

    # 2) skills (title + tags + description)
    haystack = f"{title} {tags} {body}"
    aliases = sc.get("skill_aliases", {})
    matched, skill_pts = [], 0
    for skill, weight in sc["skills"].items():
        if any(has_term(v, haystack) for v in aliases.get(skill, [skill])):
            matched.append(skill)
            skill_pts += weight
    skill_pts = min(skill_pts, sc["skills_cap"])
    total += skill_pts
    if matched:
        reasons.append(f"skills [{', '.join(matched)}] +{skill_pts}")

    # 3) location fit
    good = any(has_term(g, loc) for g in sc["good_locations"])
    region_only = bool(loc) and any(has_term(r, loc) for r in sc["restricted_regions"]) and not good
    text_restricted = any(re.search(p, f"{loc} {body[:2500]}") for p in sc["restricted_patterns"])
    if good and not text_restricted:
        total += sc["good_location_points"]
        reasons.append(f"location '{job.location}' +{sc['good_location_points']}")
    elif region_only or text_restricted:
        total -= sc["restricted_penalty"]
        reasons.append(f"location restricted ('{job.location}') -{sc['restricted_penalty']}")
    elif not loc:
        reasons.append("location unknown (check JD)")


    # 3b) degree eligibility (CSE grad: "any discipline" and CS/IT both fit; unrelated degrees don't)
    el = sc.get("eligibility")
    if el:
        scope = f"{title} {body[:4000]}"
        any_disc = any(has_term(t, scope) for t in el["any_discipline_terms"])
        cse = any(has_term(t, scope) for t in el["cse_terms"])
        wrong = [t for t in el["mismatch_terms"] if has_term(t, scope)]
        if any_disc or cse:
            total += el["match_points"]
            reasons.append(f"degree fits ({'any discipline' if any_disc else 'CS/IT'}) +{el['match_points']}")
        elif wrong:
            total -= el["mismatch_penalty"]
            reasons.append(f"needs other degree ({wrong[0]}) -{el['mismatch_penalty']}")

    # 3c) salary
    sal_cfg = sc.get("salary")
    if sal_cfg:
        sal = find_salary(job, sal_cfg["usd_to_bdt"])
        if sal:
            rep = representative(sal)
            tgt, floor = sal_cfg["target_monthly_bdt"], sal_cfg["floor_monthly_bdt"]
            if rep >= 1.5 * tgt:
                pts = sal_cfg["bonus_points"]
            elif rep >= tgt:
                pts = round(sal_cfg["bonus_points"] * 0.67)
            elif rep >= floor:
                pts = round(sal_cfg["bonus_points"] * 0.27)
            else:
                pts = -sal_cfg["below_floor_penalty"]
            total += pts
            reasons.append(f"salary ~{rep:,} BDT/mo {'+' if pts >= 0 else ''}{pts}")
        else:
            reasons.append("salary not stated")

    # 4) seniority / experience
    if any(has_term(k, title) for k in sc["seniority_title_keywords"]):
        total -= sc["seniority_title_penalty"]
        reasons.append(f"senior title -{sc['seniority_title_penalty']}")
    if any(has_term(k, title) for k in sc["junior_title_keywords"]):
        total += sc["junior_title_bonus"]
        reasons.append(f"junior-friendly +{sc['junior_title_bonus']}")
    req = _required_years(f"{title} {body}")
    if req is not None:
        gap = req - years
        penalty = 0
        for threshold, pts in sorted(((float(k), v) for k, v in sc["experience_gap_penalties"].items())):
            if gap >= threshold:
                penalty = pts
        if penalty:
            total -= penalty
            reasons.append(f"asks {req}+ yrs (you ~{years:g}) -{penalty}")

    return ScoreResult(max(0, min(100, round(total))), reasons)
