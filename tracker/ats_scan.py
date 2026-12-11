#!/usr/bin/env python3
"""Company job-board scan (Greenhouse, Ashby, Lever, Workday) -> the tracker.

Reads public board APIs for the companies in profile.json scanner.watchlist, keeps fresh postings whose
title matches the scanner's levels and lanes and whose location is remote or in the configured areas,
drops anything the tracker already has (URL, or company + role), and adds the rest through
POST /api/applications as status "To apply", origin "scan".

Usage: python3 tracker/ats_scan.py [--dry-run] [--days 3]
Env: JOBHQ_URL (default http://127.0.0.1:8765), DATA_DIR (profile location)
"""
import concurrent.futures as cf
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
import config  # noqa: E402

JOBHQ = os.environ.get("JOBHQ_URL", "http://127.0.0.1:8765")
UA = {"User-Agent": config.user_agent()}
SCAN = config.get_profile().get("scanner", {})


def rx(patterns, flags=re.I):
    """Compile a list of regex strings into one alternation (None when empty)."""
    pats = []
    for p in patterns or []:
        try:
            re.compile(p)
            pats.append("(?:" + p + ")")
        except re.error:
            print(f"ignoring bad scanner regex: {p!r}")
    return re.compile("|".join(pats), flags) if pats else None


LEVEL = rx(SCAN.get("levels"))
FUNC = rx(SCAN.get("functions"))
DROP = rx(SCAN.get("exclude"))
LOCAL = rx(SCAN.get("locations"))
NON_US = re.compile(r"\b(canada|toronto|vancouver|montreal|uk|united kingdom|london|ireland|dublin|germany|berlin|"
                    r"france|paris|spain|madrid|netherlands|amsterdam|poland|india|bangalore|bengaluru|hyderabad|"
                    r"singapore|japan|tokyo|australia|sydney|brazil|mexico|emea|apac|latam|europe|israel|tel aviv|"
                    r"korea|seoul|china|zurich|switzerland|sweden|stockholm|denmark|portugal|lisbon)\b", re.I)
LANES = []
for _l in SCAN.get("lanes", []):
    try:
        LANES.append({"name": _l.get("name", "lane"), "title": re.compile(_l["title"], re.I),
                      "require": re.compile(_l["require"], re.I) if _l.get("require") else None,
                      "bonus": re.compile(_l["bonus"], re.I) if _l.get("bonus") else None,
                      "remote_only": bool(_l.get("remote_only")), "score": int(_l.get("score", 1)), "max": int(_l.get("max", 0))})
    except (KeyError, re.error) as e:
        print(f"ignoring bad lane {_l!r}: {e}")


def get(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20))


def ts(v):
    """ISO string or epoch ms -> aware datetime (None if unknown)."""
    if v is None or v == "":
        return None
    try:
        if isinstance(v, (int, float)):
            return datetime.datetime.fromtimestamp(v / 1000, datetime.timezone.utc)
        return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


WD_QUERIES = SCAN.get("workday_queries") or ["engineer"]


def wd_posted(t):
    now = datetime.datetime.now(datetime.timezone.utc)
    t = (t or "").lower()
    if "today" in t:
        return now
    if "yesterday" in t:
        return now - datetime.timedelta(days=1)
    m = re.search(r"posted (\d+) days? ago", t)
    return now - datetime.timedelta(days=int(m.group(1))) if m else None  # "30+ Days Ago"/unknown -> not fresh


def workday(w):
    host, seen, out = w["host"], set(), []
    for i, q in enumerate(WD_QUERIES):
        if i:
            time.sleep(2)  # low rate per tenant
        req = urllib.request.Request(f"https://{host}/wday/cxs/{w['tenant']}/{w['site']}/jobs", method="POST",
                                     data=json.dumps({"limit": 20, "offset": 0, "searchText": q, "appliedFacets": {}}).encode(),
                                     headers={**UA, "Content-Type": "application/json", "Accept": "application/json"})
        for tries in range(3):
            try:
                res = json.load(urllib.request.urlopen(req, timeout=20))
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or tries == 2:
                    raise
                time.sleep(5 * (tries + 1))  # rate limited: back off
        for j in res.get("jobPostings", []):
            path = j.get("externalPath") or ""
            if not path or path in seen:
                continue
            seen.add(path)
            loc = j.get("locationsText") or ""
            out.append({"title": j.get("title", ""), "location": loc, "posted": wd_posted(j.get("postedOn")),
                        "url": f"https://{host}/en-US/{w['site']}{path}", "remote": True if "remote" in loc.lower() else None,
                        "multi": bool(re.match(r"\d+ locations?$", loc.strip(), re.I))})
    return out


def board(w):
    kind, token = w["ats"], w.get("slug") or w.get("token")
    company = w.get("company") or (token or "").replace("-", " ").title()
    out = []
    if kind == "workday":
        out = workday(w)
    elif kind == "greenhouse":
        for j in get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs").get("jobs", []):
            out.append({"title": j.get("title", ""), "location": (j.get("location") or {}).get("name", ""),
                        "posted": ts(j.get("first_published") or j.get("updated_at")), "url": j.get("absolute_url", ""),
                        "remote": None})
    elif kind == "ashby":
        for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{token}").get("jobs", []):
            if j.get("isListed") is False:
                continue
            addr = ((j.get("address") or {}).get("postalAddress") or {})
            loc = ", ".join(x for x in [j.get("location", ""), addr.get("addressCountry", "")] if x)
            out.append({"title": j.get("title", ""), "location": loc, "posted": ts(j.get("publishedAt")),
                        "url": j.get("jobUrl", ""), "remote": j.get("workplaceType") == "Remote"})
    elif kind == "lever":
        for j in get(f"https://api.lever.co/v0/postings/{token}?mode=json"):
            cat = j.get("categories") or {}
            out.append({"title": j.get("text", ""), "location": cat.get("location", "") or ", ".join(cat.get("allLocations") or []),
                        "posted": ts(j.get("createdAt")), "url": j.get("hostedUrl", ""),
                        "remote": j.get("workplaceType") == "remote"})
    for o in out:
        o["company"] = company
        o["source"] = kind
    return out


def place_ok(o):
    loc = o["location"] or ""
    if o.get("multi"):
        return "check"  # "N Locations": judge the posting itself
    remote = o["remote"] or bool(re.search(r"\bremote\b|anywhere|distributed", loc, re.I))
    if LOCAL and LOCAL.search(loc):
        return "local"
    if remote and not (NON_US.search(loc) and not re.search(r"\b(us|usa|united states|north america|americas)\b", loc, re.I)):
        return "remote"
    return None


def title_ok(t):
    if not t or (LEVEL and not LEVEL.search(t)) or (FUNC and not FUNC.search(t)) or (DROP and DROP.search(t)):
        return False
    return bool(LEVEL or FUNC)


def lane_of(o):
    """(lane name, score) for a fresh in-place posting, or None. First matching lane wins."""
    for ln in LANES:
        if not ln["title"].search(o["title"]):
            continue
        if ln["require"] and not ln["require"].search(o["title"]):
            continue
        if ln["remote_only"] and o["where"] != "remote":
            continue
        return ln["name"], ln["score"] + (1 if ln["bonus"] and ln["bonus"].search(o["title"]) else 0)
    return None


def canon(u):
    return (u or "").split("?")[0].rstrip("/").lower()


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def api(method, path, body=None):
    req = urllib.request.Request(JOBHQ + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def tracked():
    """(urls, (company, role) pairs) of everything the tracker already has."""
    apps = api("GET", "/api/state")["applications"]
    return ({canon(a.get(k)) for a in apps for k in ("url", "apply_url", "portal_url") if a.get(k)},
            {(norm(a.get("company")), norm(a.get("role"))) for a in apps})


def lane_cap(keep):
    """Apply each lane's optional "max" (rows kept per run), order kept."""
    caps = {ln["name"]: ln["max"] for ln in LANES if ln["max"]}
    seen, out = {}, []
    for o in keep:
        seen[o["lane"]] = seen.get(o["lane"], 0) + 1
        if o["lane"] not in caps or seen[o["lane"]] <= caps[o["lane"]]:
            out.append(o)
    return out


def to_row(o, source):
    today = datetime.date.today().isoformat()
    return {"company": o["company"], "role": o["title"], "location": o["location"] or o["where"], "url": o["url"],
            "apply_url": o["url"], "comp": o.get("comp", ""), "status": "To apply", "source": source, "origin": "scan",
            "discussed": today, "notes": f"Scan {today} ({source}, lane: {o['lane']}, {o['where']})."}


def main():
    dry = "--dry-run" in sys.argv
    days = float(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else float(SCAN.get("days", 3))
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    watch = [w for w in SCAN.get("watchlist", []) if w.get("ats")]
    if not watch or not LANES:
        sys.exit("Nothing to scan: add scanner.watchlist and scanner.lanes to your profile.json")
    found, errors = [], []
    with cf.ThreadPoolExecutor(12) as ex:
        futs = {ex.submit(board, w): w for w in watch if w["ats"] != "workday"}
        for f in cf.as_completed(futs):
            try:
                found += f.result()
            except Exception as e:
                errors.append(f"{futs[f].get('slug') or futs[f].get('company')}: {str(e)[:60]}")
    for w in (w for w in watch if w["ats"] == "workday"):  # one tenant at a time: Workday rate-limits bursts
        try:
            found += board(w)
        except Exception as e:
            errors.append(f"{w.get('company')}: {str(e)[:60]}")
        time.sleep(2)
    fresh = [o for o in found if o["posted"] and o["posted"] >= since and title_ok(o["title"])]
    keep = []
    for o in fresh:
        where = place_ok(o)
        if where:
            o["where"] = where
            lane = lane_of(o)
            if lane:
                o["lane"], o["score"] = lane
                keep.append(o)
    # drop anything the tracker already has (URL, or company + title)
    try:
        urls, pairs = tracked()
    except Exception as e:
        if not dry:
            sys.exit(f"Tracker not reachable at {JOBHQ} ({e}); nothing added")
        errors.append(f"tracker: {e}")
        urls, pairs = set(), set()
    seen = set()
    fresh_keep = []
    for o in keep:
        if canon(o["url"]) in urls or (norm(o["company"]), norm(o["title"])) in pairs or canon(o["url"]) in seen:
            continue
        seen.add(canon(o["url"]))
        fresh_keep.append(o)
    keep = fresh_keep
    keep.sort(key=lambda o: (-o["score"], o["where"] != "remote", -o["posted"].timestamp()))
    keep = lane_cap(keep)[:60]
    print(f"{len(watch)} boards, {len(found)} postings, {len(fresh)} fresh in-lane titles, {len(keep)} new"
          + (f"; errors: {len(errors)}" if errors else ""))
    for o in keep:
        print(f"  {o['posted']:%m-%d} {o['where']:8} {o['lane']:8} {o['company']}: {o['title']} ({o['location']})")
    for e in errors:
        print("  ! " + e)
    if dry or not keep:
        return
    res = api("POST", "/api/applications", [to_row(o, o["source"]) for o in keep])
    print(f"added {len(res.get('added', []))} rows to the tracker")


if __name__ == "__main__":
    main()
