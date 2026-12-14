import base64

from jobagent.sources.gmail_alerts import extract_html, parse_alert_html

RULE = {
    "name": "linkedin",
    "link_regex": r"linkedin\.com/(?:comm/)?jobs/view/(?:[^/?\"]*-)?(\d{6,})",
    "url_template": "https://www.linkedin.com/jobs/view/{id}",
}

HTML = """
<html><body>
<table><tr><td><h2>Your job alert for Shopify Developer</h2></td></tr></table>
<table><tr><td>
  <a href="https://www.linkedin.com/comm/jobs/view/4012345678?trackingId=abc&refId=zzz"><img alt="logo"></a>
  <a href="https://www.linkedin.com/comm/jobs/view/4012345678?trackingId=abc"><span>Shopify Developer</span></a>
  <p>Acme Commerce</p><p>Dhaka, Dhaka, Bangladesh</p><p>2 days ago</p><p>Easy Apply</p>
  <a href="https://www.linkedin.com/comm/jobs/view/4012345678?x=1">View job</a>
</td></tr></table>
<table><tr><td>
  <a href="https://www.linkedin.com/comm/jobs/view/4099999999?trackingId=def"><span>Front-End Developer (React)</span></a>
  <p>Globex · Remote</p><p>Actively recruiting</p>
</td></tr></table>
<a href="https://www.linkedin.com/jobs/search/?x=1">See all jobs</a>
<p>Unsubscribe</p>
</body></html>
"""


def test_parses_two_jobs_and_dedupes_anchors():
    jobs = parse_alert_html(HTML, RULE, subject="Shopify Developer: 2 new jobs")
    assert len(jobs) == 2
    by_title = {j.title: j for j in jobs}
    a = by_title["Shopify Developer"]
    assert a.company == "Acme Commerce"
    assert a.location == "Dhaka, Dhaka, Bangladesh"
    assert a.url == "https://www.linkedin.com/jobs/view/4012345678"  # tracking stripped
    b = by_title["Front-End Developer (React)"]
    assert (b.company, b.location) == ("Globex", "Remote")


def test_extract_html_from_nested_payload():
    enc = lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")
    payload = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/plain", "body": {"data": enc("plain")}},
        {"mimeType": "multipart/related", "parts": [{"mimeType": "text/html", "body": {"data": enc("<b>hi</b>")}}]},
    ]}
    assert extract_html(payload) == "<b>hi</b>"
    assert extract_html({"mimeType": "text/plain", "body": {}}) == ""


def test_no_matching_links_returns_empty():
    assert parse_alert_html("<html><body><a href='https://example.com'>x</a></body></html>", RULE) == []
