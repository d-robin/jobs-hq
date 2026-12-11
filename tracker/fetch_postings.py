"""Fetch LinkedIn postings via the public guest endpoint and cache them in DATA_DIR/postings/<id>.json.

Only runs when the linkedin_fetch feature is enabled in settings (it is off by default, and enabling it
requires an explicit consent: LinkedIn does not permit automated access).

    python3 tracker/fetch_postings.py 4434775646 4415722306 ...
    python3 tracker/fetch_postings.py --all      # every LinkedIn URL in applications.json without a cache
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
import config  # noqa: E402
import postings  # noqa: E402  (checks and cleans the text; see docs/dev/INTEGRITY.md)

OUT = os.path.join(config.DATA_DIR, "postings")
UA = config.user_agent()


class FeatureDisabled(RuntimeError):
    pass


def text(s):
    s = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", s)
    s = re.sub(r"<li[^>]*>", "\n- ", s)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", s)).strip()


def grab(pat, s, flags=re.S):
    m = re.search(pat, s, flags)
    return text(m.group(1)) if m else ""


def cache(job_id):
    """Fetch and store one posting; returns the dict."""
    os.makedirs(OUT, exist_ok=True)
    d = fetch(job_id)
    postings.write_atomic(os.path.join(OUT, job_id + ".json"), d)
    return d


def raw_grab(pat, s):
    m = re.search(pat, s, re.S)
    return m.group(1) if m else ""


def fetch(job_id):
    if not config.feature_on("linkedin_fetch"):
        raise FeatureDisabled("feature disabled: linkedin_fetch")
    req = urllib.request.Request(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}", headers={"User-Agent": UA})
    s = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
    criteria = dict(zip(
        [text(x) for x in re.findall(r'description__job-criteria-subheader[^>]*>(.*?)</h3>', s, re.S)],
        [text(x) for x in re.findall(r'description__job-criteria-text[^>]*>(.*?)</span>', s, re.S)]))
    d = {
        "id": job_id,
        "url": f"https://www.linkedin.com/jobs/view/{job_id}/",
        "title": grab(r'<h2[^>]*top-card-layout__title[^>]*>(.*?)</h2>', s),
        "company": grab(r'topcard__org-name-link[^>]*>(.*?)</a>', s) or grab(r'topcard__flavor[^>]*>(.*?)</span>', s),
        "location": grab(r'topcard__flavor topcard__flavor--bullet[^>]*>(.*?)</span>', s),
        "posted": grab(r'posted-time-ago__text[^>]*>(.*?)</span>', s),
        "applicants": grab(r'num-applicants__caption[^>]*>(.*?)</(?:span|figcaption)>', s),
        "salary": grab(r'compensation__salary[^>]*>(.*?)</div>', s) or grab(r'salary compensation__salary[^>]*>(.*?)</', s),
        "closed": bool(re.search(r"No longer accepting applications", s)),
        "criteria": criteria,
        "description": "",
        "fetched": time.strftime("%Y-%m-%d %H:%M"),
    }
    m = re.search(r'id="applyUrl"[^>]*><!--"(.*?)"-->', s)
    if m:
        u = html.unescape(m.group(1))
        q = re.search(r"url=([^&]+)", u)
        u = urllib.parse.unquote(q.group(1)) if q else u
        if re.match(r"^https?://", u, re.I):  # never keep a non-web link from a fetched page
            d["apply_url"] = u
    # The raw description markup goes through the integrity check BEFORE tags are stripped, so text a person could not
    # see on the page is removed and reported. Only the cleaned text and the verdict are stored.
    return postings.clean_record(d, raw_html=raw_grab(r'show-more-less-html__markup[^>]*>(.*?)</div>', s))


if __name__ == "__main__":
    if not config.feature_on("linkedin_fetch"):
        sys.exit("feature disabled: linkedin_fetch (enable it in settings first)")
    os.makedirs(OUT, exist_ok=True)
    ids = sys.argv[1:]
    if ids == ["--all"]:
        apps = json.load(open(os.path.join(config.DATA_DIR, "applications.json"), encoding="utf-8"))["applications"]
        ids = [m.group(1) for a in apps for m in [re.search(r"linkedin\.com/jobs/view/(\d+)", a.get("url", ""))] if m]
        ids = [i for i in ids if not os.path.exists(os.path.join(OUT, i + ".json"))]
    for i in ids:
        try:
            d = fetch(i)
            postings.write_atomic(os.path.join(OUT, i + ".json"), d)
            print(f"{i}\t{d['company']}\t{d['title']}\t{d['location']}\t{d['salary']}\t{'CLOSED' if d['closed'] else ''}\tdesc={len(d['description'])}")
        except Exception as e:
            print(f"{i}\tERROR {e}")
        time.sleep(1.2)
