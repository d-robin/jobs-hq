"""Local job-search tracker server.

    python3 app/server.py            # then open http://127.0.0.1:8765

Stdlib only. Everything lives under DATA_DIR (env, default <repo>/data): applications.json, a timestamped
backup per save in .backups, postings/, packs/, resumes/ and the xlsx export (regenerated in the background).
Branding and feature defaults come from app.json; user settings from DATA_DIR/settings.json and profile.json.
"""
import gzip, hashlib, io, json, os, re, sys, shutil, subprocess, mimetypes, datetime, threading, time, urllib.parse, zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import onboarding  # noqa: E402
import kits  # noqa: E402
import coaching  # noqa: E402
import fonts  # noqa: E402
import integrity  # noqa: E402
import postings  # noqa: E402

ROOT = config.ROOT
APP = os.path.join(ROOT, "app")
CONTENT = os.path.join(APP, "content")
TRACKER = os.path.join(ROOT, "tracker")
D = config.DATA_DIR
DATA = os.path.join(D, "applications.json")
BACKUPS = os.path.join(D, ".backups")
PORT = int(os.environ.get("PORT", "8765"))
HOST = os.environ.get("HOST", "127.0.0.1")
RESUMES = os.path.join(D, "resumes")
DOCS = os.path.join(D, "docs")
ARCHIVE = os.path.join(D, "archive")
POSTINGS = os.path.join(D, "postings")
REVIEW = os.path.join(D, "review")
EXPORTS = os.path.join(D, "exports")
INBOX = os.path.join(D, "inbox.json")
SWEEP = os.path.join(D, "sweep_state.json")
COMPANIES = os.path.join(D, "companies.json")
PREP_SCORES = os.path.join(D, "prep_scores.json")
PACKS = os.path.join(D, "packs")
PACK_STATE = os.path.join(D, "pack_state.json")
RUN_LOG = os.path.join(D, "run_log.json")
XLSX = os.path.join(D, config.get_app().get("short_name", "HQ").replace(" ", "_") + "_Applications.xlsx")

for _d in (D, os.path.join(D, "content"), BACKUPS, RESUMES, DOCS, ARCHIVE, POSTINGS, REVIEW, EXPORTS, PACKS, os.path.join(D, "secrets")):
    os.makedirs(_d, exist_ok=True)

# first run: an empty tracker (demo data is opt-in via POST /api/demo/load)
if not os.path.exists(DATA):
    with open(DATA, "w", encoding="utf-8") as _f:
        json.dump({"next_id": 1, "applications": []}, _f)

config.get_settings()
config.get_profile()


def content_file(name):
    """Private overlay: DATA_DIR/content/<name> fully replaces the bundled app/content/<name> when present."""
    own = os.path.join(D, "content", name)
    return own if os.path.isfile(own) else os.path.join(CONTENT, name)


def _apply_timezone():
    tz = config.get_settings().get("timezone") or ""
    if tz and hasattr(time, "tzset"):
        os.environ["TZ"] = tz
        time.tzset()


_apply_timezone()

sys.path.insert(0, TRACKER)
import build_tracker  # noqa: E402
import fetch_postings  # noqa: E402

LOCK = threading.Lock()


def profile():
    return config.get_profile()


def variants():
    return [v for v in profile().get("resume_variants", []) if v.get("name")]


def variant_names():
    return {v["name"] for v in variants()}


FIELDS = ["discussed", "company", "role", "location", "comp", "variant", "fit", "gaps",
          "status", "applied_date", "follow_up", "response", "url", "notes",
          "match", "match_why", "posting_id", "apply_url", "source", "requirements", "domain", "posting_key", "origin", "portal_url", "skills", "interview_at", "interview_with", "prep", "track"]


def review_list():
    out = []
    for f in sorted(os.listdir(REVIEW)) if os.path.isdir(REVIEW) else []:
        if not f.endswith(".json"):
            continue
        try:
            b = json.load(open(os.path.join(REVIEW, f), encoding="utf-8"))
        except Exception:
            continue
        rows = b.get("rows", [])
        cnt = lambda pred: sum(1 for r in rows if pred(r))
        out.append({"id": b["id"], "title": b.get("title", b["id"]), "created": b.get("created", ""), "search": b.get("search", ""),
                    "files": b.get("files", []), "total": len(rows),
                    "suggested": cnt(lambda r: r.get("suggest")), "imported": cnt(lambda r: r.get("tracker_id")),
                    "skipped": cnt(lambda r: r.get("decision") == "skipped"),
                    "pending": cnt(lambda r: r.get("suggest") and not r.get("tracker_id") and r.get("decision") != "skipped")})
    out.sort(key=lambda b: b["created"], reverse=True)
    exports = []
    if os.path.isdir(EXPORTS):
        for dp, _, fs in os.walk(EXPORTS):
            for f in fs:
                if f.startswith("."):
                    continue
                full = os.path.join(dp, f)
                exports.append({"path": os.path.relpath(full, D), "name": os.path.relpath(full, EXPORTS),
                                "size": os.path.getsize(full),
                                "modified": datetime.datetime.fromtimestamp(os.path.getmtime(full)).strftime("%Y-%m-%d %H:%M")})
    exports.sort(key=lambda e: e["modified"], reverse=True)
    return {"batches": out, "exports": exports}


def review_path(bid):
    if not re.fullmatch(r"[\w.-]+", bid or ""):
        return None
    f = os.path.join(REVIEW, bid + ".json")
    return f if os.path.isfile(f) else None


def review_act(bid, keys, action, reason=""):
    """action: import | skip | reset. Import creates tracker rows from the batch rows (once per row)."""
    f = review_path(bid)
    if not f:
        return None
    with LOCK:
        b = json.load(open(f, encoding="utf-8"))
        db = load()
        have = {(a.get("url") or "").split("?")[0].rstrip("/").lower(): a["id"] for a in db["applications"] if a.get("url")}
        added = []
        for r in b["rows"]:
            if r["key"] not in keys:
                continue
            if action == "skip":
                r["decision"] = "skipped"
                if reason:
                    r["my_reason"] = reason
            elif action == "reset":
                r["decision"] = ""
                r.pop("my_reason", None)
            elif action == "import" and not r.get("tracker_id"):
                u = (r.get("link") or "").split("?")[0].rstrip("/").lower()
                if u in have:  # already tracked (e.g. imported from another batch)
                    r["tracker_id"] = have[u]; r["decision"] = "imported"; continue
                a = clean({"company": r.get("company"), "role": f"{r.get('title')} ({r['key']})", "location": r.get("location"),
                           "comp": r.get("pay") and r["pay"] + " a year", "url": r.get("link"), "apply_url": r.get("link"),
                           "variant": (r.get("resume") or "").split(" (")[0] if (r.get("resume") or "").split(" (")[0] in variant_names() else "",
                           "fit": r.get("fit"), "match": r.get("match"), "match_why": (r.get("reading") or "")[:140],
                           "gaps": r.get("gaps"), "notes": f"{b.get('title')} ({b.get('created')}). " + (r.get("reading") or ""),
                           "status": "To apply", "discussed": datetime.date.today().isoformat(), "domain": r.get("domain"), "origin": "manual"})
                a["id"] = db["next_id"]; db["next_id"] += 1
                apply_integrity(a)
                db["applications"].append(a); added.append(a)
                r["tracker_id"] = a["id"]; r["decision"] = "imported"
        warn = save(db) if added else None
        json.dump(b, open(f, "w", encoding="utf-8"), indent=1)
    return {"added": added, "batch": b, "warning": warn}


# ---------- data ----------

def load():
    """Fresh parse for writers (they mutate the result, then save())."""
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


_SNAP = {"key": None, "db": None}
_SNAP_LOCK = threading.Lock()


def _data_key():
    st = os.stat(DATA)
    return (st.st_mtime_ns, st.st_size)


def load_ro():
    """Cached parse for readers: reparsed only when applications.json changes. Never mutate the result."""
    key = _data_key()
    with _SNAP_LOCK:
        if _SNAP["key"] != key:
            with open(DATA, encoding="utf-8") as f:
                _SNAP["db"] = json.load(f)
            _SNAP["key"] = key
        return _SNAP["db"]


def stamp_history(db):
    """Append dated events to each application's `history` by diffing against the last saved copy.
    Catches every write path (UI edits, inbox, Gmail sweep, cloud pickup) in one place."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        prev = {a["id"]: a for a in load_ro()["applications"]}
    except Exception:
        prev = {}
    for a in db["applications"]:
        h = a.setdefault("history", [])
        old = prev.get(a["id"])
        if old is None:
            if not h:
                h.append({"at": now, "event": "added", "to": a.get("status", "")})
            continue
        if not h:  # backfill rows created before history existed
            if a.get("discussed"):
                h.append({"at": a["discussed"], "event": "added"})
            if old.get("applied_date"):
                h.append({"at": old["applied_date"], "event": "applied"})
        if old.get("status") != a.get("status"):
            h.append({"at": now, "event": "status", "from": old.get("status", ""), "to": a.get("status", "")})
        if a.get("applied_date") and a.get("applied_date") != old.get("applied_date"):
            h.append({"at": a["applied_date"], "event": "applied"})
        if old.get("interview_at") and old.get("interview_at") != a.get("interview_at"):
            log_interview(a, old["interview_at"], old.get("interview_with", ""), now)  # keep the earlier round
    for a in db["applications"]:
        if a.get("interview_at"):
            log_interview(a, a["interview_at"], a.get("interview_with", ""), now)


def log_interview(a, at, with_, now):
    """Every interview a job has had or has booked lives in a["interviews"] ({at, with, notes}), so moving
    interview_at to the next round never loses the earlier one. The Interviews tab and top strip read it."""
    lst = a.setdefault("interviews", [])
    e = next((x for x in lst if x.get("at") == at), None)
    if e is None:
        lst.append({"at": at, "with": with_ or "", "notes": ""})
        a.setdefault("history", []).append({"at": now, "event": "interview", "to": at})
        lst.sort(key=lambda x: x.get("at") or "")
    elif with_ and at == a.get("interview_at"):
        e["with"] = with_


def save(db):
    stamp_history(db)
    os.makedirs(BACKUPS, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    # one backup per 10 minutes at most: bursts of saves (sweeps, pickups) no longer copy the whole file each time
    if os.path.exists(DATA) and time.time() - BACKUP_AT[0] > 600:
        shutil.copy2(DATA, os.path.join(BACKUPS, f"applications-{stamp}.json"))
        BACKUP_AT[0] = time.time()
        olds = sorted(f for f in os.listdir(BACKUPS) if f.startswith("applications-"))     # folders (postings backup) stay
        for old in olds[:-50]:
            os.remove(os.path.join(BACKUPS, old))
    tmp = DATA + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1, ensure_ascii=False)
    os.replace(tmp, DATA)
    EXPORT_DUE.set()
    return EXPORT_WARN.pop("msg", None)


# The xlsx export takes a few seconds on small machines. Rebuilding it inside save() held LOCK for that long on every save,
# so a burst of sweep/scan saves queued UI edits for 20s+. It now runs here, once saves go quiet.
EXPORT_DUE = threading.Event()
EXPORT_WARN = {}
BACKUP_AT = [0.0]
EXPORT_MIN_GAP = 300  # the xlsx rebuild is heavy on small machines: at most once per 5 minutes


EXPORT_AT = [0.0]


def export_loop():
    while True:
        EXPORT_DUE.wait()
        while EXPORT_DUE.is_set():  # wait for 2s without saves
            EXPORT_DUE.clear()
            time.sleep(2)
        wait = EXPORT_MIN_GAP - (time.time() - EXPORT_AT[0])
        if wait > 0:
            time.sleep(wait)
            EXPORT_DUE.clear()
        EXPORT_AT[0] = time.time()
        try:
            with LOCK:
                apps = load_ro()["applications"]
            build_tracker.build(apps, XLSX)
        except ImportError:
            return  # openpyxl is optional: no xlsx export without it
        except PermissionError:
            EXPORT_WARN["msg"] = "The xlsx was open in Excel so it was not regenerated. Close it and save again."
        except Exception as e:  # never lose a save over the export
            EXPORT_WARN["msg"] = f"xlsx export failed: {e}"


REQ_HDR = re.compile(r"(requirement|qualification|ideal candidate|what you.?ll (need|bring)|what you bring|you (have|bring|are)|who you are|"
                     r"must have|minimum|basic|about you|skills|required|looking for|makes you a fit|experience)", re.I)
PREF_HDR = re.compile(r"(preferred|nice to have|bonus|plus|desired|ideal (but|if)|sets you apart|stand out|extra credit)", re.I)
RESP_HDR = re.compile(r"(responsibilit|what you.?ll (do|work on|own)|the role|in this role|day to day|you will)", re.I)


def posting_digest(pid, human=False):
    """Pull the useful parts out of a cached LinkedIn posting: facts plus requirement / preferred / responsibility bullets.
    The digest is posting text in another shape, so it follows the same rule as the text: for danger, error and unchecked
    postings with no review that still applies, only the verdict is returned (unless the app asks with human=True)."""
    d = postings.ensure(POSTINGS, pid) if pid else None   # checks the text on read (hidden text and invisible characters are gone)
    if d is None:
        return None
    if not human and postings.withheld(d):
        return {"integrity_status": (d.get("integrity") or {}).get("status", "unchecked"), "withheld": postings.WITHHELD_MESSAGE}
    out = {"integrity_status": (d.get("integrity") or {}).get("status", "unchecked"), "posted": d.get("posted", ""), "applicants": d.get("applicants", ""), "closed": d.get("closed", False),
           "criteria": d.get("criteria", {}), "requirements": [], "preferred": [], "responsibilities": []}
    bucket = None
    for raw in (d.get("description") or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        is_bullet = line.startswith(("-", "\u2022", "*")) or re.match(r"^\d+[.)]\s", line)
        text = re.sub(r"^(?:[-\u2022*]\s*|\d+[.)]\s+)", "", line).strip()
        if not is_bullet and len(line) < 90:  # looks like a section header
            bucket = ("preferred" if PREF_HDR.search(line) else "requirements" if REQ_HDR.search(line)
                      else "responsibilities" if RESP_HDR.search(line) else None)
            continue
        if bucket and is_bullet and text and len(out[bucket]) < 12:
            out[bucket].append(text[:240])
    return out


# Skills come from profile.json: "skills" is a list of [name, regex] pairs (or {"name","match"} objects) and
# "core_skills" maps a resume variant to the skill names to top up with when a posting is thin.
# Matching a job's own text against them gives the per-job skills list for pick-lists and "key skills" boxes.
def _skill_pairs():
    out = []
    for x in profile().get("skills", []):
        if isinstance(x, dict):
            name, rx = x.get("name"), x.get("match") or re.escape(x.get("name", ""))
        elif isinstance(x, (list, tuple)) and len(x) >= 2:
            name, rx = x[0], x[1]
        else:
            name, rx = str(x), re.escape(str(x))
        if name:
            out.append((name, rx))
    return out


def match_skills(a, human=False):
    """The profile's skills that this job's own text asks for, most-mentioned first."""
    d = posting_digest(a.get("posting_key") or a.get("posting_id"), human) or {}
    text = " ".join([a.get("role", ""), a.get("requirements", ""), a.get("domain", ""), a.get("match_why", ""),
                     " ".join(d.get("requirements", []) + d.get("preferred", []) + d.get("responsibilities", []))]).lower()
    hits = []
    for name, rx in _skill_pairs():
        try:
            hits.append((len(re.findall(rx, text)), name))
        except re.error:
            continue
    out = [name for n, name in sorted(hits, key=lambda h: -h[0]) if n]
    # Thin postings keep only a short requirements list: top up with the variant's core skills.
    for name in profile().get("core_skills", {}).get(a.get("variant", ""), []):
        if len(out) >= 10:
            break
        if name not in out:
            out.append(name)
    return out


KIND_LABEL = {"rejection": "Rejection", "on_hold": "On hold", "interview": "Interview", "incomplete": "Not submitted",
              "received": "Application received", "sent": "You replied", "other": "Update"}
KIND_STATUS = {"rejection": "REJECTED", "on_hold": "On hold", "interview": "Interviewing", "received": "Applied"}


def last_activity(a):
    """Newest dated event for a job: email, status change, applied, or added. Times are local ISO strings (settings timezone)."""
    ev = []
    for m in a.get("thread") or []:
        if m.get("ts"):
            ev.append((m["ts"][:16], "Email: " + KIND_LABEL.get(m.get("kind"), "Update")))
    # A status change the Gmail sweep made because of an email happened when the email arrived, not when the
    # sweep ran: skip that history entry so the email's own timestamp is what shows as the latest activity.
    emails = [(m.get("ts", "")[:16], KIND_STATUS.get(m.get("kind"))) for m in a.get("thread") or [] if m.get("ts")]
    hist = a.get("history") or []
    # a status change that was later undone (A -> B, then B -> A) is a correction, not activity
    undone = set()
    for i, h in enumerate(hist):
        if h.get("event") != "status":
            continue
        for j in range(i + 1, len(hist)):
            k = hist[j]
            if k.get("event") == "status" and k.get("from") == h.get("to") and k.get("to") == h.get("from"):
                undone.update((i, j))
                break
    for n, h in enumerate(hist):
        if n in undone:
            continue
        at = str(h.get("at", "")).replace(" ", "T")[:16]
        if not at:
            continue
        if h.get("event") == "status" and any(st == h.get("to") and ts <= at for ts, st in emails):
            continue
        lab = {"added": "Added", "applied": "Applied", "interview": "Interview booked"}.get(h.get("event"), "Status \u2192 " + str(h.get("to", "")))
        ev.append((at, lab))
    if a.get("applied_date"):
        ev.append((a["applied_date"], "Applied"))
    if a.get("discussed"):
        ev.append((a["discussed"], "Added"))
    if not ev:
        return "", ""
    # a bare date sorts before any timed event on the same day, which is what we want
    return max(ev, key=lambda e: e[0])


def load_companies():
    try:
        return json.load(open(COMPANIES, encoding="utf-8")) if os.path.exists(COMPANIES) else {}
    except Exception:
        return {}


URL_FIELDS = ("url", "apply_url", "portal_url")
MAX_BODY = 16 * 1024 * 1024  # largest request body: a 10 MB resume upload, base64-encoded, fits


def safe_url(u):
    """Keep a link only when it is an http(s) URL; anything else (javascript:, data:, file:) is dropped."""
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s]+$", u, re.I) else ""


def clean(rec):
    out = {k: str(rec.get(k, "") or "").strip() for k in FIELDS}
    for k in URL_FIELDS:
        out[k] = safe_url(out[k])
    return out


# ---------- integrity (server-owned; see docs/dev/INTEGRITY.md) ----------
# Short fields are checked on every write route. The result is a small summary on the record, `integrity`, which is
# deliberately NOT in FIELDS: PUT and POST copy only FIELDS, so a client or agent cannot set or clear it.
INTEGRITY_FIELDS = ("company", "role", "location", "comp", "notes", "match_why", "gaps", "requirements", "response", "domain", "skills")


def summarize_integrity(v, text_sha, prev):
    """{status, codes, checked_at, rules_version, reviewed_at} (+ the hash a review is tied to). A review carries over
    only when the checked text and the rules version are the same as when it was recorded."""
    keep = prev if isinstance(prev, dict) and prev.get("text_sha256") == text_sha and prev.get("rules_version") == v["rules_version"] else {}
    return {"status": v["status"], "codes": sorted({s["code"] for s in v["signals"]}), "checked_at": v["checked_at"],
            "rules_version": v["rules_version"], "reviewed_at": keep.get("reviewed_at", ""), "text_sha256": text_sha}


def apply_integrity(a):
    """Check an application's short fields, store cleaned text where something was removed, and set a["integrity"]."""
    vs, vals = [], []
    for k in INTEGRITY_FIELDS:
        val = a.get(k)
        if not isinstance(val, str) or not val:
            continue
        t, v = postings.check_value(k, val)      # never shortened; only invisible characters may be removed
        vs.append(v)
        a[k] = t
        vals.append(a[k])
    merged = integrity.merge_verdicts(vs) if vs else integrity.check_text("")[1]
    a["integrity"] = summarize_integrity(merged, postings.sha("\n".join(vals)), a.get("integrity"))
    return a


_SEV_ORDER = ("ok", "info", "warn", "danger", "error")


def job_integrity(a):
    """What the job list shows: the more severe of the job's own field check and its linked posting's check. A part that
    has a review which still applies counts as reviewed and no longer raises the status. Returns (status, source)."""
    own = a.get("integrity") if isinstance(a.get("integrity"), dict) else None
    parts = [("job", (own or {}).get("status", "unchecked"), own_reviewed(a))]
    key = a.get("posting_key") or a.get("posting_id")
    rec = postings.ensure(POSTINGS, str(key)) if key else None
    if rec is not None:
        parts.append(("posting", (rec.get("integrity") or {}).get("status", "unchecked"), postings.is_reviewed(rec)))
    best, src, best_rank = "ok", "", 0
    for name, st, reviewed in parts:
        if reviewed:
            continue
        r = _SEV_ORDER.index("error") if st == "unchecked" or st not in _SEV_ORDER else _SEV_ORDER.index(st)    # unchecked counts as error
        if r > best_rank:
            best, src, best_rank = st, name, r
    return best, src


def fields_sha(a):
    """The hash apply_integrity stores: the checked short fields as they are now."""
    return postings.sha("\n".join(a[k] for k in INTEGRITY_FIELDS if isinstance(a.get(k), str) and a[k]))


def own_reviewed(a):
    """A review of the job's own fields counts only while those fields still hash the same and the rules are the same."""
    o = a.get("integrity")
    return bool(isinstance(o, dict) and o.get("reviewed_at") and o.get("rules_version") == integrity.RULES_VERSION
                and o.get("text_sha256") == fields_sha(a))


def own_withheld(a):
    """True when the job's own fields are danger or error and no valid review applies."""
    o = a.get("integrity")
    return bool(isinstance(o, dict) and o.get("status") in ("danger", "error") and not own_reviewed(a))


def inbox_reviewed(it):
    o = it.get("integrity")
    return bool(isinstance(o, dict) and o.get("reviewed_at") and o.get("rules_version") == integrity.RULES_VERSION
                and o.get("text_sha256") == postings.sha(it.get("text", "")))


def inbox_withheld(it):
    o = it.get("integrity")
    st = o.get("status") if isinstance(o, dict) else None
    return st not in ("ok", "info", "warn") and not inbox_reviewed(it)


def inbox_public(ib, human):
    """GET /api/paste-inbox: the text of danger, error and unchecked pastes is left out unless the app asks (?view=human)."""
    if human:
        return ib
    items = []
    for it in ib.get("items", []):
        if inbox_withheld(it):
            it = {k: v for k, v in it.items() if k not in ("text", "skipped_lines")}
            it["withheld"] = postings.WITHHELD_MESSAGE
        items.append(it)
    return dict(ib, items=items)


def integrity_current(rec):
    v = rec.get("integrity")
    return (isinstance(v, dict) and v.get("rules_version") == integrity.RULES_VERSION and "status" in v
            and v.get("status") != "error")      # a failed check is tried again at the next start


def recheck_all(force):
    """Backfill: postings, applications and inbox items. Without force only what has no verdict or an older rules version."""
    res = {"postings": {}, "applications": {}, "inbox": {}}
    bump = lambda bucket, st: bucket.__setitem__(st, bucket.get(st, 0) + 1)
    for key in postings.keys(POSTINGS):
        rec = postings.ensure(POSTINGS, key, force=force)
        if rec and not force and (rec.get("integrity") or {}).get("status") == "error":
            rec = postings.ensure(POSTINGS, key, force=True)       # a failed check is tried again
        if rec:
            bump(res["postings"], (rec.get("integrity") or {}).get("status", "unchecked"))
    with LOCK:
        db = load()
        changed = False
        for a in db["applications"]:
            if force or not integrity_current(a):
                apply_integrity(a)
                changed = True
            bump(res["applications"], a["integrity"]["status"])
        if changed:
            save(db)
        ib = load_inbox()
        ichanged = False
        for it in ib.get("items", []):
            if force or not integrity_current(it):
                t, v = integrity.check_text(it.get("text", ""))
                it["integrity"] = summarize_integrity(v, postings.sha(it.get("text", "")), it.get("integrity"))
                ichanged = True
            bump(res["inbox"], it["integrity"]["status"])
        if ichanged:
            save_inbox(ib)
    return res


def recheck_one(posting=None, application=None):
    res = {}
    if posting:
        rec = postings.ensure(POSTINGS, str(posting), force=True)
        res["posting"] = (rec.get("integrity") or {}).get("status") if rec else "not cached"
    if application:
        with LOCK:
            db = load()
            a = next((x for x in db["applications"] if x["id"] == int(application)), None)
            if a is not None:
                apply_integrity(a)
                save(db)
                res["application"] = a["integrity"]["status"]
    return res


def _posting_has_verdict(key):
    try:
        with open(os.path.join(POSTINGS, key + ".json"), encoding="utf-8") as f:
            return isinstance(json.load(f).get("integrity"), dict)
    except (OSError, ValueError, AttributeError):
        return True        # unreadable files are left alone


def backfill():
    """Run once in the background at start: give every posting, job and paste a verdict (the same as `hq.py recheck`).
    Only what has no verdict or an older rules version is checked, so a second run changes nothing. The applications file
    is copied into the backups folder first when it is about to gain summaries."""
    try:
        with LOCK:
            # Items whose last check errored keep their values untouched, so retrying them needs no new backup
            # (otherwise every start with one lingering error item would use up a slot in the backup rotation).
            def needs(x):
                return not integrity_current(x) and (x.get("integrity") or {}).get("status") != "error"
            todo = any(needs(a) for a in load()["applications"]) or any(needs(i) for i in load_inbox().get("items", []))
            if todo and os.path.exists(DATA):
                os.makedirs(BACKUPS, exist_ok=True)
                shutil.copy2(DATA, os.path.join(BACKUPS, "applications-%s-pre-integrity.json" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")))
        pend = [k for k in postings.keys(POSTINGS) if not _posting_has_verdict(k)]
        if pend and not any(f.startswith("postings-pre-integrity-") for f in os.listdir(BACKUPS)):
            shutil.copytree(POSTINGS, os.path.join(BACKUPS, "postings-pre-integrity-%s" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
        r = recheck_all(False)
        print("integrity backfill: postings %s, jobs %s, pastes %s" % (r["postings"] or "none", r["applications"] or "none", r["inbox"] or "none"), flush=True)
    except Exception as e:  # never let a backfill problem stop the server
        print("integrity backfill failed: %s" % e, flush=True)


# ---------- inbox (paste anything; AI curates later) ----------

LI_RE = re.compile(r"linkedin\.com/jobs/(?:view|collections/[^?\s]*\?currentJobId=)/?(\d{6,})")
LINE_STATUS = [(r"\breject|not moving forward|other candidates", "REJECTED"), (r"\binterview", "Interviewing"),
               (r"\bscreen", "Recruiter screen"), (r"not accepting|closed|no longer", "Posting closed"),
               (r"\bapplied\b", "Applied")]


def load_inbox():
    return json.load(open(INBOX, encoding="utf-8")) if os.path.exists(INBOX) else {"next_id": 1, "items": []}


def save_inbox(ib):
    tmp = INBOX + ".tmp"
    json.dump(ib, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.replace(tmp, INBOX)


def load_prep():
    return json.load(open(PREP_SCORES, encoding="utf-8")) if os.path.exists(PREP_SCORES) else {"attempts": []}


def add_prep_attempt(att):
    with LOCK:
        st = load_prep()
        att["at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        st["attempts"].append(att)
        tmp = PREP_SCORES + ".tmp"
        json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, PREP_SCORES)
    return att


# Interview packs: per-job reading + test material in DATA_DIR/packs/<job>.json.
# Read / revisit marks live in DATA_DIR/pack_state.json so every browser shares them.


def load_pack_state():
    return json.load(open(PACK_STATE, encoding="utf-8")) if os.path.exists(PACK_STATE) else {}


def list_packs():
    out = []
    if os.path.isdir(PACKS):
        for f in sorted(os.listdir(PACKS)):
            if re.match(r"^\d+\.json$", f):
                try:
                    pk = json.load(open(os.path.join(PACKS, f), encoding="utf-8"))
                except ValueError:
                    continue
                pk["job"] = int(f[:-5])
                pk.update(kits.pack_flags(pk))
                out.append(pk)
    return {"packs": out, "state": load_pack_state()}


def set_pack_mark(job, b):
    sec, mark = str(b.get("sec", "")), b.get("mark")
    if mark not in ("read", "revisit") or not sec:
        return {"error": "need sec and mark (read|revisit)"}
    with LOCK:
        st = load_pack_state()
        j = st.setdefault(str(job), {}).setdefault(sec, {})
        if b.get("on"):
            j[mark] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        else:
            j.pop(mark, None)
        tmp = PACK_STATE + ".tmp"
        json.dump(st, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        os.replace(tmp, PACK_STATE)
    return {"ok": True, "state": st.get(str(job), {})}


def norm_line(l):
    return re.sub(r"\s+", " ", l).strip().lower()


def ingest(text):
    """Keep only lines not already in the system; create stub rows for new LinkedIn job links."""
    today = datetime.date.today().isoformat()
    cleaned, iv = integrity.check_text(text)    # hidden and invisible characters never reach the stored paste
    if iv["status"] != "error":                 # a failed check must not drop the paste: keep it, the status says error
        text = cleaned
    created, new_lines, dupes = [], [], []
    with LOCK:
        db = load()
        ib = load_inbox()
        seen = set(ib.get("seen_lines", []))
        tracked = {a.get("posting_id") for a in db["applications"] if a.get("posting_id")} | {
            m.group(1) for a in db["applications"] for m in [LI_RE.search(a.get("url", ""))] if m}
        tracked_urls = {u.split("?")[0].rstrip("/").lower() for a in db["applications"]
                        for u in (a.get("url", ""), a.get("apply_url", "")) if u}
        for line in text.splitlines():
            n = norm_line(line)
            if not n or len(n) < 4:
                continue
            ids = list(dict.fromkeys(LI_RE.findall(line)))
            urls = [u.split("?")[0].rstrip("/").lower() for u in URL_RE.findall(line)]
            if n in seen or (ids and all(i in tracked for i in ids)) or (urls and not ids and all(u in tracked_urls for u in urls)):
                dupes.append(line.strip()); continue
            new_lines.append(line.rstrip()); seen.add(n)
            for jid in ids:
                if jid in tracked:
                    continue
                status = "To apply"
                for pat, st in LINE_STATUS:
                    if re.search(pat, line, re.I):
                        status = st; break
                rest = re.sub(r"https?://\S+", "", line).strip(" -|,\t")
                a = {k: "" for k in FIELDS}
                a.update(id=db["next_id"], discussed=today, status=status, posting_id=jid, origin="manual",
                         url=f"https://www.linkedin.com/jobs/view/{jid}/",
                         company="(fetching...)" if config.feature_on("linkedin_fetch") else "(LinkedIn link)",
                         notes=("Your note: " + rest) if rest else "")
                db["next_id"] += 1
                apply_integrity(a)
                db["applications"].append(a); tracked.add(jid); created.append(a)
        if created:
            save(db)
        item = {"id": ib["next_id"], "added": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "text": "\n".join(new_lines), "new_lines": len(new_lines), "skipped": len(dupes),
                "skipped_lines": dupes[:200], "created_rows": [a["id"] for a in created],
                "status": "pending" if new_lines else "nothing new",
                "integrity": summarize_integrity(iv, postings.sha(text), None)}
        if new_lines or dupes:
            ib["next_id"] += 1
            ib["items"].insert(0, item)
        ib["seen_lines"] = sorted(seen)
        save_inbox(ib)
    if created and config.feature_on("linkedin_fetch"):
        threading.Thread(target=enrich, args=([a["id"] for a in created],), daemon=True).start()
    return item


def enrich(ids):
    """Fill company/role/location/comp from the LinkedIn posting for freshly created rows (feature linkedin_fetch only)."""
    if not config.feature_on("linkedin_fetch"):
        return
    for i in ids:
        with LOCK:
            jid = next((a["posting_id"] for a in load_ro()["applications"] if a["id"] == i), None)
        if not jid:
            continue
        try:
            p = fetch_postings.cache(jid)
        except Exception as e:
            p = None
            err = str(e)
        with LOCK:
            db = load()
            for a in db["applications"]:
                if a["id"] != i:
                    continue
                if p:
                    sal = re.sub(r"\s+", " ", p.get("salary", "").replace("Base pay range", "")).replace(".00", "").strip()
                    a.update(company=p.get("company") or "(unknown)", role=p.get("title", ""),
                             location=p.get("location", ""), comp=sal or "Not stated")
                    if safe_url(p.get("apply_url")):
                        a["apply_url"] = safe_url(p["apply_url"])
                    if p.get("closed") and a["status"] == "To apply":
                        a["status"] = "Posting closed"
                    a["variant"] = a["variant"] or suggest_variant(a["role"])
                    apply_integrity(a)
                else:
                    a["company"] = "(fetch failed)"
                    a["notes"] = (a["notes"] + "; fetch failed: " + err).strip("; ")
                    apply_integrity(a)
            save(db)
        time.sleep(1)


# ---------- email threads (filled by tracker/mail_sweep.py) ----------

def load_sweep():
    return json.load(open(SWEEP, encoding="utf-8")) if os.path.exists(SWEEP) else {"last_sweep": "", "unmatched": [], "seen": []}


SWEEP_SCRIPT = os.path.join(TRACKER, "mail_sweep.py")
SWEEP_RUN = {"running": False, "started": "", "finished": "", "ok": None, "out": ""}
SWEEP_RUN_LOCK = threading.Lock()


def sweep_ready():
    st = config.get_settings()["imap"]
    return os.path.exists(SWEEP_SCRIPT) and bool(config.imap_password()) and bool(st.get("user")) and bool(st.get("host"))


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log_run(kind, ok, out, by):
    """Persist one scheduled or manual background run (sweep / scan); kept: last 300."""
    try:
        log = json.load(open(RUN_LOG, encoding="utf-8")) if os.path.exists(RUN_LOG) else []
    except Exception:
        log = []
    log.insert(0, {"at": now_str(), "kind": kind, "by": by, "ok": ok, "out": (out or "")[-1500:]})
    tmp = RUN_LOG + ".tmp"
    json.dump(log[:300], open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, RUN_LOG)


def start_sweep(by):
    """Start the read-only IMAP sweep in the background. Returns False when one is already running."""
    with SWEEP_RUN_LOCK:
        if SWEEP_RUN["running"]:
            return False
        SWEEP_RUN.update(running=True, started=now_str(), finished="", ok=None, out="")
    threading.Thread(target=run_sweep, args=(by,), daemon=True).start()
    return True


def run_sweep(by="button"):
    """Runs tracker/mail_sweep.py; it reports back through this server's own HTTP API."""
    try:
        env = dict(os.environ, JOBHQ_URL=f"http://127.0.0.1:{PORT}", DATA_DIR=D)
        r = subprocess.run([sys.executable, SWEEP_SCRIPT, "--by", by], capture_output=True, text=True, timeout=900, env=env)
        SWEEP_RUN.update(ok=r.returncode == 0, out=(r.stdout + r.stderr)[-4000:])
    except Exception as e:
        SWEEP_RUN.update(ok=False, out=str(e))
    SWEEP_RUN.update(running=False, finished=now_str())
    log_run("sweep", SWEEP_RUN["ok"], SWEEP_RUN["out"], by)


SCAN_RUN = {"running": False, "started": "", "finished": "", "ok": None, "out": ""}


SCAN_RUN_LOCK = threading.Lock()


def start_scan(by):
    """Start the board scan in the background. Returns False when one is already running."""
    with SCAN_RUN_LOCK:
        if SCAN_RUN["running"]:
            return False
        SCAN_RUN.update(running=True, started=now_str(), finished="", ok=None, out="")
    threading.Thread(target=run_scan, args=(by,), daemon=True).start()
    return True


def run_scan(by="schedule"):
    """Runs the ATS (and, if configured, Built In) scanners; they POST new rows to this server. Call via start_scan."""
    out, ok = "", True
    env = dict(os.environ, JOBHQ_URL=f"http://127.0.0.1:{PORT}", DATA_DIR=D)
    for script in ("ats_scan.py", "builtin_scan.py"):
        try:
            r = subprocess.run([sys.executable, os.path.join(TRACKER, script)], capture_output=True, text=True, timeout=1800, env=env)
            out += f"--- {script}\n" + r.stdout + r.stderr
            ok = ok and r.returncode == 0
        except Exception as e:
            out += f"--- {script}\n{e}\n"
            ok = False
    SCAN_RUN.update(running=False, finished=now_str(), ok=ok, out=out[-4000:])
    log_run("scan", ok, out, by)


def scheduler_loop():
    """Replaces host cron: IMAP sweep every settings.imap.interval_min, ATS scan once a day at settings.scan.hour."""
    last_sweep, last_scan_day = time.time(), ""
    try:
        last_scan_day = next((r["at"][:10] for r in json.load(open(RUN_LOG, encoding="utf-8")) if r.get("kind") == "scan"), "")
    except Exception:
        pass
    time.sleep(20)
    while True:
        try:
            st = config.get_settings()
            if config.feature_on("imap_sweep") and sweep_ready():
                every = max(5, int(st["imap"].get("interval_min") or 120)) * 60
                if time.time() - last_sweep >= every:
                    last_sweep = time.time()
                    start_sweep("schedule")
            now = datetime.datetime.now()
            if (config.feature_on("ats_scan") and now.hour >= int(st.get("scan", {}).get("hour", 7))
                    and last_scan_day != now.date().isoformat()):
                last_scan_day = now.date().isoformat()
                start_scan("schedule")
        except Exception as e:
            print("scheduler:", e, flush=True)
        time.sleep(60)


def add_answers(app_id, answers):
    """Keep a record of what was typed into an application form (free-text answers, salary wording,
    role descriptions), so a later interview or follow-up can see exactly what was submitted."""
    with LOCK:
        db = load()
        a = next((x for x in db["applications"] if x["id"] == app_id), None)
        if not a:
            return None
        rec = a.setdefault("answers", [])
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        n = 0
        for x in answers:
            q, ans = str(x.get("q", "")).strip(), str(x.get("a", "")).strip()
            if not q or not ans:
                continue
            rec[:] = [r for r in rec if r.get("q") != q]  # re-recording a question replaces the old answer
            rec.append({"q": q, "a": ans, "at": x.get("at") or stamp, "by": x.get("by", "claude")})
            n += 1
        warn = save(db) if n else None
        return {"added": n, "total": len(rec), "warning": warn}


def add_messages(app_id, msgs):
    """Append messages to an application's thread, deduped by msg_id, kept in date order."""
    with LOCK:
        db = load()
        a = next((x for x in db["applications"] if x["id"] == app_id), None)
        if not a:
            return None
        th = a.setdefault("thread", [])
        have = {m.get("msg_id") for m in th}
        added = [m for m in msgs if m.get("msg_id") not in have]
        th.extend(added)
        th.sort(key=lambda m: m.get("ts", m.get("date", "")))
        warn = save(db) if added else None
        return {"added": len(added), "warning": warn}


# ---------- import parsing ----------

URL_RE = re.compile(r"https?://\S+")
DATE_RE = re.compile(r"\b(20\d\d-\d\d-\d\d|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b")
STATUS_WORDS = [
    (r"\breject", "REJECTED"), (r"\boffer\b", "Offer"), (r"\binterview", "Interviewing"),
    (r"\b(recruiter|phone)?\s*screen", "Recruiter screen"), (r"\bwithdr", "Withdrawn"),
    (r"\bskip", "Skipped"), (r"\bnot applying\b|\bnot applied\b|\bpass(ed|ing)? on\b", "Skipped"), (r"\bapplied\b", "Applied"),
]
HEADER_MAP = {
    "date": "discussed", "discussed": "discussed", "company": "company", "employer": "company",
    "role": "role", "title": "role", "position": "role", "job": "role", "location": "location",
    "comp": "comp", "salary": "comp", "pay": "comp", "variant": "variant", "resume": "variant",
    "fit": "fit", "gaps": "gaps", "status": "status", "applied": "applied_date",
    "response": "response", "url": "url", "link": "url", "notes": "notes", "note": "notes",
}


def suggest_variant(role):
    """First profile variant_rules entry ([regex, variant]) that matches the role title."""
    r = (role or "").lower()
    for pat, v in profile().get("variant_rules", []):
        try:
            if re.search(pat, r):
                return v
        except re.error:
            continue
    return ""


def norm_date(s):
    s = s.strip()
    if re.match(r"20\d\d-\d\d-\d\d$", s):
        return s
    m = re.match(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?$", s)
    if m:
        y = m.group(3) or str(datetime.date.today().year)
        if len(y) == 2:
            y = "20" + y
        try:
            return datetime.date(int(y), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            return s
    return s


def parse_free_line(line):
    rec = {"notes": "", "raw": line}
    text = line
    m = URL_RE.search(text)
    if m:
        rec["url"] = m.group(0).rstrip(").,")
        text = text.replace(m.group(0), " ")
    d = DATE_RE.search(text)
    if d:
        rec["discussed"] = norm_date(d.group(1))
        text = text.replace(d.group(0), " ")
    low = text.lower()
    for pat, st in STATUS_WORDS:
        if re.search(pat, low):
            rec["status"] = st
            text = re.sub(pat + r"\w*", " ", text, flags=re.I)
            break
    text = re.sub(r"^[\s\-*•\d.)]+", "", text)  # bullets / numbering
    text = re.sub(r"\s{2,}", " ", text).strip(" -|,:;")
    parts = [p.strip() for p in re.split(r"\s+[|–—-]\s+|\s*\|\s*|\t", text) if p.strip()]
    if len(parts) == 1 and re.search(r"\s+at\s+|\s+@\s+", parts[0], re.I):
        role, company = re.split(r"\s+at\s+|\s+@\s+", parts[0], maxsplit=1, flags=re.I)
        parts = [company, role]
    elif len(parts) == 1 and parts[0].count(",") >= 1:
        parts = [p.strip() for p in parts[0].split(",") if p.strip()]
    if parts:
        a, rest = parts[0], parts[1:]
        # whichever of the first two looks like a job title is the role
        titleish = re.compile(r"engineer|architect|manager|director|lead|head|principal|consult|product|developer|vp|cto|strategist|analyst|scientist", re.I)
        if rest and titleish.search(a) and not titleish.search(rest[0]):
            a, rest[0] = rest[0], a
        rec["company"] = a
        if rest:
            rec["role"] = rest[0]
        extra = rest[1:]
        for e in extra:
            if re.search(r"\$|\bk\b|/hr|\d{2,3},\d{3}", e, re.I) and "comp" not in rec:
                rec["comp"] = e
            elif re.search(r"remote|hybrid|on-?site|, [A-Z]{2}\b|il\b", e, re.I) and "location" not in rec:
                rec["location"] = e
            else:
                rec["notes"] = (rec["notes"] + "; " + e).strip("; ")
    if not rec.get("company") and rec.get("url"):
        host = urllib.parse.urlparse(rec["url"]).netloc
        rec["notes"] = (rec["notes"] + "; from " + host).strip("; ")
    return rec


def parse_import(text):
    lines = [l.rstrip() for l in text.splitlines()]
    lines = [l for l in lines if l.strip()]
    if not lines:
        return []
    out = []
    # tabular paste (tabs or a CSV with a recognizable header)
    delim = "\t" if sum("\t" in l for l in lines) >= max(1, len(lines) // 2) else None
    if not delim and "," in lines[0]:
        hdr = [h.strip().lower() for h in lines[0].split(",")]
        if sum(h in HEADER_MAP for h in hdr) >= 2:
            delim = ","
    if delim:
        import csv
        rows = list(csv.reader(lines, delimiter=delim))
        hdr = [h.strip().lower() for h in rows[0]]
        mapped = [HEADER_MAP.get(h) for h in hdr]
        if sum(1 for m in mapped if m) >= 2:
            for r in rows[1:]:
                rec = {"raw": delim.join(r), "notes": ""}
                for m, v in zip(mapped, r):
                    if m and v.strip():
                        rec[m] = (rec.get(m, "") + " " + v.strip()).strip() if m == "notes" else v.strip()
                out.append(rec)
        else:
            for r in rows:
                out.append(parse_free_line(" | ".join(c for c in r if c.strip())))
    else:
        for l in lines:
            out.append(parse_free_line(l))
    db = load()
    for rec in out:
        if "discussed" in rec:
            rec["discussed"] = norm_date(rec["discussed"])
        rec.setdefault("discussed", datetime.date.today().isoformat())
        rec.setdefault("status", "Applied")
        rec.setdefault("variant", suggest_variant(rec.get("role", "")))
        rec["dupe_of"] = find_dupe(db["applications"], rec)
    return out


def find_dupe(apps, rec):
    u = (rec.get("url") or "").split("?")[0].rstrip("/")
    c = (rec.get("company") or "").lower().strip()
    r = (rec.get("role") or "").lower().strip()
    for a in apps:
        au = (a.get("url") or "").split("?")[0].rstrip("/")
        if u and au and u == au:
            return a["id"]
        if c and r and a.get("company", "").lower().strip() == c and a.get("role", "").lower().strip() == r:
            return a["id"]
    return None


# ---------- listings ----------

def fmt_time(p):
    return datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M")


def resumes():
    """Resume variants from profile.json; PDFs live in DATA_DIR/resumes (served at /files/resumes/<pdf>)."""
    out = []
    for v in variants():
        pdf = os.path.join(RESUMES, v.get("pdf", ""))
        has = bool(v.get("pdf")) and os.path.isfile(pdf)
        out.append({**v, "html": "", "pdf_path": ("resumes/" + v["pdf"]) if v.get("pdf") else "", "html_path": "",
                    "pdf_abs": pdf, "pdf_updated": fmt_time(pdf) if has else None, "html_updated": None, "stale": False})
    return out


def listing(sub):
    base = os.path.join(D, sub)
    out = []
    for dp, dn, fn in os.walk(base):
        dn[:] = sorted(d for d in dn if not d.startswith("."))
        for f in sorted(fn):
            if f.startswith("."):
                continue
            p = os.path.join(dp, f)
            out.append({"path": os.path.relpath(p, D), "folder": os.path.relpath(dp, base),
                        "name": f, "size": os.path.getsize(p), "updated": fmt_time(p)})
    return out


INBOX_FILES = [os.path.join(D, "jobs_list.txt"), os.path.join(D, "inbox", "jobs_list.txt")]


def inbox():
    for p in INBOX_FILES:
        if os.path.exists(p):
            return {"path": os.path.relpath(p, D), "text": open(p, encoding="utf-8", errors="replace").read()}
    return {"path": os.path.relpath(INBOX_FILES[0], D), "text": ""}


# ---------- settings ----------

def update_settings(b):
    """POST /api/settings. Returns (body, status)."""
    app = config.get_app()
    with LOCK:
        st = config.get_settings()
        if "ack" in b:
            if b["ack"] != onboarding.CONSENT_AI:
                return {"error": "unknown ack"}, 400
            st["consents"].append({"feature": onboarding.CONSENT_AI, "text_version": str(b.get("prompt_version") or "v1")[:20],
                                   "enabled_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        if "feature" in b:
            key = b["feature"]
            spec = app.get("features", {}).get(key)
            if spec is None:
                return {"error": "unknown feature"}, 400
            on = bool(b.get("enabled"))
            if on and spec.get("consent"):
                if b.get("consent_version") != spec.get("consent_version"):
                    return {"error": "consent required"}, 400
                st["consents"].append({"feature": key, "text_version": spec["consent_version"],
                                       "enabled_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            st["features"].setdefault(key, {})["enabled"] = on
        if "tour_seen_version" in b:
            try:
                st["tour_seen_version"] = int(b["tour_seen_version"])
            except (TypeError, ValueError):
                return {"error": "bad tour_seen_version"}, 400
        s = b.get("settings")
        if isinstance(s, dict):
            if "user_name" in s:
                st["user_name"] = str(s["user_name"] or "").strip()[:120]
            if "salary_floor" in s:
                try:
                    st["salary_floor"] = max(0, int(float(s["salary_floor"] or 0)))
                except (TypeError, ValueError):
                    pass
            if "timezone" in s:
                st["timezone"] = str(s["timezone"] or "UTC").strip()[:64]
            im = s.get("imap")
            if isinstance(im, dict):
                try:
                    for k in ("host", "user", "folder"):
                        if k in im:
                            st["imap"][k] = str(im[k] or "").strip()[:200]
                    for k, lo in (("port", 1), ("interval_min", 5)):
                        if k in im:
                            st["imap"][k] = max(lo, int(im[k]))
                except (TypeError, ValueError):
                    return {"error": "bad imap value"}, 400
            sc = s.get("scan")
            if isinstance(sc, dict) and "hour" in sc:
                try:
                    st["scan"]["hour"] = min(23, max(0, int(sc["hour"])))
                except (TypeError, ValueError):
                    return {"error": "bad scan hour"}, 400
        config.save_settings(st)
    _apply_timezone()
    return config.public_config(), 200


# ---------- http ----------

STATE_CACHE = {}


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        pass

    def send_bytes(self, b, ctype, code=200, cache="no-cache", download_name=None):
        """gzip when the client accepts it, and answer 304 when the ETag still matches."""
        etag = '"' + hashlib.md5(b).hexdigest() + '"'
        if code == 200 and self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache)
            self.end_headers()
            return
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "") and len(b) > 1024 and not ctype.startswith(("image/", "application/pdf", "application/zip"))
        if gz:
            b = gzip.compress(b, 5)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", cache)
        self.send_header("ETag", etag)
        if gz:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(b)

    def send_prepared(self, c):
        """Serve a cached JSON body (raw + gzip + ETag built once per data change)."""
        if self.headers.get("If-None-Match") == c["etag"]:
            self.send_response(304)
            self.send_header("ETag", c["etag"])
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "")
        b = c["gz"] if gz else c["raw"]
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", c["etag"])
        if gz:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.end_headers()
        self.wfile.write(b)

    def send_json(self, obj, code=200):
        self.send_bytes(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(),
                        "application/json; charset=utf-8", code)

    def end_headers(self):
        # every response: no MIME sniffing, no framing, no plugins, no referrer to outside sites
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def body_too_big(self):
        """True (and a 413 sent) when the declared body is over MAX_BODY or malformed."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if 0 <= n <= MAX_BODY:
            return False
        self.close_connection = True
        self.send_json({"error": f"request body too large (max {MAX_BODY // (1024 * 1024)} MB)" if n > 0 else "bad Content-Length"}, 413 if n > 0 else 400)
        return True

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(min(n, MAX_BODY)) or b"{}")

    def send_file(self, path, download=False):
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".md"):
            ctype = "text/plain"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            b = f.read()
        self.send_bytes(b, ctype, cache="no-cache", download_name=os.path.basename(path) if download else None)

    def do_GET(self):
        if not self.host_ok():
            return self.send_json({"error": "unknown host; add it to HQ_ALLOWED_HOSTS"}, 403)
        u = urllib.parse.urlparse(self.path)
        p = u.path
        r = self.onboarding("GET", p, u.query)
        if r:
            return self.send_json(*r)
        if p in ("/", "/index.html"):
            return self.send_file(os.path.join(APP, "index.html"))
        if p.startswith("/fonts/"):
            f = fonts.file_for(p)
            if f:
                return self.send_file(f)
            if p == "/fonts/fonts.css":  # not installed: the UI falls back to system fonts
                return self.send_bytes(b"", "text/css; charset=utf-8", cache="no-cache")
            return self.send_json({"error": "not found"}, 404)
        if p == "/api/fonts":
            return self.send_json(fonts.status())
        m = re.match(r"^/brand/([a-z0-9-]+\.svg)$", p)
        if m and os.path.isfile(os.path.join(APP, "brand", m.group(1))):
            return self.send_file(os.path.join(APP, "brand", m.group(1)))
        if p == "/prep.js":
            return self.send_file(os.path.join(APP, "prep.js"))
        if p in ("/prep.json", "/glossary.json", "/powerread.json", "/about.json") or p.startswith("/content/"):
            # content JSON lives in app/content/; ETag lets the browser reuse its copy (304) until the file changes
            name = os.path.basename(p)
            f = content_file(name)
            if not name.endswith(".json") or not os.path.isfile(f):
                return self.send_json({"error": "not found"}, 404)
            return self.send_file(f)
        if p == "/api/config":
            return self.send_json(config.public_config())
        if p == "/api/profile":
            if not config.feature_on("autofill"):
                return self.send_json({"error": "feature disabled: autofill"}, 403)
            pr = config.get_profile()
            return self.send_json({k: pr.get(k, "" if k != "facts" else {}) for k in
                                   ("name", "email", "phone", "location", "linkedin", "facts")})
        if p == "/api/backup":
            return self.send_backup()
        if p == "/api/prep/attempts":
            return self.send_json(load_prep())
        if p == "/api/packs":
            return self.send_json(list_packs())
        if p == "/api/prep":
            # Prep tab: question bank plus every scored attempt (shared by the Mac and Windows browsers)
            bank = json.load(open(content_file("prep.json"), encoding="utf-8"))
            gf = content_file("glossary.json")
            gloss = json.load(open(gf, encoding="utf-8")) if os.path.exists(gf) else []
            bank = dict(bank, tracks=list(bank.get("tracks", [])) + coaching.built_tracks())  # built coaching items ride along as tracks
            return self.send_json({**bank, "glossary": gloss, **load_prep()})
        if p == "/api/state":
            key = (_data_key(), os.path.getmtime(COMPANIES) if os.path.exists(COMPANIES) else 0,
                   os.path.getmtime(config.PROFILE_FILE) if os.path.exists(config.PROFILE_FILE) else 0, int(time.time() // 60),
                   os.path.getmtime(POSTINGS) if os.path.exists(POSTINGS) else 0)
            if STATE_CACHE.get("key") == key:
                return self.send_prepared(STATE_CACHE)
            db = load_ro()
            slim = []
            for a in db["applications"]:
                x = {k: v for k, v in a.items() if k not in ("thread", "history", "answers")}
                x["answers_n"] = len(a.get("answers") or [])
                x["integrity_status"], x["integrity_source"] = job_integrity(a)
                th = a.get("thread") or []
                last = max((m for m in th if m.get("ts")), key=lambda m: m["ts"], default=None)
                x["thread_n"] = len(th)
                if last:
                    x["thread_last"] = {"kind": last.get("kind"), "date": last.get("date"), "ts": last.get("ts")}
                x["last_activity"], x["last_activity_label"] = last_activity(a)
                slim.append(x)
            body = json.dumps({"applications": slim, "resumes": resumes(), "companies": load_companies(),
                               "docs": listing("docs"), "archive": listing("archive"),
                               "inbox_path": inbox()["path"]}, ensure_ascii=False, separators=(",", ":")).encode()
            STATE_CACHE.update(key=key, raw=body, gz=gzip.compress(body, 5),
                               etag='"' + hashlib.md5(body).hexdigest() + '"')
            return self.send_prepared(STATE_CACHE)
        if p == "/api/stats":
            # Per-job outcome dates for the Stats tab: when the first reply, rejection and interview happened.
            out = []
            for a in load_ro()["applications"]:
                th = sorted((m for m in a.get("thread") or [] if m.get("ts")), key=lambda m: m["ts"])
                first = lambda kinds: next((m["ts"][:10] for m in th if m.get("kind") in kinds), "")
                hist_to = lambda st: next((str(h.get("at", ""))[:10] for h in a.get("history") or []
                                           if h.get("event") == "status" and h.get("to") == st), "")
                out.append({"id": a["id"], "replied": first({"rejection", "interview", "on_hold"}),
                            "rejected": first({"rejection"}) or hist_to("REJECTED"),
                            "interview": first({"interview"}) or hist_to("Interviewing") or hist_to("Recruiter screen"),
                            "domain": a.get("domain", ""), "origin": a.get("origin", ""), "apply_url": a.get("apply_url", "")})
            return self.send_json({"stats": out})
        m = re.match(r"^/api/applications/(\d+)$", p)
        if m:
            a = next((x for x in load_ro()["applications"] if x["id"] == int(m.group(1))), None)
            if a:
                a = dict(a)
                human = urllib.parse.parse_qs(u.query).get("view") == ["human"]    # the app only; a convention, see /api/posting
                a["posting_digest"] = posting_digest(a.get("posting_key") or a.get("posting_id"), human)
                a["skills_auto"] = match_skills(a, human)
            return self.send_json(a or {"error": "not found"}, 200 if a else 404)
        m = re.match(r"^/api/posting/((?:bi-|in-)?[0-9a-f]+)$", p)
        if m:
            rec = postings.ensure(POSTINGS, m.group(1))
            if rec is None:
                return self.send_json({"error": "not cached"}, 404)
            # The verdict is always returned. For danger, error and unchecked text with no review that still applies,
            # the text is withheld unless the app asks with ?view=human. That is a convention agents are told not to
            # use, not a security boundary: Jobs HQ has no login.
            human = urllib.parse.parse_qs(u.query).get("view") == ["human"]
            return self.send_json(postings.public(rec, human))
        if p == "/api/inbox":
            return self.send_json(inbox())
        if p == "/api/sweep/run":
            return self.send_json({**SWEEP_RUN, "ready": sweep_ready() and config.feature_on("imap_sweep")})
        if p == "/api/scan/run":
            return self.send_json({**SCAN_RUN, "enabled": config.feature_on("ats_scan")})
        if p == "/api/sweep":
            st = load_sweep()
            # ids already filed on any row: /api/state strips threads, so the sweep dedupes from this
            st["known_ids"] = sorted({m.get("msg_id") for a in load_ro()["applications"] for m in a.get("thread") or [] if m.get("msg_id")})
            return self.send_json(st)
        if p == "/api/system":
            try:
                runs = json.load(open(RUN_LOG, encoding="utf-8")) if os.path.exists(RUN_LOG) else []
            except Exception:
                runs = []
            st = config.get_settings()
            return self.send_json({"drop": {"enabled": False}, "cloud_runs": [], "pulls": [], "runs": runs[:100],
                                   "sweeps": (load_sweep().get("log") or [])[:30],
                                   "scan": {k: v for k, v in SCAN_RUN.items() if k != "out"},
                                   "scans": [{"ran_at": r.get("at"), "ok": r.get("ok"), "summary": (r.get("out") or "").strip().splitlines()[-1:][0] if (r.get("out") or "").strip() else ""}
                                             for r in runs if r.get("kind") == "scan"][:30],
                                   "scheduler": {"running": SCAN_RUN.get("running"), "last_run": next((r.get("at") for r in runs if r.get("kind") == "scan"), "")},
                                   "schedule": {"sweep": ("every %d minutes" % st["imap"].get("interval_min", 120))
                                                if config.feature_on("imap_sweep") and sweep_ready() else "off",
                                                "scan": ("daily at %02d:00 (%s)" % (st.get("scan", {}).get("hour", 7), st.get("timezone", "UTC")))
                                                if config.feature_on("ats_scan") else "off"}})
        if p == "/api/paste-inbox":
            return self.send_json(inbox_public(load_inbox(), urllib.parse.parse_qs(u.query).get("view") == ["human"]))
        if p == "/api/review":
            return self.send_json(review_list())
        m = re.match(r"^/api/review/([\w.-]+)$", p)
        if m:
            f = review_path(m.group(1))
            return self.send_json(json.load(open(f, encoding="utf-8")) if f else {"error": "not found"}, 200 if f else 404)
        if p.startswith("/files/"):
            rel = urllib.parse.unquote(p[len("/files/"):])
            full = os.path.realpath(os.path.join(D, rel))
            top = rel.split("/")[0]
            if ("\\" in rel or top not in ("resumes", "docs", "archive", "exports") or "/." in rel
                    or not full.startswith(os.path.realpath(os.path.join(D, top)) + os.sep) or not os.path.isfile(full)):
                return self.send_json({"error": "not found"}, 404)
            q = urllib.parse.parse_qs(u.query)
            return self.send_file(full, download="download" in q)
        self.send_json({"error": "not found"}, 404)

    def send_backup(self):
        """Zip of DATA_DIR without secrets/, fonts/, .backups/ or *.tmp, streamed with a download name."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for root, dirs, files in os.walk(D):
                if root == D:
                    dirs[:] = [d for d in dirs if d not in ("secrets", "fonts", ".backups")]
                for f in sorted(files):
                    full = os.path.join(root, f)
                    if f.endswith(".tmp") or os.path.islink(full):
                        continue
                    try:
                        z.write(full, os.path.relpath(full, D))
                    except OSError:
                        pass
        name = "%s-backup-%s.zip" % ((config.get_app().get("short_name") or "HQ").replace(" ", "_"), datetime.date.today().isoformat())
        self.send_bytes(buf.getvalue(), "application/zip", download_name=name)

    def onboarding(self, method, path, query):
        """Onboarding, prep kit and coaching routes: (obj, status) or None. Guards already ran in the callers."""
        try:
            for mod in (onboarding, kits, coaching):
                r = mod.route(sys.modules[__name__], method, path, query, self.body)
                if r:
                    return r
            return None
        except json.JSONDecodeError:
            return {"error": "invalid JSON body"}, 400

    def host_ok(self):
        """DNS-rebinding guard: only answer to a local Host name, unless HQ_ALLOWED_HOSTS lists more."""
        h = (self.headers.get("Host") or "").lower()
        name = h.rsplit(":", 1)[0] if not h.startswith("[") else h.split("]")[0] + "]"
        extra = {x.strip().lower() for x in os.environ.get("HQ_ALLOWED_HOSTS", "").split(",") if x.strip()}
        return name in {"127.0.0.1", "localhost", "[::1]"} | extra

    def origin_ok(self):
        """CSRF guard for state-changing requests: no Origin header, or its host is this request's Host."""
        if not self.host_ok():
            return False
        o = self.headers.get("Origin")
        if not o:
            return True
        return urllib.parse.urlparse(o).netloc.lower() == (self.headers.get("Host") or "").lower() and o != "null"

    def reject_origin(self):
        self.send_json({"error": "cross-site request refused"}, 403)

    def do_POST(self):
        if not self.origin_ok():
            return self.reject_origin()
        if self.body_too_big():
            return
        p = urllib.parse.urlparse(self.path).path
        r = self.onboarding("POST", p, "")
        if r:
            return self.send_json(*r)
        if p == "/api/fonts/download":
            try:
                return self.send_json(fonts.download())
            except Exception as e:  # network or format problems: report, keep system fonts
                return self.send_json({"error": "font download failed: %s" % e}, 502)
        if p == "/api/settings":
            r, code = update_settings(self.body())
            return self.send_json(r, code)
        m = re.match(r"^/api/posting/(\d+)/fetch$", p)
        if m:
            if not config.feature_on("linkedin_fetch"):
                return self.send_json({"error": "feature disabled: linkedin_fetch"}, 403)
            try:
                return self.send_json(postings.public(fetch_postings.cache(m.group(1))))
            except Exception as e:
                return self.send_json({"error": str(e)}, 502)
        m = re.match(r"^/api/(posting/((?:bi-|in-)?[0-9a-f]+)|applications/(\d+)|paste-inbox/(\d+))/review$", p)
        if m:
            return self.review(m)
        if p == "/api/integrity/check":
            b = self.body()
            if not isinstance(b, dict) or not isinstance(b.get("html", b.get("text")), str):
                return self.send_json({"error": "send {\"text\": ...} or {\"html\": ...}"}, 400)
            t, v = integrity.check_html(b["html"]) if isinstance(b.get("html"), str) else integrity.check_text(b["text"])
            if not b.get("samples"):       # samples are for the person: agents get them only by asking (hq.py check --show-samples)
                v = postings.strip_samples(v)
            return self.send_json({"integrity": v, "cleaned_chars": len(t)})
        if p == "/api/integrity/recheck":
            b = self.body()
            b = b if isinstance(b, dict) else {}
            if b.get("posting") or b.get("application"):      # "Check again" in the app: just this posting and/or this job
                return self.send_json(recheck_one(b.get("posting"), b.get("application")))
            return self.send_json(recheck_all(bool(b.get("all"))))
        if p == "/api/prep/attempt":
            return self.send_json(add_prep_attempt(self.body()))
        m = re.match(r"^/api/packs/(\d+)/mark$", p)
        if m:
            return self.send_json(set_pack_mark(int(m.group(1)), self.body()))
        if p == "/api/applications":
            recs = self.body()
            recs = recs if isinstance(recs, list) else [recs]
            with LOCK:
                db = load()
                added = []
                for r in recs:
                    a = clean(r)
                    a["id"] = db["next_id"]
                    db["next_id"] += 1
                    apply_integrity(a)
                    db["applications"].append(a)
                    added.append(a)
                warn = save(db)
            return self.send_json({"added": added, "warning": warn})
        m = re.match(r"^/api/review/([\w.-]+)/(import|skip|reset)$", p)
        if m:
            bd = self.body()
            r = review_act(m.group(1), set(map(str, bd.get("keys", []))), m.group(2), (bd.get("reason") or "").strip())
            return self.send_json(r or {"error": "not found"}, 200 if r else 404)
        if p == "/api/paste-inbox":
            t = (self.body().get("text") or "").strip()
            if not t:
                return self.send_json({"error": "empty"}, 400)
            return self.send_json(ingest(t))
        if p in ("/api/paste-inbox/run", "/api/paste-inbox/run/clear", "/api/watcher/heartbeat"):
            with LOCK:
                ib = load_inbox()
                now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                if p.endswith("/run"):
                    ib["run_requested_at"] = now
                elif p.endswith("/clear"):
                    ib["run_requested_at"] = ""
                else:
                    ib["watcher_seen"] = now
                    ib["watcher_state"] = (self.body() or {}).get("state", "idle")
                save_inbox(ib)
            return self.send_json({k: ib.get(k, "") for k in ("run_requested_at", "watcher_seen", "watcher_state")})
        m = re.match(r"^/api/paste-inbox/(\d+)/(done|pending|processing)$", p)
        if m:
            with LOCK:
                ib = load_inbox()
                for it in ib["items"]:
                    if it["id"] == int(m.group(1)):
                        it["status"] = m.group(2)
                        it["curated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M") if m.group(2) == "done" else ""
                save_inbox(ib)
            return self.send_json({"ok": True})
        m = re.match(r"^/api/applications/(\d+)/answers$", p)
        if m:
            b = self.body()
            # Accept {"answers":[{q,a},...]}, a bare list, or a single {q,a} object.
            answers = b if isinstance(b, list) else b.get("answers") or ([b] if b.get("q") else [])
            r = add_answers(int(m.group(1)), answers)
            return self.send_json(r or {"error": "not found"}, 200 if r else 404)
        m = re.match(r"^/api/applications/(\d+)/messages$", p)
        if m:
            r = add_messages(int(m.group(1)), self.body().get("messages", []))
            return self.send_json(r or {"error": "not found"}, 200 if r else 404)
        m = re.match(r"^/api/applications/(\d+)/messages/remove$", p)
        if m:
            ids = set(self.body().get("msg_ids", []))
            with LOCK:
                db = load()
                for a in db["applications"]:
                    if a["id"] == int(m.group(1)):
                        a["thread"] = [x for x in a.get("thread", []) if x.get("msg_id") not in ids]
                warn = save(db)
            return self.send_json({"ok": True, "warning": warn})
        if p == "/api/companies":
            upd = self.body()
            with LOCK:
                co = load_companies()
                co.update({k: v for k, v in upd.items() if isinstance(v, dict)})
                tmp = COMPANIES + ".tmp"
                json.dump(co, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
                os.replace(tmp, COMPANIES)
            return self.send_json({"ok": True, "count": len(co)})
        if p == "/api/scan/run":
            if not config.feature_on("ats_scan"):
                return self.send_json({"error": "feature disabled: ats_scan"}, 403)
            start_scan("button")
            return self.send_json({**SCAN_RUN, "enabled": True})
        if p == "/api/sweep/run":
            if not config.feature_on("imap_sweep"):
                return self.send_json({"error": "feature disabled: imap_sweep"}, 403)
            if not sweep_ready():
                return self.send_json({"error": "Set the IMAP host and user in settings, and an IMAP password (env IMAP_PASSWORD or data/secrets/imap_password)"}, 400)
            start_sweep("button")
            return self.send_json({**SWEEP_RUN, "ready": True})
        if p == "/api/sweep":
            b = self.body()
            with LOCK:
                st = load_sweep()
                for k in ("last_sweep", "seen", "log"):
                    if k in b:
                        st[k] = b[k]
                if "unmatched" in b:
                    ids = {u.get("msg_id") for u in st["unmatched"]}
                    st["unmatched"] += [u for u in b["unmatched"] if u.get("msg_id") not in ids]
                if "resolve_unmatched" in b:
                    st["unmatched"] = [u for u in st["unmatched"] if u.get("msg_id") not in set(b["resolve_unmatched"])]
                tmp = SWEEP + ".tmp"
                json.dump(st, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
                os.replace(tmp, SWEEP)
            return self.send_json({"ok": True})
        if p == "/api/import/parse":
            return self.send_json({"rows": parse_import(self.body().get("text", ""))})
        if p == "/api/suggest":
            return self.send_json({"variant": suggest_variant(self.body().get("role", ""))})
        self.send_json({"error": "not found"}, 404)

    def review(self, m):
        """Record that the person read a flagged posting, job or paste. Tied to the checked text's hash and the rules
        version, so a later change to the text or the rules ends the review. Refused without an Origin header:
        browsers always send one on POST, while curl and scripts send none by default. This is a convention that
        keeps an agent from clicking "allow" for the user by accident; it is not real security, since the app has no login."""
        if not self.headers.get("Origin"):
            return self.send_json({"error": "a review can only be recorded from the app in a browser (no Origin header)"}, 403)
        now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        if m.group(2):
            rec = postings.review(POSTINGS, m.group(2))
            return self.send_json(postings.public(rec, True) if rec else {"error": "not cached"}, 200 if rec else 404)
        with LOCK:
            if m.group(3):
                db = load()
                a = next((x for x in db["applications"] if x["id"] == int(m.group(3))), None)
                if a is None:
                    return self.send_json({"error": "not found"}, 404)
                if not integrity_current(a):
                    apply_integrity(a)
                a["integrity"]["reviewed_at"] = now
                save(db)
                return self.send_json({"integrity": a["integrity"]})
            ib = load_inbox()
            it = next((x for x in ib.get("items", []) if x["id"] == int(m.group(4))), None)
            if it is None:
                return self.send_json({"error": "not found"}, 404)
            if not integrity_current(it):
                t, v = integrity.check_text(it.get("text", ""))
                it["integrity"] = summarize_integrity(v, postings.sha(it.get("text", "")), it.get("integrity"))
            it["integrity"]["reviewed_at"] = now
            save_inbox(ib)
            return self.send_json({"integrity": it["integrity"]})

    def do_PUT(self):
        if not self.origin_ok():
            return self.reject_origin()
        if self.body_too_big():
            return
        r = self.onboarding("PUT", urllib.parse.urlparse(self.path).path, "")
        if r:
            return self.send_json(*r)
        m = re.match(r"^/api/posting/((?:bi-|in-)?[0-9a-f]+)$", urllib.parse.urlparse(self.path).path)
        if m:
            b = self.body()
            if not isinstance(b, dict):
                return self.send_json({"error": "body must be a JSON object"}, 400)
            return self.send_json(postings.public(postings.put(POSTINGS, m.group(1), b)))
        m = re.match(r"^/api/applications/(\d+)$", urllib.parse.urlparse(self.path).path)
        if not m:
            return self.send_json({"error": "not found"}, 404)
        i = int(m.group(1))
        upd = self.body()
        with LOCK:
            db = load()
            for a in db["applications"]:
                if a["id"] == i:
                    for k in FIELDS:
                        if k in upd:
                            a[k] = safe_url(upd[k]) if k in URL_FIELDS else str(upd[k] or "").strip()
                    if isinstance(upd.get("interviews"), list):  # edits from the Interviews tab (notes, removing a wrong entry)
                        def _people(v):  # {name: linkedin url} saved per round from the job panel
                            if not isinstance(v, dict):
                                return {}
                            return {str(k).strip()[:80]: str(u).strip()[:300] for k, u in v.items()
                                    if str(k).strip() and re.match(r"^https://([a-z]+\.)?linkedin\.com/", str(u).strip())}
                        a["interviews"] = [dict({"at": str(x.get("at") or "").strip(), "with": str(x.get("with") or "").strip(),
                                            "notes": str(x.get("notes") or "").strip()}, **({"people": _people(x.get("people"))} if _people(x.get("people")) else {}))
                                           for x in upd["interviews"] if isinstance(x, dict) and x.get("at")]
                    apply_integrity(a)
                    warn = save(db)
                    return self.send_json({"app": a, "warning": warn})
        self.send_json({"error": "not found"}, 404)

    def do_DELETE(self):
        if not self.origin_ok():
            return self.reject_origin()
        r = self.onboarding("DELETE", urllib.parse.urlparse(self.path).path, "")
        if r:
            return self.send_json(*r)
        if urllib.parse.urlparse(self.path).path == "/api/fonts":
            return self.send_json(fonts.remove())
        m = re.match(r"^/api/applications/(\d+)$", urllib.parse.urlparse(self.path).path)
        if not m:
            return self.send_json({"error": "not found"}, 404)
        i = int(m.group(1))
        with LOCK:
            db = load()
            before = len(db["applications"])
            db["applications"] = [a for a in db["applications"] if a["id"] != i]
            if len(db["applications"]) == before:
                return self.send_json({"error": "not found"}, 404)
            warn = save(db)
        self.send_json({"deleted": i, "warning": warn})


if __name__ == "__main__":
    threading.Thread(target=export_loop, daemon=True).start()
    threading.Thread(target=scheduler_loop, daemon=True).start()
    threading.Thread(target=backfill, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    print(f"{config.get_app().get('name', 'Jobs HQ')} on http://{HOST}:{PORT}  (data: {D})")
    srv.serve_forever()
