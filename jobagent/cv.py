"""Job-specific, ATS-friendly CV generation.

Rules baked in:
  * Facts come ONLY from config/cv_master.yaml. We reorder, select and lightly re-phrase; we never add a skill.
  * JD keywords that you do NOT have are reported as "missing", never inserted.
  * Output is one column, plain text, standard headings, no tables / images / text boxes / header-footer text.
  * Day-job (Softvence) bullets never mention React/Node/MongoDB etc. (those live under Projects).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

import yaml

from .models import Job
from .scoring import clean_text, has_term

TRACKS = ("shopify", "frontend", "fullstack", "govt_it", "graduate")

# Terms a JD may ask for. If one is in the JD and NOT in your master CV, it is reported as missing.
EXTRA_TERMS = [
    "typescript", "python", "java", "php", "laravel", "wordpress", "aws", "azure", "docker", "kubernetes",
    "angular", "vue", "svelte", "graphql", "postgresql", "sql server", "oracle", "c#", ".net", "c++", "flutter",
    "react native", "redux", "jest", "cypress", "selenium", "ci/cd", "jenkins", "devops", "linux", "django",
    "flask", "spring boot", "kotlin", "swift", "seo", "google analytics", "wix", "woocommerce", "magento",
    "bigcommerce", "shopify plus", "shopify apps", "tableau", "power bi", "excel", "machine learning",
    "photoshop", "illustrator", "figma", "jira", "agile", "scrum", "testing", "unit testing", "microservices",
    "redis", "rabbitmq", "firebase auth", "webpack", "sass", "bootstrap", "jquery",
]
_BACKEND_WORDS = ["react", "next.js", "node", "express", "mongodb", "mongoose", "firebase", "mern"]


# ------------------------------------------------------------------ master CV
def load_master(path: Path | str) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def flat_skills(master: dict) -> list[tuple[str, str, list[str]]]:
    """[(group, display name, match terms)]"""
    out = []
    for group, items in master["skills"].items():
        for it in items:
            out.append((group, it["name"], [it["name"].lower()] + [a.lower() for a in it.get("aliases", [])]))
    return out


def _months(start: str, end: str) -> int:
    fmt = "%B %Y"
    s = datetime.strptime(start, fmt)
    e = datetime.now() if end.lower() in ("present", "current", "now") else datetime.strptime(end, fmt)
    return max(0, (e.year - s.year) * 12 + e.month - s.month)


# ------------------------------------------------------------------ analysis
def classify_track(job: Job) -> str:
    title = job.title.lower()
    text = f"{title} {clean_text(job.description).lower()}"
    if has_term("shopify", title) or has_term("liquid", title) or text.count("shopify") >= 3:
        return "shopify"
    if any(has_term(t, title) for t in ["assistant programmer", "programmer", "it officer", "system analyst",
                                         "systems analyst", "ict officer", "assistant director"]):
        return "govt_it"
    if any(has_term(t, title) for t in ["full stack", "full-stack", "fullstack", "mern", "backend", "back-end"]):
        return "fullstack"
    if any(has_term(t, title) for t in ["frontend", "front-end", "front end", "react", "ui developer", "web developer", "ui"]):
        return "frontend"
    if any(has_term(t, title) for t in ["trainee", "officer", "executive", "analyst", "associate", "coordinator",
                                         "graduate", "assistant", "specialist", "support", "customer"]):
        return "graduate"
    if any(has_term(t, title) for t in ["developer", "engineer", "software"]):
        return "fullstack" if any(has_term(w, text) for w in ["node", "express", "mongodb", "backend"]) else "frontend"
    return "graduate"


def analyse_keywords(job: Job, master: dict) -> tuple[list[str], list[str]]:
    """(your skills the JD mentions, most-emphasised first; JD terms you do NOT have)"""
    title = job.title.lower()
    text = f"{title} {clean_text(job.description).lower()}"
    ranked, known = [], set()
    for _, name, terms in flat_skills(master):
        terms = set(terms)
        known.update(terms)
        hits = sum(len(re.findall(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text)) for t in terms)
        if hits:
            ranked.append((name, hits + (5 if any(has_term(t, title) for t in terms) else 0)))
    matched = [n for n, _ in sorted(ranked, key=lambda x: -x[1])]  # stable for ties
    missing = [t for t in EXTRA_TERMS if t not in known and has_term(t, text)]
    return matched, missing


# ------------------------------------------------------------------ building
def _summary(track: str, master: dict, matched: list[str]) -> str:
    exp = master["experience"][0]
    yrs = _months(exp["start"], exp["end"])
    duration = "over a year" if yrs >= 12 else f"{yrs} months"
    cgpa = "CGPA 3.60/4.00"
    top = ", ".join(matched[:4])
    focus = f" Core strengths: {top}." if top else ""
    if track == "shopify":
        return (f"Computer Science & Engineering graduate ({cgpa}) with {duration} of professional Shopify experience at "
                f"{exp['company']}, building and customizing responsive storefronts and working directly with clients on "
                f"requirements and delivery. Also built full-stack projects with React.js, Node.js and MongoDB.{focus}")
    if track == "frontend":
        return (f"Frontend developer and Computer Science & Engineering graduate ({cgpa}) with {duration} of professional "
                f"experience delivering responsive, clean user interfaces, plus three React.js and Tailwind CSS projects.{focus}")
    if track == "fullstack":
        return (f"Full-stack developer and Computer Science & Engineering graduate ({cgpa}) who built ClassNet, EduScholar and "
                f"TechTALKS with React.js, Node.js, Express.js, MongoDB and Firebase, and has {duration} of professional "
                f"frontend experience.{focus}")
    if track == "govt_it":
        return (f"Computer Science & Engineering graduate from American International University-Bangladesh ({cgpa}) with "
                f"hands-on programming experience in JavaScript, React.js, Node.js and MongoDB through {duration} of "
                f"professional work and three full-stack projects.{focus}")
    return (f"Motivated Computer Science & Engineering graduate ({cgpa}) with {duration} of professional experience "
            f"communicating directly with clients, collaborating in teams and delivering web projects on schedule. "
            f"Strong in communication, teamwork, problem solving and adaptability.{focus}")


def _order_by(items: list, key) -> list:
    return sorted(items, key=key, reverse=True)  # stable: ties keep original order


def build_cv(job: Job, master: dict, track: str | None = None, llm_client=None, model: str | None = None) -> dict:
    track = track or classify_track(job)
    matched, missing = analyse_keywords(job, master)
    text = f"{job.title.lower()} {clean_text(job.description).lower()}"
    rank = {n: i for i, n in enumerate(matched)}

    # skills: JD-matched first inside every group, most-emphasised first
    groups = []
    for group, items in master["skills"].items():
        names = [it["name"] for it in items]
        groups.append((group, _order_by(names, lambda n: -rank.get(n, 10**6))))
    if track in ("graduate", "govt_it"):
        groups = [("Core Skills", list(master["interpersonal"]))] + groups
    else:
        groups.append(("Interpersonal", list(master["interpersonal"])))

    # experience bullets
    exp_out = []
    track_tags = {"shopify": {"shopify", "ecommerce", "client"}, "frontend": {"frontend", "ui"},
                  "fullstack": {"frontend", "teamwork"}, "govt_it": {"debugging", "frontend"},
                  "graduate": {"client", "communication", "coordination", "teamwork"}}[track]
    for e in master["experience"]:
        bullets = []
        for b in _order_by(e["bullets"], lambda b: len(set(b.get("tags", [])) & track_tags)):
            bullets.append(b["shopify"] if track == "shopify" and b.get("shopify") else b["text"])
        exp_out.append({"title": e["title"], "company": e["company"], "start": e["start"], "end": e["end"],
                        "bullets": bullets})

    # projects ranked by overlap with the JD
    def proj_score(p):
        hay = [t.lower() for t in p.get("tags", [])] + [t.lower() for t in p["tech"]]
        return sum(1 for h in hay if has_term(h, text))
    limit = 2 if track in ("shopify", "graduate") else 3
    projects = _order_by(master["projects"], proj_score)[:limit]
    proj_out = [{"name": p["name"], "subtitle": p["subtitle"], "kind": p.get("kind"), "tech": p["tech"],
                 "bullets": p["bullets"][:3 if track in ("shopify", "graduate") else 4]} for p in projects]

    cv = {
        "track": track, "name": master["name"], "contact": master["contact"],
        "headline": master["headlines"][track],
        "summary": _summary(track, master, matched),
        "skills": groups, "experience": exp_out, "projects": proj_out,
        "education": master["education"], "languages": master["languages"],
        "education_first": track in ("graduate", "govt_it"),
        "matched": matched, "missing": missing,
    }
    if llm_client is not None:
        cv["summary"] = llm_summary(cv, job, master, llm_client, model) or cv["summary"]
    return cv


# ------------------------------------------------------------------ safety: never invent
def unsupported_terms(text: str, master: dict) -> list[str]:
    """Technologies named in `text` that are not in the master CV."""
    known = {t for _, _, terms in flat_skills(master) for t in terms}
    low = text.lower()
    return [t for t in EXTRA_TERMS if t not in known and has_term(t, low)]


def llm_summary(cv: dict, job: Job, master: dict, client, model: str | None = None) -> str | None:
    import os
    model = model or os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
    facts = (f"Degree: {master['facts']['degree_short']}. Experience: {master['facts']['experience_short']}. "
             f"Skills: {', '.join(n for _, n, _ in flat_skills(master))}. "
             f"Projects: {', '.join(p['name'] for p in master['projects'])}. "
             f"Interpersonal: {', '.join(master['interpersonal'])}.")
    prompt = (f"Write a 2-3 sentence CV professional summary tailored to this job. Use ONLY the facts below; do not "
              f"mention any technology, employer, number or achievement not listed. No first-person pronouns. "
              f"Weave in the job's own wording only where it matches a listed fact. Return ONLY the summary.\n\n"
              f"FACTS: {facts}\n\nJOB TITLE: {job.title}\nCOMPANY: {job.company}\n"
              f"JOB DESCRIPTION: {clean_text(job.description)[:2500]}")
    try:
        resp = client.messages.create(model=model, max_tokens=250, messages=[{"role": "user", "content": prompt}])
        text = resp.content[0].text.strip()
    except Exception:  # noqa: BLE001
        return None
    if unsupported_terms(text, master) or re.search(r"\b(I|my|me)\b", text):
        return None  # reject; keep the deterministic template
    return text


# ------------------------------------------------------------------ rendering (python-docx)
REQUIRED_HEADINGS = ["PROFESSIONAL SUMMARY", "TECHNICAL SKILLS", "EXPERIENCE", "EDUCATION"]


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:40] or "Job"


def render_docx(cv: dict, path: Path, font_pt: float = 10.5, margin_in: float = 0.7) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)  # A4
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Inches(margin_in))
    sec.top_margin = sec.bottom_margin = Inches(max(0.5, margin_in - 0.1))

    def set_font(style, size, bold=False):
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.color.rgb = RGBColor(0, 0, 0)
        rpr = style.element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.append(rfonts)
        for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rfonts.set(qn(a), "Calibri")

    set_font(doc.styles["Normal"], font_pt)
    set_font(doc.styles["Heading 1"], font_pt + 0.5, bold=True)
    set_font(doc.styles["List Bullet"], font_pt)
    doc.styles["Normal"].paragraph_format.space_after = Pt(0)

    def para(text="", bold=False, size=None, align=None, after=0, before=0, style=None):
        p = doc.add_paragraph(style=style)
        if text:
            r = p.add_run(text)
            r.bold = bold
            if size:
                r.font.size = Pt(size)
        if align:
            p.alignment = align
        p.paragraph_format.space_after, p.paragraph_format.space_before = Pt(after), Pt(before)
        return p

    def heading(text):
        p = doc.add_paragraph(style="Heading 1")
        p.add_run(text.upper())
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(7), Pt(2)
        p.paragraph_format.keep_with_next = True
        pbdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "000000")):
            bottom.set(qn(k), v)
        pbdr.append(bottom)
        p._p.get_or_add_pPr().append(pbdr)

    def bullets(items):
        for t in items:
            p = doc.add_paragraph(t, style="List Bullet")
            p.paragraph_format.space_after = Pt(0)

    c = cv["contact"]
    para(cv["name"].upper(), bold=True, size=font_pt + 7, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(cv["headline"], size=font_pt + 0.5, align=WD_ALIGN_PARAGRAPH.CENTER, after=1)
    para(f"{c['location']} | {c['phone']} | {c['email']}", align=WD_ALIGN_PARAGRAPH.CENTER)
    para(f"{c['linkedin']} | {c['github']} | {c['portfolio']}", align=WD_ALIGN_PARAGRAPH.CENTER)

    def edu_section():
        heading("Education")
        for e in cv["education"]:
            para(e["degree"], bold=True, before=2)
            line = " | ".join(x for x in (e["school"], e["detail"]) if x)
            if line:
                para(line)

    heading("Professional Summary")
    para(cv["summary"])
    if cv["education_first"]:
        edu_section()
    heading("Technical Skills" if not cv["education_first"] else "Technical Skills")
    for group, names in cv["skills"]:
        p = doc.add_paragraph()
        r = p.add_run(f"{group}: ")
        r.bold = True
        p.add_run(", ".join(names))
    heading("Experience")
    for e in cv["experience"]:
        p = para(before=2)
        r = p.add_run(f"{e['title']} | {e['company']}")
        r.bold = True
        p.add_run(f" | {e['start']} – {e['end']}")
        bullets(e["bullets"])
    heading("Projects")
    for pr in cv["projects"]:
        p = para(before=2)
        r = p.add_run(f"{pr['name']} – {pr['subtitle']}")
        r.bold = True
        if pr.get("kind"):
            p.add_run(f" ({pr['kind']})")
        bullets(pr["bullets"])
        para("Technologies: " + ", ".join(pr["tech"]))
    if not cv["education_first"]:
        edu_section()
    heading("Languages")
    para(", ".join(cv["languages"]))

    cp = doc.core_properties
    cp.author, cp.title, cp.subject = cv["name"], f"{cv['name']} - CV", "Curriculum Vitae"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    return path


def docx_to_pdf(docx_path: Path) -> Path | None:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    with tempfile.TemporaryDirectory() as profile_dir:
        cmd = [soffice, f"-env:UserInstallation=file://{profile_dir}", "--headless", "--convert-to", "pdf",
               "--outdir", str(docx_path.parent), str(docx_path)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        except (subprocess.SubprocessError, OSError):
            return None
    pdf = docx_path.with_suffix(".pdf")
    return pdf if pdf.exists() else None


def pdf_pages(pdf: Path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(pdf)).pages)


def ats_check(docx_path: Path) -> list[str]:
    """Return a list of ATS problems (empty list = clean)."""
    from docx import Document
    doc = Document(str(docx_path))
    problems = []
    if doc.tables:
        problems.append("contains tables")
    xml = doc.element.xml
    if "w:drawing" in xml or "w:pict" in xml or "txbxContent" in xml:
        problems.append("contains images / text boxes")
    for s in doc.sections:
        if any(p.text.strip() for p in s.header.paragraphs) or any(p.text.strip() for p in s.footer.paragraphs):
            problems.append("text in header/footer (ATS often ignores it)")
    text = "\n".join(p.text for p in doc.paragraphs)
    heads = {p.text for p in doc.paragraphs if p.style.name == "Heading 1"}
    for h in REQUIRED_HEADINGS:
        if h not in heads:
            problems.append(f"missing heading {h}")
    if not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text):
        problems.append("no email found in body text")
    if not re.search(r"\+?\d[\d\s-]{8,}", text):
        problems.append("no phone found in body text")
    return problems


def generate(job: Job, master: dict, out_dir: Path, track: str | None = None, llm_client=None,
             want_pdf: bool = True) -> dict:
    """Build + render. Shrinks font/margins in small steps until the PDF fits on 1 page (max 2)."""
    cv = build_cv(job, master, track=track, llm_client=llm_client)
    base = f"{_slug(master['name'])}_CV_{_slug(job.company)}_{_slug(job.title)}"
    docx_path, pdf, pages = out_dir / f"{base}.docx", None, None
    for font, margin in [(10.5, 0.7), (10, 0.6), (9.5, 0.55)]:
        render_docx(cv, docx_path, font, margin)
        if not want_pdf:
            break
        pdf = docx_to_pdf(docx_path)
        if pdf is None:
            break
        pages = pdf_pages(pdf)
        if pages <= 1:
            break
    return {"cv": cv, "docx": docx_path, "pdf": pdf, "pages": pages, "problems": ats_check(docx_path)}
