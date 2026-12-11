#!/usr/bin/env python3
"""Built In list-page scan -> the tracker (plain HTTP, no LLM). Disabled unless configured.

Set profile.json scanner.builtin_site (e.g. "builtin.com" or a city site) and scanner.builtin_pages
(site-relative search paths, e.g. "/jobs/remote/search/staff-engineer"). Keeps fresh in-lane postings that
are remote or in scanner.locations, drops anything the tracker already has, and adds the rest through
POST /api/applications as "To apply", origin "scan", source "builtin".

Usage: python3 tracker/builtin_scan.py [--dry-run]
"""
import datetime
import html
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ats_scan import canon, norm, title_ok, lane_of, lane_cap, tracked, api, to_row, LOCAL, SCAN, JOBHQ  # noqa: E402
import config  # noqa: E402

UA = {"User-Agent": config.user_agent()}
SITE = (SCAN.get("builtin_site") or "").strip().replace("https://", "").replace("http://", "").strip("/")
PAGES = ["https://" + SITE + p + ("&" if "?" in p else "?") + "daysSinceUpdated=1" for p in SCAN.get("builtin_pages", [])] if SITE else []
FRESH = re.compile(r"hour|minute|today|yesterday|\b[1-3] days?\b", re.I)
TAG = re.compile(r"<[^>]+>")


def text(s):
    return re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", s or ""))).strip()


def after_icon(card, icon):
    """Text of the first <span> following an icon class (e.g. fa-location-dot)."""
    m = re.search(icon + r'[^>]*></i></div>\s*(?:<div>)?<span[^>]*>(.*?)</span>', card, re.S)
    return text(m.group(1)) if m else ""


def parse(page, url):
    host = re.match(r"https?://[^/]+", url).group(0)
    cards = []
    for c in re.split(r'(?=<div id="job-card-\d+")', page)[1:]:
        c = c[:12000]
        t = re.search(r'data-id="job-card-title"[^>]*>(.*?)</a>', c, re.S)
        href = re.search(r'href="(/job/[^"]+)"', c)
        co = re.search(r'data-id="company-title"[^>]*>(.*?)</a>', c, re.S)
        if not (t and href and co):
            continue
        posted = ""
        pm = re.search(r'fa-clock[^>]*></i>(.*?)</span>', c, re.S)
        if pm:
            posted = text(pm.group(1))
        if not posted:
            rm = re.search(r"(Reposted[^<]*)", c)
            posted = text(rm.group(1)) if rm else ""
        wt = re.search(r'<span class="font-barlow text-gray-04">\s*(Remote[^<]*|Hybrid[^<]*|In-Office[^<]*)</span>', c)
        cards.append({"company": text(co.group(1)), "title": text(t.group(1)), "url": host + html.unescape(href.group(1)),
                      "posted": posted, "work": text(wt.group(1)) if wt else "",
                      "location": after_icon(c, "fa-location-dot"), "comp": after_icon(c, "fa-sack-dollar")})
    return cards


def main():
    dry = "--dry-run" in sys.argv
    if not PAGES:
        print("Built In scan is disabled (profile scanner.builtin_site / builtin_pages not set)")
        return
    cards, counts, errors = [], [], []
    for i, u in enumerate(PAGES):
        if i:
            time.sleep(2)
        try:
            pg = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8", "replace")
            cs = parse(pg, u)
        except Exception as e:
            errors.append(f"{u}: {str(e)[:60]}")
            cs = []
        counts.append((u, len(cs)))
        cards += cs
    keep, seen = [], set()
    for o in cards:
        if "reposted" in o["posted"].lower() or not FRESH.search(o["posted"]) or not title_ok(o["title"]):
            continue
        remote = "remote" in o["work"].lower()
        if not (remote or (LOCAL and LOCAL.search(o["location"]))):
            continue
        o["where"] = "remote" if remote else "local"
        lane = lane_of(o)
        if not lane or canon(o["url"]) in seen:
            continue
        seen.add(canon(o["url"]))
        o["lane"], o["score"] = lane
        keep.append(o)
    try:
        urls, pairs = tracked()
    except Exception as e:
        if not dry:
            sys.exit(f"Tracker not reachable at {JOBHQ} ({e}); nothing added")
        errors.append(f"tracker: {e}")
        urls, pairs = set(), set()
    keep = [o for o in keep if canon(o["url"]) not in urls and (norm(o["company"]), norm(o["title"])) not in pairs]
    keep.sort(key=lambda o: (-o["score"], o["where"] != "remote"))
    keep = lane_cap(keep)[:40]
    print(f"{len(PAGES)} pages, {len(cards)} cards, {len(keep)} kept" + (f"; errors: {len(errors)}" if errors else ""))
    for u, n in counts:
        print(f"  {n:3} cards  {u.split('//')[1].split('?')[0]}")
    for o in keep:
        print(f"  {o['where']:8} {o['lane']:8} {o['posted']:12} {o['company']}: {o['title']} ({o['location']}) {o['comp']}")
    for e in errors:
        print("  ! " + e)
    if dry or not keep:
        return
    res = api("POST", "/api/applications", [to_row(o, "builtin") for o in keep])
    print(f"added {len(res.get('added', []))} rows to the tracker")


if __name__ == "__main__":
    main()
