"""Sweep an IMAP mailbox for job-application mail and file it into the tracker.

Read-only by construction: the mailbox is opened with EXAMINE, bodies are fetched with BODY.PEEK, and every
IMAP command that could delete, move, flag, draft or send is refused before it reaches the server.

Settings (host, port, user, folder) come from DATA_DIR/settings.json (Settings in the app); the password from
env IMAP_PASSWORD or DATA_DIR/secrets/imap_password. Noise filters come from profile.json "sweep_noise".
The server runs this on a schedule and from the "Sweep now" button; it can also be run by hand:

    python3 tracker/mail_sweep.py                  # incremental (since last sweep, minus 2 days)
    python3 tracker/mail_sweep.py --since 2026/08/25
    python3 tracker/mail_sweep.py --dry-run        # print what would happen, change nothing

Each message is matched to a tracker row by company (and role / job number when a company has several rows),
appended to that row's conversation thread, and used to advance its status. Anything it cannot place is parked
in the sweep's "unmatched" list. The tracker is updated through its local HTTP API (JOBHQ_URL).
"""
import datetime, email, email.header, email.utils, hashlib, html, imaplib, json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
import config  # noqa: E402

API = os.environ.get("JOBHQ_URL", "http://127.0.0.1:8765")
CFG = config.get_settings()["imap"]
ME = (CFG.get("user") or "").lower()
IS_GMAIL = bool(re.search(r"(^|\.)(gmail|googlemail)\.com$", CFG.get("host") or "", re.I))
LINK = f"https://mail.google.com/mail/u/?authuser={ME}#all/" if IS_GMAIL else ""
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _rx(patterns):
    pats = [p for p in patterns if p]
    return re.compile("|".join(pats), re.I) if pats else re.compile(r"(?!x)x")  # empty list: matches nothing


_PROFILE = config.get_profile()
# senders/subjects that are never job correspondence (profile.json sweep_noise), and optional recruiting-themed spam
NOISE = _rx(_PROFILE.get("sweep_noise", []))
SCAM = _rx(_PROFILE.get("sweep_scam", []))
JOBISH = re.compile(r"applica|applying|applied|candida|interview|recruit|talent|hiring|careers|position|"
                    r"opportunit|next step|offer|workday|greenhouse|lever\.co|ashby|icims|smartrecruiters|"
                    r"jobvite|taleo|successfactors|indeed apply|your interest", re.I)

KINDS = [  # (kind, pattern) checked in order on subject + body
    ("rejection", r"not (to )?(move|moving) (you )?forward|decided to (pursue|move forward with) other|"
                  r"move forward with other candidate|not (to )?proceed with your application|regret to inform|"
                  r"unable to move forward|will not be moving forward|other candidates whose|"
                  r"not be (moving|progressing)|position has been filled|has been filled by|(won.t|will not|not) be proceeding with your application|not (to )?proceed with your candidacy|may not be an ideal fit|(recently|have|has) (been )?filled (the|this)|found a candidate who|group of (individuals|candidates|applicants) (was|were|has been|have been) selected to advance|no longer under consideration|"
                  r"qualifications are not a match|another candidate (are|is) a better match"),
    ("on_hold", r"\bon hold\b|paus(e|ed|ing) (our )?hiring"),
    ("interview", r"schedule (a|an|your)? ?(\d+.minute )?(call|interview|time|conversation|video)|interview (invite|reminder|details|confirmation)|"
                  r"video interview|phone screen|availability|calendar invite|confirmed for a|next round|"
                  r"would like to (speak|chat|talk|connect)"),
    ("incomplete", r"didn.?t submit|complete and submit|started an application|finish your application"),
    ("received", r"received your application|indeed application:|thank you for (applying|your application|submitting)|"
                 r"application (received|confirmation|was sent)|thanks for applying|we have received"),
]
RANK = {"To apply": 1, "Review later": 1, "Skipped": 1, "Not applied": 1, "Posting closed": 1, "Advised skip": 1, "Applied": 2,
        "Recruiter screen": 3, "Interviewing": 4, "On hold": 4, "Offer": 6, "REJECTED": 9, "Withdrawn": 9}
STOP = {"inc", "llc", "ltd", "corp", "corporation", "company", "co", "the", "an", "a", "of", "and", "pc", "pbc",
        "technologies", "technology", "group", "solutions", "systems", "services", "international", "labs",
        "data", "global", "ibm", "law", "offices", "real", "estate", "advisor", "distributors", "bank",
        "credit", "support", "health", "software", "digital", "financial", "capital", "first", "united", "american",
        "national", "general", "union", "code", "johnson", "works", "search", "group", "partners", "consulting", "jet", "douglas",
        # ordinary words that start company names (Lead Bank, Array, Seeds...): too common to match on alone
        "lead", "array", "seeds", "open", "smart", "home", "cloud", "next", "true", "clear", "blue", "bright",
        "north", "green", "square", "state", "prime", "core", "pure", "signal", "pilot", "scale", "summit",
        "insight", "health", "point", "bridge", "light", "path", "rise", "level", "spring", "upside", "exponential",
        "principal", "senior", "staff", "lead", "head", "chief", "director", "manager",
        # everyday words that are also company names (HERE Technologies matched a newsletter)
        "here", "view", "market", "news", "daily", "brief", "alert", "anchor", "asset", "world", "today", "people", "futurist", "single",
        # common surnames that are also the first word of a company
        "mayer", "brown", "smith", "jones", "miller", "davis", "wilson", "moore", "taylor", "anderson", "thomas", "jackson", "white", "harris", "martin"}


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def norm(s):
    return " " + re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip() + " "


def company_keys(name):
    base = re.sub(r"\(.*?\)|\|.*$|,.*$", "", name or "").strip()
    keys = {norm(base).strip()}
    for paren in re.findall(r"\(([^)]*)\)", name or ""):
        if re.fullmatch(r"[A-Z]{3,6}", paren.strip()):
            keys.add(paren.strip().lower())
    if re.fullmatch(r"[A-Z]{2,3}", base):
        keys.add(base.lower())
    first = (norm(base).split() or [""])[0]
    if first not in STOP and len(first) >= 4:
        keys.add(first)
    if norm(base).strip() in ("u s", "us"):
        keys.add("usbank")
    if "u s bank" in norm(name):
        keys |= {"usbank", "us bank", "u s bank", "elavon"}
    return {k for k in keys if k and (len(k) >= 3 or re.fullmatch(r"[A-Z]{2,3}", base))}


def role_key(role):
    return norm(re.sub(r"\(.*?\)", "", role or "")).strip()


# "If your qualifications meet our needs, someone will reach out to schedule a conversation" is an
# acknowledgement, not an invite: a conditional promise of contact does not count as an interview.
IF_CONTACT = re.compile(r"\bif (your|you|we|there|after|our|the)\b[^.]{0,120}\b(reach out|contact|be in touch|schedule|follow up)", re.I)


def classify(text):
    for kind, pat in KINDS:
        if re.search(pat, text, re.I):
            if kind == "interview" and IF_CONTACT.search(text) and re.search(dict(KINDS)["received"], text, re.I):
                return "received"
            return kind
    return "other"


def clean_body(b):
    b = re.split(r"\n\s*On .{5,120}wrote:\s*\n|\n-{3,}\s*Original Message|\nFrom: .+\nSent: ", b or "")[0]
    b = re.sub(r"[ \t ]+", " ", b)
    b = re.sub(r"\n\s*\n\s*\n+", "\n\n", b).strip()
    return b[:3000]


def parse_date(s):
    for fmt in ("%a, %b %d, %Y, %I:%M %p", "%b %d, %Y, %I:%M %p", "%a, %b %d, %Y at %I:%M %p"):
        try:
            return datetime.datetime.strptime(s.replace(" ", " ").strip(), fmt)
        except Exception:
            pass
    return None



# ---- IMAP (read-only) ----
IMAP = None
GMAIL_EXT = False
THREAD_UIDS = {}


class ReadOnlyMixin:
    """Hard guarantee that the sweep only ever reads mail: the mailbox is opened with EXAMINE (read-only),
    bodies are fetched with BODY.PEEK (does not mark as read), and every command that could delete, move,
    flag, draft or send is refused before it reaches the server."""
    ALLOWED = {"CAPABILITY", "LOGIN", "EXAMINE", "SEARCH", "FETCH", "UID", "LOGOUT", "NOOP", "STARTTLS"}

    def _simple_command(self, name, *args):
        name = name.upper()
        if name not in self.ALLOWED:
            raise PermissionError(f"read-only sweep: IMAP {name} is not allowed")
        if name == "UID":
            sub = str(args[0]).upper()
            if sub not in ("SEARCH", "FETCH"):
                raise PermissionError(f"read-only sweep: UID {sub} is not allowed")
            if sub == "FETCH" and re.search(r"BODY\[|RFC822(?!\.SIZE)", str(args[2]).upper()):
                raise PermissionError("read-only sweep: fetch bodies with BODY.PEEK only")
        return super()._simple_command(name, *args)


class ReadOnlyIMAP(ReadOnlyMixin, imaplib.IMAP4_SSL):
    pass


class ReadOnlyIMAPPlain(ReadOnlyMixin, imaplib.IMAP4):
    pass


def imap_open(pw):
    global IMAP, GMAIL_EXT
    host, port = CFG["host"], int(CFG.get("port") or 993)
    if port == 143:
        IMAP = ReadOnlyIMAPPlain(host, port)
        IMAP.starttls()
    else:
        IMAP = ReadOnlyIMAP(host, port)
    IMAP.login(ME, pw)
    GMAIL_EXT = any(c.upper() == "X-GM-EXT-1" for c in IMAP.capabilities)
    folder = CFG.get("folder") or "INBOX"
    typ, _ = IMAP.select('"' + folder.replace('"', "") + '"', readonly=True)
    if typ != "OK":
        raise RuntimeError(f"cannot open folder {folder!r}")


def hdr(v):
    return str(email.header.make_header(email.header.decode_header(v or ""))).strip()


def ui_date(raw):
    """Gmail-UI style local date string, so parse_date() and the stored 'seen' values stay one format."""
    try:
        dt = email.utils.parsedate_to_datetime(raw).astimezone()
        return dt.strftime("%a, %b %d, %Y, %I:%M %p")
    except Exception:
        return raw or ""



def imap_fetch(uids, what):
    out = []
    for i in range(0, len(uids), 100):
        typ, data = IMAP.uid("FETCH", ",".join(uids[i:i + 100]), what)
        for part in data:
            if isinstance(part, tuple):
                meta = part[0].decode()
                thr = re.search(r"X-GM-THRID (\d+)", meta); mid = re.search(r"X-GM-MSGID (\d+)", meta)
                uid = re.search(r"UID (\d+)", meta)
                out.append({"thr": format(int(thr.group(1)), "x") if thr else "", "gmid": format(int(mid.group(1)), "x") if mid else "",
                            "uid": uid.group(1) if uid else "", "msg": email.message_from_bytes(part[1])})
    return out


def since_imap(since):
    d = datetime.date.fromisoformat(since.replace("/", "-"))
    return f"{d.day:02d}-{MONTHS[d.month - 1]}-{d.year}"


def subj_key(s):
    return re.sub(r"^(\s*(re|fwd?|aw)\s*:\s*)+", "", (s or "").lower()).strip()


def msg_key(m, x):
    """Stable per-message id: Gmail's own id on Gmail, else a hash of Message-ID (or folder + uid)."""
    if x["gmid"]:
        return x["gmid"]
    raw = (m["Message-ID"] or "").strip() or f"{CFG.get('folder')}:{x['uid']}"
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:20]


def imap_list_threads(since):
    """Messages since a date (standard IMAP SEARCH SINCE), grouped into threads, newest first."""
    typ, data = IMAP.uid("SEARCH", None, "SINCE", since_imap(since))
    uids = data[0].decode().split() if data and data[0] else []
    what = "(UID " + ("X-GM-THRID X-GM-MSGID " if GMAIL_EXT else "") + \
        "BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID REFERENCES IN-REPLY-TO)])"
    msgs = imap_fetch(uids, what)
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent[find(a)] = find(b)

    rows = []
    for x in msgs:
        m = x["msg"]
        name, addr = email.utils.parseaddr(hdr(m["From"]))
        ids = re.findall(r"<[^>]+>", " ".join([m["Message-ID"] or "", m["References"] or "", m["In-Reply-To"] or ""]))
        other = addr.lower() if addr.lower() != ME else (email.utils.parseaddr(hdr(m["To"]))[1] or "").lower()
        node = "m:" + (ids[0] if ids else x["uid"])
        key = x["thr"] or ("s:" + subj_key(hdr(m["Subject"])) + "|" + other.split("@")[-1])
        if not x["thr"]:
            union(node, key)
            for i in ids[1:]:
                union(node, "m:" + i)
        try:
            ts = email.utils.parsedate_to_datetime(m["Date"]).timestamp()
        except Exception:
            ts = 0
        rows.append({"x": x, "node": node, "key": x["thr"] or key, "from": f"{name} {addr}".strip(),
                     "subj": hdr(m["Subject"]), "ts": ts, "date": ui_date(m["Date"])})
    threads = {}
    for r in rows:
        tid = r["key"] if GMAIL_EXT and r["x"]["thr"] else hashlib.sha1(find(r["node"]).encode()).hexdigest()[:16]
        t = threads.get(tid)
        THREAD_UIDS.setdefault(tid, []).append(r["x"]["uid"])
        if not t or r["ts"] >= t["ts"]:
            threads[tid] = {"id": tid, "from": r["from"], "subj": r["subj"], "date": r["date"], "ts": r["ts"]}
    return sorted(threads.values(), key=lambda r: -r["ts"])


def text_of(m):
    plain, htm = [], []
    for part in m.walk():
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        try:
            body = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        (plain if part.get_content_type() == "text/plain" else htm if part.get_content_type() == "text/html" else []).append(body)
    if plain:
        return "\n".join(plain)
    h = "\n".join(htm)
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", h)
    return html.unescape(re.sub(r"<[^>]+>", " ", h))


def imap_read_thread(tid):
    if GMAIL_EXT:
        typ, data = IMAP.uid("SEARCH", "X-GM-THRID", str(int(tid, 16)))
        uids = data[0].decode().split() if data and data[0] else []
    else:
        uids = THREAD_UIDS.get(tid, [])
    msgs, subject = [], ""
    for x in imap_fetch(uids, "(UID " + ("X-GM-THRID X-GM-MSGID " if GMAIL_EXT else "") + "BODY.PEEK[])"):
        m = x["msg"]
        name, addr = email.utils.parseaddr(hdr(m["From"]))
        subject = hdr(m["Subject"]) or subject
        to = ", ".join(a for _, a in email.utils.getaddresses([hdr(m["To"]), hdr(m["Cc"])]) if a)
        msgs.append({"mid": msg_key(m, x), "from": addr.lower(), "name": name or addr, "to": to,
                     "date": ui_date(m["Date"]), "body": text_of(m)})
    return {"subject": subject, "msgs": msgs}


def match(apps, subject, msg):
    """Return (list of app ids, reason). Empty list means unmatched."""
    head = norm(f"{msg.get('name','')} {msg.get('from','')} {subject}")
    text = norm(f"{msg.get('name','')} {msg.get('from','')} {subject} {msg.get('body','')[:2500]}")
    by_co = {}
    for a in apps:
        keys = company_keys(a.get("company", "")) | {k.lower() for k in a.get("aliases", [])}
        hit_head = any(f" {k} " in head for k in keys)
        hit_any = hit_head or any(f" {k} " in text for k in keys)
        if hit_any:
            by_co.setdefault(norm(a["company"]).strip(), {"apps": [], "head": False})
            by_co[norm(a["company"]).strip()]["apps"].append(a)
            by_co[norm(a["company"]).strip()]["head"] |= hit_head
    if not by_co:
        return [], "no company match"
    if len(by_co) > 1:
        heads = {k: v for k, v in by_co.items() if v["head"]}
        if len(heads) != 1:
            return [], "several companies: " + ", ".join(sorted(by_co))
        by_co = heads
    cands = next(iter(by_co.values()))["apps"]
    if len(cands) == 1:
        return [cands[0]["id"]], "company"
    jobnums = set(re.findall(r"\b\d{6,10}\b", text))
    hits = [a for a in cands if set(re.findall(r"\b\d{6,10}\b", a.get("role", "") + " " + a.get("notes", ""))) & jobnums]
    if not hits:
        scored = [(len(role_key(a["role"])), a) for a in cands if role_key(a["role"]) and f" {role_key(a['role'])} " in text]
        if scored:
            best = max(l for l, _ in scored)
            hits = [a for l, a in scored if l == best]
    if len(hits) == 1:
        return [hits[0]["id"]], "company + role"
    return [], "ambiguous: " + ", ".join(f"#{a['id']} {a['role']}" for a in (hits or cands))


FLOOD = 6  # more new messages than this for one row in one run means the matcher is wrong: park them


def check_args():
    flags, takes_value = {"--dry-run", "--help", "-h"}, {"--since", "--by"}
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        if args[i] in takes_value and i + 1 < len(args):
            i += 2
        elif args[i] in flags:
            i += 1
        else:
            sys.exit(f"Unknown argument {args[i]!r}. Nothing run.\n" + __doc__)
    if "--help" in args or "-h" in args:
        print(__doc__)
        sys.exit(0)


def main():
    check_args()
    dry = "--dry-run" in sys.argv
    pw = config.imap_password()
    if not (ME and CFG.get("host")):
        sys.exit("IMAP host and user are not set (Settings > Email sweep). Nothing run.")
    if not pw:
        sys.exit("No IMAP password (set env IMAP_PASSWORD or DATA_DIR/secrets/imap_password). Nothing run.")
    imap_open(pw)
    list_threads, read_thread = imap_list_threads, imap_read_thread
    print(f"Reading {CFG['host']} over IMAP (read-only)")
    state = api("GET", "/api/sweep")
    seen = state.get("seen") if isinstance(state.get("seen"), dict) else {}
    if "--since" in sys.argv:
        since = sys.argv[sys.argv.index("--since") + 1].replace("/", "-")
    elif state.get("last_sweep"):
        since = (datetime.date.fromisoformat(state["last_sweep"][:10]) - datetime.timedelta(days=2)).isoformat()
    else:
        since = (datetime.date.today() - datetime.timedelta(days=45)).isoformat()
    apps = api("GET", "/api/state")["applications"]
    known = set(state.get("known_ids") or []) | {m.get("msg_id") for a in apps for m in a.get("thread", [])}
    unmatched_ids = {u.get("msg_id") for u in state.get("unmatched", [])}
    log = {"run": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "since": since, "threads": 0, "messages": 0,
           "filed": 0, "unmatched": 0, "status_changes": [], "via": "imap",
           "by": sys.argv[sys.argv.index("--by") + 1] if "--by" in sys.argv else "manual"}

    rows = list({r["id"]: r for r in list_threads(since)}.values())
    co_keys = {k for a in apps for k in company_keys(a.get("company", ""))}
    def relevant(r):
        hay = r["from"] + " " + r["subj"]
        if NOISE.search(hay) or SCAM.search(hay):
            return False
        return bool(JOBISH.search(hay)) or any(f" {k} " in norm(hay) for k in co_keys)
    rows = [r for r in rows if relevant(r)]
    print(f"{len(rows)} candidate threads since {since}")
    unmatched, changes = [], {}
    for r in rows:
        if seen.get(r["id"]) == r["date"]:
            continue
        log["threads"] += 1
        t = read_thread(r["id"])
        subject = t.get("subject") or r["subj"]
        for m in t["msgs"]:
            if not m.get("mid") or m["mid"] in known or m["mid"] in unmatched_ids:
                continue
            if SCAM.search(subject + " " + (m.get("body") or "")[:600]):
                continue
            body = clean_body(m.get("body"))
            dt = parse_date(m.get("date") or "")
            outgoing = (m.get("from") or "").lower() == ME
            kind = "sent" if outgoing else classify(subject + "\n" + body)
            rec = {"msg_id": m["mid"], "thread_id": r["id"], "ts": dt.isoformat() if dt else "",
                   "date": dt.strftime("%Y-%m-%d %H:%M") if dt else (m.get("date") or ""),
                   "from": m.get("from") or "", "name": m.get("name") or "", "to": m.get("to") or "",
                   "subject": subject, "body": body, "kind": kind, "outgoing": outgoing, "url": (LINK + r["id"]) if LINK else ""}
            log["messages"] += 1
            ids, why = match(apps, subject, {**m, "body": body})
            if not ids and outgoing:
                # a reply of mine: file it wherever the rest of this thread went
                ids = sorted({a["id"] for a in apps for x in a.get("thread", []) if x.get("thread_id") == r["id"]} |
                             {i for i, ms in changes.items() for x in ms if x.get("thread_id") == r["id"]})
            if not ids:
                if kind != "other" or re.search(r"application|interview|position|role|candida", subject, re.I):
                    unmatched.append({**rec, "body": body[:1200], "why": why})
                    log["unmatched"] += 1
                continue
            for i in ids:
                changes.setdefault(i, []).append(rec)
            log["filed"] += 1
        seen[r["id"]] = r["date"]

    for i in [i for i, msgs in changes.items() if len(msgs) > FLOOD]:
        msgs = changes.pop(i)
        print(f"FLOOD GUARD: {len(msgs)} new messages matched #{i}; parked as unmatched instead of filing")
        for m in msgs:
            unmatched.append({**m, "body": m["body"][:1200], "why": f"flood guard: {len(msgs)} msgs matched #{i}"})
        log["filed"] -= len(msgs); log["unmatched"] += len(msgs)
    for i, msgs in changes.items():
        a = next(x for x in apps if x["id"] == i)
        msgs.sort(key=lambda m: m["ts"])
        patch, status = {}, a["status"]
        for m in msgs:
            k, d = m["kind"], m["date"][:10]
            if k == "rejection" and status != "Offer":
                status = "REJECTED"; patch["response"] = f"Rejected (email {d})"
            elif k == "on_hold" and RANK.get(status, 0) < 9:
                status = "On hold"; patch["response"] = f"Position on hold (email {d})"
            elif k == "interview" and RANK.get(status, 0) < 4:
                status = "Interviewing"; patch["response"] = f"Interview activity (email {d})"
            elif k == "received" and RANK.get(status, 0) < 2:
                status = "Applied"
            if k == "received" and not a.get("applied_date"):
                patch["applied_date"] = d
        if status != a["status"]:
            patch["status"] = status
            log["status_changes"].append(f"#{i} {a['company']}: {a['status']} -> {status}")
        print(f"#{i} {a['company']} | {a['role'][:40]} | +{len(msgs)} msgs [{', '.join(m['kind'] for m in msgs)}]"
              + (f" | {a['status']} -> {status}" if status != a["status"] else ""))
        if not dry:
            api("POST", f"/api/applications/{i}/messages", {"messages": msgs})
            if patch:
                api("PUT", f"/api/applications/{i}", patch)
    for u in unmatched:
        print(f"UNMATCHED {u['date']} | {u['name'] or u['from']} | {u['subject'][:70]} | {u['why']}")
    if not dry:
        old_log = state.get("log", []) if isinstance(state.get("log"), list) else []
        api("POST", "/api/sweep", {"last_sweep": datetime.date.today().isoformat(), "seen": seen,
                                   "unmatched": unmatched, "log": ([log] + old_log)[:30]})
    print(json.dumps({k: v for k, v in log.items() if k != "status_changes"}), *log["status_changes"], sep="\n")


if __name__ == "__main__":
    try:
        main()
    finally:
        try:
            if IMAP:
                IMAP.logout()
        except Exception:
            pass
