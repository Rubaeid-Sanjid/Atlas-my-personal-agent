from jobagent.models import Job
from jobagent.scoring import score_job


def J(title, desc="", loc="", tags=None, company="Acme"):
    return Job(title=title, company=company, url=f"https://x.test/{title}-{loc}-{desc[:5]}",
               source="t", location=loc, description=desc, tags=tags or [])


def test_ideal_job_scores_high(profile):
    r = score_job(J("Shopify Developer", "<p>Liquid themes, JavaScript, ecommerce stores</p>", "Worldwide"), profile)
    assert r.score >= 80, r.reason_text


def test_us_only_is_penalised(profile):
    worldwide = score_job(J("Frontend Developer", "React, JavaScript", "Worldwide"), profile).score
    us_only = score_job(J("Frontend Developer", "React, JavaScript", "USA Only"), profile).score
    assert us_only <= worldwide - 35


def test_description_restriction_detected(profile):
    r = score_job(J("Shopify Developer", "Candidates must be located in the US. Liquid.", "Remote"), profile)
    assert "restricted" in r.reason_text


def test_senior_and_experience_gap(profile):
    junior = score_job(J("Frontend Developer", "React 1+ years", "Worldwide"), profile).score
    senior = score_job(J("Senior Frontend Developer", "React 8+ years", "Worldwide"), profile).score
    assert senior <= junior - 30


def test_three_years_is_only_a_small_penalty(profile):
    r = score_job(J("Shopify Developer", "3+ years Shopify Liquid", "Remote"), profile)
    assert r.score >= 70, r.reason_text


def test_excluded_titles_zero(profile):
    assert score_job(J("Shopify Developer Intern", "liquid", "Remote"), profile).score == 0
    assert score_job(J("Sales Executive", "shopify", "Remote"), profile).score == 0


def test_bangladesh_onsite_is_good(profile):
    r = score_job(J("Front-End Developer", "React, Tailwind CSS", "Dhaka, Bangladesh"), profile)
    assert r.score >= 60, r.reason_text


def test_irrelevant_job_low(profile):
    assert score_job(J("Warehouse Manager", "forklift", "Remote"), profile).score < 20


def test_word_boundaries(profile):
    # "reactive" must not count as "react"
    r = score_job(J("Developer", "reactive programming", "Remote"), profile)
    assert "react" not in r.reason_text.split("skills")[-1] if "skills" in r.reason_text else True
