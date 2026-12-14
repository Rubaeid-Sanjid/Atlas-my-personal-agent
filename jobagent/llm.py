"""Optional LLM re-ranking of the best keyword matches.

Needs ANTHROPIC_API_KEY (Claude API is billed separately from the claude.ai app).
Only the top-N keyword matches are sent, so cost stays small.
"""
from __future__ import annotations

import json
import os
import re

from .models import Job
from .scoring import clean_text

SYSTEM = (
    "You judge how well a job fits a candidate. Be strict and honest. "
    "Reply with ONLY a JSON object: "
    '{"fit": <0-100 integer>, "reason": "<one sentence>", "red_flags": ["..."]}. '
    "Red flags: location/visa restrictions that exclude Bangladesh-based candidates, required years far above "
    "the candidate's, a stack that does not match, unpaid/commission-only, vague or scammy posting."
)


def candidate_summary(profile: dict) -> str:
    c = profile["candidate"]
    return (
        f"Candidate: {c['name']}, based in {c['location']}, ~{c['years_experience']} years of professional experience. "
        "Day job: Shopify/Liquid theme customization, store setup, product research, client communication. "
        "Project work (not day job): React, Node, MongoDB, Firebase, Tailwind CSS. "
        "Studying MSc CS (cyber security). Open to remote and Bangladesh-based roles."
    )


def parse_json_reply(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError(f"no JSON in model reply: {text[:120]!r}")
    return json.loads(match.group(0))


def judge(job: Job, profile: dict, client=None, model: str | None = None) -> tuple[int, str]:
    """Return (fit 0-100, reason). `client` is injectable for tests."""
    if client is None:
        import anthropic

        client = anthropic.Anthropic()
    model = model or os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
    prompt = (
        f"{candidate_summary(profile)}\n\n"
        f"Job title: {job.title}\nCompany: {job.company}\nLocation: {job.location}\n"
        f"Salary: {job.salary or 'n/a'}\nDescription:\n{clean_text(job.description)[:3500] or '(none provided)'}"
    )
    resp = client.messages.create(
        model=model, max_tokens=300, system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    data = parse_json_reply(resp.content[0].text)
    fit = max(0, min(100, int(data["fit"])))
    reason = str(data.get("reason", "")).strip()
    flags = data.get("red_flags") or []
    if flags:
        reason += " | red flags: " + ", ".join(map(str, flags))
    return fit, reason


def blend(keyword_score: float, llm_fit: int, llm_weight: float = 0.6) -> int:
    return round((1 - llm_weight) * keyword_score + llm_weight * llm_fit)
