# Scanners

Scanners look for new postings and queue them as leads for you to import or skip. They never apply for you.

## Public board APIs (on by default)

The `ats_scan` feature reads the public job-board APIs of three applicant tracking systems:

- Greenhouse
- Lever
- Ashby

You choose the companies in the watchlist in `data/profile.json`:

```json
"scanner": {
  "lanes": ["platform engineering", "ai engineering"],
  "levels": ["senior", "staff", "principal"],
  "locations": ["remote", "austin"],
  "watchlist": [
    {"ats": "greenhouse", "slug": "examplecorp"},
    {"ats": "lever", "slug": "examplelabs"},
    {"ats": "ashby", "slug": "exampleco"}
  ]
}
```

The `slug` is the part of the company's board URL after the ATS host, for example `boards.greenhouse.io/examplecorp`. The `lanes`, `levels` and `locations` lists filter titles and places so you only see roles you care about.

## Behaving politely

The scanner identifies itself with an honest user agent (it says what it is and does not pretend to be a browser) and pauses between requests. Keep your watchlist modest. Do not lower the delays, and do not run it in a tight loop.

Some boards disallow automated access in their terms. These endpoints are public and meant for job-board embeds, but you are responsible for how you use them.

You can try a scan without queueing anything:

```bash
python3 tracker/ats_scan.py --dry-run
```

Script options may change while v0.1 is being finished; check the file's header.

## LinkedIn fetch (off by default)

The `linkedin_fetch` feature can pull a posting's text from a LinkedIn endpoint when you give it a LinkedIn job link. Treat it as risky:

- LinkedIn's robots.txt and User Agreement do not permit automated access to that endpoint.
- LinkedIn may restrict your account or IP address.
- Enabling it shows a consent notice. Your consent is recorded in the settings log.
- While it is off, the server refuses the call with 403 `feature disabled: linkedin_fetch`, and agents must not work around it.

Safe alternative: copy the posting text and paste it into the paste inbox yourself.

## Leads

Scanner leads appear in the review list. For each one choose import, skip or reset. Imported leads become applications with the posting cached under `data/postings/`.
