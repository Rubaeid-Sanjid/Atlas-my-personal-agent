import json

from jobagent import db, llm
from jobagent.models import Job, canonical_url
from jobagent.sources import remoteok, weworkremotely


def test_canonical_url_strips_tracking():
    assert canonical_url("https://A.com/jobs/1/?utm_source=x&id=7&trk=y#frag") == "https://a.com/jobs/1?id=7"


def test_db_dedupes_by_url_and_title_company_and_keeps_status():
    conn = db.connect(":memory:")
    a = Job("Shopify Developer", "Acme", "https://a.test/1", "remotive")
    same_url = Job("Shopify Developer", "Acme", "https://a.test/1?utm_x=1", "remotive")
    other_src = Job("Shopify  Developer", "ACME", "https://b.test/9", "linkedin-alert", description="full JD")
    assert db.add_jobs(conn, [a, same_url, other_src]) == (1, 2)
    jid = a.id
    db.save_score(conn, jid, 80, "why")
    assert db.set_status(conn, jid, "shortlisted")
    db.add_jobs(conn, [a])  # re-fetch must not reset score/status
    _, got = db.get_job(conn, jid)
    assert (got.score, got.status) == (80, "shortlisted")
    assert got.description == "full JD"  # filled from the duplicate that had a description


def test_top_jobs_filters_and_sorts():
    conn = db.connect(":memory:")
    for i, s in enumerate([30, 90, 60]):
        j = Job(f"Dev {i}", "Co", f"https://x.test/{i}", "t")
        db.add_jobs(conn, [j])
        db.save_score(conn, j.id, s, "")
    assert [int(j.score) for _, j in db.top_jobs(conn, min_score=50)] == [90, 60]


def test_wwr_feed_parse():
    xml = """<rss><channel><item><title>Acme: Shopify Developer</title>
    <link>https://weworkremotely.com/remote-jobs/acme-shopify</link><region>Anywhere in the World</region>
    <description>&lt;p&gt;Liquid&lt;/p&gt;</description></item></channel></rss>"""
    (job,) = weworkremotely.parse_feed(xml)
    assert (job.company, job.title, job.location) == ("Acme", "Shopify Developer", "Anywhere in the World")


def test_remoteok_filters_irrelevant(monkeypatch):
    payload = [{"legal": "notice"},
               {"position": "Shopify Developer", "company": "A", "url": "https://r.test/1", "tags": ["shopify"]},
               {"position": "Truck Driver", "company": "B", "url": "https://r.test/2", "tags": ["driving"]}]

    class R:
        def json(self):
            return payload

    monkeypatch.setattr(remoteok, "http_get", lambda *a, **k: R())
    jobs = remoteok.fetch({"sources": {"search_terms": ["shopify"]}})
    assert [j.title for j in jobs] == ["Shopify Developer"]


class FakeClient:
    def __init__(self, text):
        self.messages = self
        self._text = text

    def create(self, **kw):
        assert kw["model"] and kw["max_tokens"]

        class C:
            pass

        c = C()
        c.text = self._text
        r = C()
        r.content = [c]
        return r


def test_llm_judge_parses_and_blends(profile):
    reply = "Sure!\n" + json.dumps({"fit": 72, "reason": "good stack", "red_flags": ["US hours"]})
    fit, reason = llm.judge(Job("Shopify Dev", "A", "https://x.test/1", "t"), profile, client=FakeClient(reply))
    assert fit == 72 and "US hours" in reason
    assert llm.blend(50, 80) == 68


def test_generic_rss_parses_rss_and_atom():
    from jobagent.sources import rss
    rss_xml = """<rss><channel><item><title>Sonali Bank is hiring Senior Officer 2026</title>
    <link>https://j.test/1</link><description>Any discipline. Salary: Taka 22,000-53,060</description></item></channel></rss>"""
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Assistant Programmer</title>
    <link href="https://j.test/2"/><summary>CSE degree</summary></entry></feed>"""
    (a,) = rss.parse_feed(rss_xml, "demo")
    (b,) = rss.parse_feed(atom, "demo")
    assert a.company == "Sonali Bank" and a.url == "https://j.test/1" and a.source == "rss-demo"
    assert b.title == "Assistant Programmer" and b.url == "https://j.test/2"
