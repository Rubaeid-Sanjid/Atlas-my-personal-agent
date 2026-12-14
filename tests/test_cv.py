import re
from pathlib import Path

import pytest

from jobagent import cv as cvmod
from jobagent.config import CV_MASTER
from jobagent.models import Job


@pytest.fixture(scope="module")
def master():
    return cvmod.load_master(CV_MASTER)


def J(title, desc="", company="Acme"):
    return Job(title=title, company=company, url=f"https://t.test/{title}", source="t", description=desc)


@pytest.mark.parametrize("title,desc,track", [
    ("Shopify Developer", "Liquid themes", "shopify"),
    ("Senior Frontend Engineer (React)", "", "frontend"),
    ("Full Stack Developer", "Node, MongoDB", "fullstack"),
    ("Assistant Programmer", "govt grade 9", "govt_it"),
    ("Management Trainee Officer", "any discipline", "graduate"),
    ("E-commerce Executive", "", "graduate"),
    ("Software Engineer", "Node.js and Express backend", "fullstack"),
    ("Software Developer", "build web UIs", "frontend"),
])
def test_classify_track(title, desc, track):
    assert cvmod.classify_track(J(title, desc)) == track


def test_missing_keywords_reported_not_added(master):
    job = J("Shopify Developer", "Liquid, TypeScript, GraphQL, Shopify Plus, Figma, SEO")
    res = cvmod.build_cv(job, master)
    assert {"typescript", "graphql", "shopify plus"} <= set(res["missing"])
    blob = str(res).lower()
    # the 'missing' list mentions them, but nothing else in the CV may
    body = str({k: v for k, v in res.items() if k not in ("missing",)}).lower()
    assert "typescript" not in body and "graphql" not in body


def test_most_emphasised_skill_comes_first(master):
    job = J("Shopify Developer", "Shopify Shopify Liquid Liquid Shopify React")
    cv = cvmod.build_cv(job, master)
    assert cv["matched"][0].startswith("Shopify")
    frontend = dict(cv["skills"])["Frontend"]
    assert frontend[0].startswith("Shopify")


@pytest.mark.parametrize("track", cvmod.TRACKS)
def test_day_job_bullets_never_mention_project_stack(master, track):
    """Your rule: Softvence bullets = Shopify/frontend work only. React/Node/Mongo live under Projects."""
    cv = cvmod.build_cv(J("Any Role", "react node mongodb express firebase"), master, track=track)
    day_job = " ".join(b for e in cv["experience"] for b in e["bullets"]).lower()
    for banned in ["react", "node", "mongo", "express", "firebase", "next.js"]:
        assert banned not in day_job, f"{banned} leaked into Softvence bullets for track {track}"


@pytest.mark.parametrize("track", cvmod.TRACKS)
def test_all_text_is_supported_by_master(master, track):
    cv = cvmod.build_cv(J("Any Role", "typescript python docker aws"), master, track=track)
    body = " ".join([cv["summary"], cv["headline"]] + [n for _, ns in cv["skills"] for n in ns]
                    + [b for e in cv["experience"] for b in e["bullets"]]
                    + [b for p in cv["projects"] for b in p["bullets"]])
    assert cvmod.unsupported_terms(body, master) == []


def test_render_docx_is_ats_clean(master, tmp_path):
    res = cvmod.generate(J("Shopify Developer", "Liquid"), master, tmp_path, want_pdf=False)
    assert res["problems"] == []
    from docx import Document
    d = Document(str(res["docx"]))
    assert not d.tables
    heads = [p.text for p in d.paragraphs if p.style.name == "Heading 1"]
    assert heads[0] == "PROFESSIONAL SUMMARY" and "EXPERIENCE" in heads
    assert re.fullmatch(r"[A-Za-z0-9 ._-]+", res["docx"].name)


def test_graduate_track_puts_education_first(master, tmp_path):
    res = cvmod.generate(J("Management Trainee Officer", "any discipline"), master, tmp_path, want_pdf=False)
    from docx import Document
    heads = [p.text for p in Document(str(res["docx"])).paragraphs if p.style.name == "Heading 1"]
    assert heads.index("EDUCATION") < heads.index("EXPERIENCE")


@pytest.mark.skipif(not cvmod.shutil.which("soffice"), reason="LibreOffice not installed")
def test_pdf_fits_one_page(master, tmp_path):
    res = cvmod.generate(J("Frontend Developer", "React Tailwind"), master, tmp_path)
    assert res["pdf"] and res["pages"] == 1


def test_llm_summary_rejects_invented_tech(master):
    class Bad:
        messages = None

        def __init__(self, text):
            self.messages = self
            self.t = text

        def create(self, **kw):
            c = type("C", (), {"text": self.t})
            return type("R", (), {"content": [c]})

    job = J("Shopify Developer", "x")
    cv = cvmod.build_cv(job, master)
    assert cvmod.llm_summary(cv, job, master, Bad("Expert in Python and Docker with 10 years.")) is None
    assert cvmod.llm_summary(cv, job, master, Bad("I love Shopify.")) is None  # first person rejected
    ok = "CSE graduate with over a year of Shopify and Liquid experience at Softvence Agency."
    assert cvmod.llm_summary(cv, job, master, Bad(ok)) == ok
