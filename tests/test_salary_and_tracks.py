import pytest

from jobagent.models import Job
from jobagent.salary import parse_salary, representative
from jobagent.scoring import score_job


@pytest.mark.parametrize("text,expected", [
    ("BDT 50,000 - BDT 70,000 Monthly", (50000, 70000)),
    ("৳22,000 – ৳30,000", (22000, 30000)),
    ("৪৪,০০০–১,০৫,৯০০ টাকা", (44000, 105900)),
    ("50-80k BDT", (50000, 80000)),
    ("Salary: 30000 BDT", (30000, 30000)),
    ("$50K-$80K", (508333, 813333)),       # yearly USD -> monthly BDT at 122
    ("$10-$15 per hour", (195200, 292800)),
])
def test_parse_salary(text, expected):
    assert parse_salary(text) == expected


@pytest.mark.parametrize("text", ["10-15 employees", "$5 fee", "the 2026 budget", "no money here"])
def test_parse_salary_ignores_noise(text):
    assert parse_salary(text) is None


def test_pay_scale_uses_starting_pay_but_normal_range_uses_midpoint():
    assert representative((44000, 105900)) == 44000
    assert representative((50000, 70000)) == 60000


def J(title, desc="", loc="Dhaka, Bangladesh", salary=""):
    return Job(title=title, company="X", url=f"https://t.test/{title}{len(desc)}", source="t",
               location=loc, description=desc, salary=salary)


def test_govt_assistant_programmer_scores_well(profile):
    r = score_job(J("Assistant Programmer", "Bachelor degree in CSE. Pay scale Taka 44,000-1,05,900 (Grade-9)"), profile)
    assert r.score >= 60, r.reason_text
    assert "salary" in r.reason_text


def test_management_trainee_any_discipline(profile):
    r = score_job(J("Management Trainee Officer", "Graduate in any discipline, CGPA 3.0. Salary: BDT 45,000"), profile)
    assert 45 <= r.score <= 80, r.reason_text
    assert "any discipline" in r.reason_text


def test_other_degree_required_is_penalised(profile):
    r = score_job(J("Trainee Officer", "Must hold a degree in Pharmacy"), profile)
    assert "needs other degree" in r.reason_text


def test_high_salary_beats_low_salary_same_job(profile):
    hi = score_job(J("Frontend Developer", "React", salary="BDT 120,000 - 150,000"), profile).score
    lo = score_job(J("Frontend Developer", "React", salary="BDT 15,000 - 20,000"), profile).score
    assert hi - lo >= 20
