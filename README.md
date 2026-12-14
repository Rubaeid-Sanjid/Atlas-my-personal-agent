# Job Agent (Steps 1-3: find, score, tailor CV)

Pipeline: **find jobs -> score -> (Step 3) tailor CV -> (Step 4) draft email -> (Step 5) YOU approve -> (Step 6) send**

Done now: find + score (tech AND non-tech, salary-aware) and ATS CV tailoring. Nothing here sends email or applies anywhere.

## Setup (once)

```bash
cd job-agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q                                      # should print: 59 passed
```

Edit `config/profile.yaml` (put your email, tweak search terms / scoring weights).

## Daily use

```bash
python -m jobagent run --no-gmail      # fetch public job boards, score, show the best
python -m jobagent list --min-score 60 # re-show
python -m jobagent show <id>           # details + why it scored that way
python -m jobagent mark <id> shortlisted   # or skipped / applied
python -m jobagent report              # writes reports/jobs_<date>.md
```

Remotive asks for only a few API calls per day: run `fetch` once or twice a day, not in a loop.


## Not only tech jobs

`config/profile.yaml` already scores graduate/bank/government roles too: Management Trainee Officer, Assistant Programmer,
Assistant Director, IT Officer, Business/Data Analyst, E-commerce Executive, GRC / security analyst, and more.
- **Degree fit**: "any discipline" and CSE/IT roles get a bonus; roles needing another degree (Pharmacy, MBBS...) get a penalty.
- **Salary**: reads BDT/USD, `k`, Bengali digits and govt pay scales (Grade-9 = 44,000-1,05,900 is judged by its starting pay).
  **Set your real numbers**: `scoring.salary.floor_monthly_bdt` and `target_monthly_bdt`. High salary => higher score.
- **More sources for Bangladesh govt/bank circulars**: subscribe to Bdjobs email alerts (uncomment the `bdjobs` rule) and/or add
  any circular site's RSS feed under `sources.rss_feeds`. Govt basic pay excludes allowances, so compare carefully.

## Tailored, ATS-friendly CV for each job

```bash
python -m jobagent cv <job-id>                       # uses the stored description
python -m jobagent cv <job-id> --jd-file jd.txt      # BEST: paste the full JD into jd.txt (LinkedIn emails don't include it)
python -m jobagent cv --title "Shopify Developer" --company Acme --jd-file jd.txt   # job not in the database
python -m jobagent cv <job-id> --jd-file jd.txt --llm   # optional: Claude rewrites only the summary (facts-only guard)
```

Output goes to `cvs/<job-id>/` as **DOCX + PDF** (A4, one page). It also prints:
- JD keywords you HAVE (placed first), and JD keywords you do NOT have (listed for you, **never inserted**).
- An ATS check: no tables / images / text boxes / header-footer text, standard headings, email + phone in the body.

How it stays honest: everything comes from `config/cv_master.yaml` (your PDF, structured). It picks one of 5 tracks
(shopify, frontend, fullstack, govt_it, graduate), reorders skills/bullets/projects, and swaps the headline + summary.
Softvence bullets never mention React/Node/MongoDB (tests enforce it). Lines marked `# CONFIRM` in cv_master.yaml are small
additions beyond your PDF (Liquid wording, end date): check them.

## Gmail setup (reads LinkedIn alert emails, read-only)

1. In LinkedIn: search "Shopify Developer", "Frontend Developer" etc. -> **Set alert** (daily, email).
2. https://console.cloud.google.com -> new project -> **APIs & Services -> Library -> Gmail API -> Enable**.
3. **OAuth consent screen**: External, add your own Gmail as a **Test user**.
4. **Credentials -> Create credentials -> OAuth client ID -> Desktop app** -> download JSON -> save as `secrets/credentials.json`.
5. `python -m jobagent gmail-auth` (browser opens, approve **read-only**). Then plain `python -m jobagent run` includes Gmail.

If LinkedIn jobs look wrong (company/location mixed up): `python -m jobagent dump-email --rule linkedin`,
open `data/linkedin_latest.html`, and tune `link_regex` in `config/profile.yaml`. Alert emails change layout sometimes.

You can add Bdjobs (or any site with email alerts) the same way: subscribe, look at one real email, add a rule in `gmail.rules`.

## Optional: smarter ranking with Claude

```bash
cp .env.example .env     # put ANTHROPIC_API_KEY (Claude API key: separate from the claude.ai app, pay-per-use)
python -m jobagent score --rescore --llm
```
Only the top ~15 keyword matches are sent. It catches things rules miss (visa limits, scammy posts).

## Known limits (honest list)

- LinkedIn alert emails have **title/company/location only, no full job description**. Scores for those are title-based; open the link to read the JD.
- Public API field names (Remotive, RemoteOK, Jobicy, Arbeitnow) were written from their documented formats and mock-tested, **not live-tested** (my sandbox blocked those hosts). If one source shows `FAILED`, run with `-v` and send me the message.
- No scraping of LinkedIn itself, on purpose (ToS / account risk).

## Layout

```
config/profile.yaml     everything tunable (sources, scoring, CV rules)
jobagent/sources/       one file per job source + gmail_alerts.py
jobagent/scoring.py     rule-based 0-100 score with reasons
jobagent/llm.py         optional Claude re-ranking
jobagent/salary.py      salary parser (BDT/USD, Bengali digits, pay scales)
jobagent/cv.py          CV tailoring + DOCX/PDF render + ATS check
config/cv_master.yaml   your CV as structured facts (single source of truth)
jobagent/db.py          SQLite (data/jobs.db), dedupes across sources
tests/                  pytest
```
