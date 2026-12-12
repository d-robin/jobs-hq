"""Prep kits: a per-job study kit (company brief, fit map, likely questions, reading, quiz).

A kit is stored in the job's existing pack file (DATA_DIR/packs/<job id>.json) next to the derived `sections`
and `questions` the Prep reader already understands. Routes are dispatched from server.py via route().
Stdlib only. Nothing here makes a network call.
"""
import datetime, hashlib
import secrets
import json
import os
import re
import urllib.parse

import config
import onboarding
import postings

SCHEMA_VERSION = 1
TYPES = ("behavioral", "technical", "role", "company")
STATUSES = ("met", "partial", "gap")
LIMITS = {"fit_map": 40, "questions": 30, "quiz": 30, "company_brief": 20}
STOP = set("""about above after again also and any are because been before being between both but can could did does doing done
down during each every few for from further had has have having her here him his how into its just like made make many more most
much must not now off once only other our out over own same she should some such than that the their them then there these they
this those through too under until very was were what when where which while who whom why will with within without would you your
using use used work works worked working experience years year strong ability skills skill knowledge etc including include
senior staff principal lead team teams role roles""".split())

KIT_SCHEMA = {
    "schema_version": 1,
    "company_brief": [{"text": "", "source": "posting:12 | https://... | none"}],
    "fit_map": [{"requirement": "", "posting_ref": "posting:7 | job | none", "claim_ids": ["a-1-2"], "status": "met|partial|gap"}],
    "questions": [{"q": "", "type": "behavioral|technical|role|company", "outline": ["short pointer"], "claim_ids": ["a-1-2"]}],
    "reading": [{"library_id": "", "why": ""}],
    "quiz": [{"q": "", "o": ["", "", "", ""], "a": [0], "x": "why", "lv": 1}]}

NUM_RE = onboarding.NUM_RE


def _dir(*a):
    return os.path.join(config.DATA_DIR, *a)


def _s(v):
    return str(v).strip() if v is not None else ""


# ---------- career and posting helpers ----------

def career_path():
    return _dir("career.json")


def career():
    return onboarding.read_json(career_path(), None)


def career_hash():
    try:
        with open(career_path(), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:12]
    except OSError:
        return ""


def claims(c=None):
    """{achievement id: text} from career.json."""
    c = c if c is not None else (career() or {})
    return {a.get("id"): _s(a.get("text")) for r in c.get("roles", []) if isinstance(r, dict)
            for a in r.get("achievements", []) if isinstance(a, dict)}


def find_job(srv, jid):
    return next((a for a in srv.load_ro()["applications"] if a.get("id") == jid), None)


def posting_lines(srv, job):
    """Non-blank lines of the saved posting text; posting:<n> refers to line n (1-based) of this list."""
    key = job.get("posting_key") or job.get("posting_id")
    if not key or not re.match(r"^[\w-]+$", str(key)):
        return []
    d = postings.ensure(srv.POSTINGS, str(key)) or {}      # checked on read; the stored text is the cleaned text
    text = d.get("description")
    return [l.strip() for l in str(text or "").replace("\r", "").split("\n") if l.strip()]


def job_requirements(srv, job):
    """Requirement lines: posting digest (requirements then preferred), else the job's requirements text, else its skills."""
    key = job.get("posting_key") or job.get("posting_id")
    dg = srv.posting_digest(key) if key else None
    out = list((dg or {}).get("requirements") or []) + list((dg or {}).get("preferred") or [])
    if not out:
        out = [x for x in re.split(r"[\n;]+", _s(job.get("requirements")))]
    if not [x for x in out if x.strip()]:
        out = re.split(r"[\n;,]+", _s(job.get("skills")))
    if not [x for x in out if x.strip()]:
        # No posting saved: fall back to the keywords of the closest target role (or all of them).
        roles = config.get_profile().get("target_roles", []) or []
        words = set(tokens(_s(job.get("role"))))
        close = [r for r in roles if words & set(tokens(_s(r.get("title"))))] or roles
        out = [k for r in close for k in (r.get("keywords") or []) if isinstance(k, str)]
    seen, res = set(), []
    for x in out:
        x = re.sub(r"^[-•*\s]+", "", x).strip()
        if x and x.lower() not in seen:
            seen.add(x.lower())
            res.append(x[:240])
    return res[:15]


def tokens(text):
    return {w for w in re.findall(r"[a-z][a-z0-9+#.]{2,}", _s(text).lower()) if w.strip(".") not in STOP}


# ---------- validation ----------

def validate_quiz(items, errors, warnings, label="quiz", maxn=30):
    out = []
    if len(items) > maxn:
        errors.append(f"{label}: too many items ({len(items)}; max {maxn})")
        return out
    for i, q in enumerate(items, 1):
        w = f"{label} {i}"
        if not isinstance(q, dict):
            errors.append(f"{w}: must be an object")
            continue
        o, a = q.get("o"), q.get("a")
        if not _s(q.get("q")):
            errors.append(f"{w}: missing question text")
        if not isinstance(o, list) or not 2 <= len(o) <= 6:
            errors.append(f"{w}: 'o' must be a list of 2 to 6 options")
            continue
        if (not isinstance(a, list) or not a or not all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < len(o) for x in a)):
            errors.append(f"{w}: 'a' must be a non-empty list of valid option indexes")
            continue
        lv = q.get("lv", 1)
        if lv is None:
            lv = 1
        if isinstance(lv, bool) or not isinstance(lv, int) or not 1 <= lv <= 3:
            errors.append(f"{w}: 'lv' must be 1, 2 or 3")
            continue
        out.append({"q": _s(q.get("q")), "o": [_s(x) for x in o], "a": sorted(set(a)), "x": _s(q.get("x")), "lv": lv})
    return out


def _ids(v, ach, errors, w):
    if v is None:
        return []
    if not isinstance(v, list):
        errors.append(f"{w}: claim_ids must be a list")
        return []
    out = []
    for x in v:
        if not isinstance(x, str) or x not in ach:
            errors.append(f"{w}: claim id {x!r} is not an achievement in your profile")
        elif x not in out:
            out.append(x)
    return out


def _source_ok(src, job, nlines):
    m = re.match(r"^posting:(\d+)$", src)
    if m:
        return 1 <= int(m.group(1)) <= nlines
    if re.match(r"^https?://\S+$", src):
        hay = " ".join(_s(job.get(k)) for k in ("url", "apply_url", "portal_url", "notes"))
        return src.rstrip("/.,);") in hay or src in hay
    return False


def validate(job, kit, srv=None, lines=None, library=None):
    """Returns (errors, warnings, normalized kit). `lines` is the posting's line list, `library` the set of coaching ids."""
    errors, warnings = [], []
    if not isinstance(kit, dict):
        return ["kit must be an object"], [], {}
    if kit.get("schema_version") != SCHEMA_VERSION or isinstance(kit.get("schema_version"), bool):
        errors.append("schema_version must be 1")
    for k in ("company_brief", "fit_map", "questions", "reading", "quiz"):
        if k in kit and not isinstance(kit[k], list):
            errors.append(f"{k} must be a list")
    if errors:
        return errors, warnings, {}
    for k, n in LIMITS.items():
        if len(kit.get(k) or []) > n:
            errors.append(f"{k}: too many items (max {n})")
    if errors:
        return errors, warnings, {}
    ach = claims()
    lines = lines if lines is not None else []
    library = library if library is not None else set()
    out = {"schema_version": 1, "company_brief": [], "fit_map": [], "questions": [], "reading": [], "quiz": []}

    for i, b in enumerate(kit.get("company_brief") or [], 1):
        if not isinstance(b, dict) or not _s(b.get("text")):
            errors.append(f"company_brief {i}: needs a text")
            continue
        src = _s(b.get("source")) or "none"
        item = {"text": _s(b["text"]), "source": src}
        if not _source_ok(src, job, len(lines)):
            item["unverified"] = True
            warnings.append(f"company_brief {i}: source '{src}' could not be checked; marked unverified")
        out["company_brief"].append(item)

    gaps = 0
    for i, r in enumerate(kit.get("fit_map") or [], 1):
        w = f"fit_map {i}"
        if not isinstance(r, dict) or not _s(r.get("requirement")):
            errors.append(f"{w}: needs a requirement")
            continue
        st = r.get("status")
        ids = _ids(r.get("claim_ids"), ach, errors, w)
        if st not in STATUSES:
            errors.append(f"{w}: status must be met, partial or gap")
        elif st == "gap":
            gaps += 1
            if ids:
                errors.append(f"{w}: a gap must not cite claims")
        elif not ids:
            errors.append(f"{w}: {st} needs at least one claim id")
        out["fit_map"].append({"requirement": _s(r["requirement"]), "posting_ref": _s(r.get("posting_ref")) or "none",
                               "claim_ids": ids, "status": st})
    nreq = len(job_requirements(srv, job)) if srv else 0
    if out["fit_map"] and gaps == 0 and nreq > 8:
        warnings.append("no gaps listed; check honestly")

    for i, q in enumerate(kit.get("questions") or [], 1):
        w = f"question {i}"
        if not isinstance(q, dict) or not _s(q.get("q")):
            errors.append(f"{w}: needs question text")
            continue
        ids = _ids(q.get("claim_ids"), ach, errors, w)
        ol = q.get("outline")
        if ol is None:
            ol = []
        if not isinstance(ol, list):
            errors.append(f"{w}: outline must be a list")
            continue
        ol = [_s(x) for x in ol if _s(x)]
        typ = q.get("type")
        if typ not in TYPES:
            typ = "role"
            warnings.append(f"{w}: unknown type; set to role")
        cited = " ".join(ach.get(x, "") for x in ids)
        for tok in dict.fromkeys(NUM_RE.findall(" ".join(ol))):
            if tok.rstrip(",.") not in cited:
                warnings.append(f"{w}: number '{tok}' not in your claims")
        out["questions"].append({"q": _s(q["q"]), "type": typ, "outline": ol, "claim_ids": ids})

    for i, r in enumerate(kit.get("reading") or [], 1):
        if not isinstance(r, dict):
            errors.append(f"reading {i}: must be an object")
            continue
        lid = _s(r.get("library_id"))
        if lid not in library:
            warnings.append(f"reading {i}: '{lid}' is not in your coaching library; dropped")
            continue
        out["reading"].append({"library_id": lid, "why": _s(r.get("why"))})

    out["quiz"] = validate_quiz(kit.get("quiz") or [], errors, warnings, "quiz", LIMITS["quiz"])
    return errors, warnings, out


# ---------- pack building ----------

def _logistics(job):
    rounds = [{"at": _s(x.get("at")), "with": _s(x.get("with")), "notes": _s(x.get("notes"))}
              for x in job.get("interviews") or [] if isinstance(x, dict)]
    return {"interview_at": _s(job.get("interview_at")), "interview_with": _s(job.get("interview_with")), "rounds": rounds}


def derive_sections(kit, logistics, ach, library_titles):
    secs = []

    def add(id_, h, group, bullets, minutes=2):
        secs.append({"id": id_, "h": h, "group": group, "minutes": minutes, "bullets": bullets, "text": "", "say": "", "avoid": ""})

    def when(v):
        try:
            d = datetime.datetime.fromisoformat(_s(v))
            return d.strftime("%a %b %d, %I:%M %p").replace(" 0", " ") if len(_s(v)) > 10 else d.strftime("%a %b %d")
        except ValueError:
            return _s(v)

    lg = []
    if logistics.get("interview_at"):
        lg.append(f"Next round: {when(logistics['interview_at'])}" + (f" with {logistics['interview_with']}" if logistics.get("interview_with") else ""))
    for r in logistics.get("rounds") or []:
        if r.get("at") and r["at"] != logistics.get("interview_at"):
            lg.append(f"Earlier round: {when(r['at'])}" + (f" with {r['with']}" if r.get("with") else "") + (f". Notes: {r['notes']}" if r.get("notes") else ""))
    add("logistics", "Your interview", "Logistics", lg or ["No interview time saved yet. Add it on the job."], 1)
    add("company", "Company brief", "Know the company",
        [("(unverified) " if b.get("unverified") else "") + b["text"] for b in kit["company_brief"]] or ["No company facts added yet."])
    fit = []
    for r in kit["fit_map"]:
        ev = "; ".join(ach.get(x, x) for x in r["claim_ids"])
        if r["status"] == "met":
            fit.append(f"Met: {r['requirement']}. Evidence: {ev}")
        elif r["status"] == "partial":
            fit.append(f"Partial: {r['requirement']}. Evidence: {ev}")
        else:
            fit.append(f"Gap: {r['requirement']}. Prepare an honest answer: what you know, how you would close it.")
    add("fit", "Fit map", "Why you fit", fit or ["No requirements mapped yet."], 3)
    for n, q in enumerate(kit["questions"], 1):
        add(f"q{n}", q["q"], "Likely questions", list(q["outline"]) + [f"Evidence: {ach.get(x, x)}" for x in q["claim_ids"]])
    if kit["reading"]:
        add("reading", "From your coaching library", "Read next",
            [f"{library_titles.get(r['library_id'], r['library_id'])}: {r['why']}".rstrip(": ") for r in kit["reading"]])
    return secs


def build_pack(srv, job, kit, generated_by, prompt_version):
    import coaching
    lib = {i["id"]: i["name"] for i in coaching.list_items()}
    lg = _logistics(job)
    role = _s(job.get("role"))
    return {"title": f"{_s(job.get('company'))}, {role}", "icon": "\U0001F3AF", "for": f"Interview prep for {role}",
            "kit": kit, "generated_by": generated_by, "generated_at": onboarding.now_iso(), "prompt_version": prompt_version,
            "career_hash": career_hash(), "logistics": lg,
            "sections": derive_sections(kit, lg, claims(), lib), "questions": kit["quiz"]}


def pack_path(srv, jid):
    return os.path.join(srv.PACKS, f"{jid}.json")


def save_pack(srv, jid, pack):
    with srv.LOCK:
        config._write(pack_path(srv, jid), pack)


def pack_flags(pk):
    """Extra fields for GET /api/packs."""
    has = isinstance(pk.get("kit"), dict)
    ch = career_hash()
    return {"kit": has, "stale": bool(has and ch and pk.get("career_hash") != ch),
            "unverified": sum(1 for b in (pk.get("kit") or {}).get("company_brief", []) if isinstance(b, dict) and b.get("unverified")) if has else 0,
            "generated_by": pk.get("generated_by", "")}


# ---------- skeleton (no AI) ----------

def _best(text_tokens, ach_tokens):
    """[(overlap, achievement id)] best first; ties keep career order."""
    sc = [(len(text_tokens & t), -i, aid) for i, (aid, t) in enumerate(ach_tokens)]
    sc.sort(reverse=True)
    return [(n, aid) for n, _, aid in sc]


def skeleton(srv, job):
    import coaching
    ach = claims()
    at = [(aid, tokens(t)) for aid, t in ach.items()]
    lines = posting_lines(srv, job)
    fit = []
    for req in job_requirements(srv, job):
        ranked = _best(tokens(req), at)
        top = ranked[0][0] if ranked else 0
        need = min(2, len(tokens(req)) or 2)  # a one-word requirement is met by one matching word
        ids = [aid for n, aid in ranked[:2] if n >= 1]
        ref = next((f"posting:{i}" for i, l in enumerate(lines, 1) if req[:50].lower() in l.lower()), "job")
        fit.append({"requirement": req, "posting_ref": ref, "claim_ids": ids,
                    "status": "met" if top >= need else "partial" if top >= 1 else "gap"})
    bank = onboarding.read_json(srv.content_file("kit_questions.json"), [])
    jt = tokens(" ".join([_s(job.get("role")), _s(job.get("requirements")), _s(job.get("skills"))] + [r["requirement"] for r in fit]))
    ranked_q = sorted(enumerate(bank), key=lambda p: (-len(jt & tokens(" ".join(p[1].get("tags", [])))), p[0]))
    qs = []
    for _, b in sorted(ranked_q[:8], key=lambda p: p[0]):
        ids = [aid for n, aid in _best(tokens(b["q"] + " " + " ".join(b.get("tags", []))), at)[:2] if n >= 1]
        qs.append({"q": b["q"], "type": b.get("type", "role"),
                   "outline": list(b.get("outline", [])) + [f"Use: {ach[x]}" for x in ids], "claim_ids": ids})
    rw = tokens(job.get("role"))
    reading = [{"library_id": it["id"], "why": f"Matches the role: {it['target']}"} for it in coaching.list_items() if rw & tokens(it["target"])][:3]
    kit = {"schema_version": 1,
           "company_brief": [{"text": "Add 3 facts about the company from its site or the posting.", "source": "none", "unverified": True}],
           "fit_map": fit, "questions": qs, "reading": reading, "quiz": []}
    return kit


# ---------- prompt ----------

def get_prompt(srv, job):
    import coaching
    tpl, ver = onboarding.load_prompt("prep-kit")
    if tpl is None:
        return {"error": "prompt file prompts/prep-kit.v1.md is missing"}, 503
    c = career()
    key = job.get("posting_key") or job.get("posting_id")
    rec = postings.ensure(srv.POSTINGS, str(key)) if key else None
    if srv.own_withheld(job):
        return {"error": "withheld: the job's own fields need the user's review in the app", "integrity": job.get("integrity")}, 409
    if rec is not None and postings.withheld(rec):
        return {"error": postings.WITHHELD_MESSAGE, "integrity": postings.strip_samples(rec.get("integrity"))}, 409
    posting = posting_lines(srv, job)
    jobj = {"company": job.get("company", ""), "role": job.get("role", ""), "location": job.get("location", ""),
            "status": job.get("status", ""), "interview_at": job.get("interview_at", ""), "interview_with": job.get("interview_with", ""),
            "interviews": [{"at": x.get("at", ""), "with": x.get("with", ""), "notes": x.get("notes", "")}
                           for x in job.get("interviews") or [] if isinstance(x, dict)],
            "notes": job.get("notes", ""), "url": job.get("url", "")}
    lib = [{"id": i["id"], "title": i["name"], "kind": i["kind"], "target": i["target"]} for i in coaching.list_items()]
    vals = {"JOB": json.dumps(jobj, indent=1, ensure_ascii=False),
            "POSTING": "\n".join(f"{n}| {l}" for n, l in enumerate(posting, 1)) or "(no posting text saved)",
            "CAREER": json.dumps(c, indent=1, ensure_ascii=False),
            "LIBRARY": json.dumps(lib, indent=1, ensure_ascii=False),
            "SCHEMA": json.dumps(KIT_SCHEMA, indent=1)}
    # A random token per request goes into the wrapper tags, so text inside a block cannot close it. Never reuse one that
    # already appears in the text.
    while True:
        tok = secrets.token_hex(8)
        if not any(tok in v for v in vals.values()):
            break
    vals["TOKEN"] = tok
    vals["INTEGRITY"] = _integrity_line(rec, job)
    return {"prompt": onboarding.fill(tpl, vals), "prompt_version": ver}, 200


def _integrity_line(rec, job):
    """Status and codes only, never samples."""
    def one(label, v):
        if not isinstance(v, dict):
            return f"{label}: not checked"
        codes = ", ".join(v.get("codes") or [s["code"] for s in v.get("signals", [])]) or "none"
        return f"{label}: status {v.get('status', 'unchecked')}; flags: {codes}"
    parts = [one("Posting check", rec.get("integrity")) if rec is not None else "Posting check: no posting saved"]
    parts.append(one("Job record check", job.get("integrity")))
    return "; ".join(parts)


# ---------- routes ----------

def route(srv, method, path, query, body_fn):
    m = re.match(r"^/api/packs/(\d+)(?:/(prompt|skeleton))?$", path)
    if not m:
        return None
    jid, sub = int(m.group(1)), m.group(2)
    if (method, sub) not in (("GET", "prompt"), ("POST", None), ("POST", "skeleton"), ("DELETE", None)):
        return None
    try:
        return _route(srv, method, jid, sub, body_fn)
    except (ValueError, TypeError) as e:
        return {"error": f"bad request: {e}"}, 400


def _route(srv, method, jid, sub, body_fn):
    import coaching
    job = find_job(srv, jid)
    if method == "DELETE":
        p = pack_path(srv, jid)
        if not os.path.exists(p):
            return {"error": "not found"}, 404
        with srv.LOCK:
            os.remove(p)
        return {"ok": True}, 200
    if not job:
        return {"error": "unknown job"}, 404
    if career() is None:
        return {"error": "build your profile first"}, 409
    if sub == "prompt":
        return get_prompt(srv, job)
    b = body_fn()
    if not isinstance(b, dict):
        raise ValueError("body must be a JSON object")
    if sub == "skeleton":
        kit = skeleton(srv, job)
        errors, warnings, norm = validate(job, kit, srv, posting_lines(srv, job), {i["id"] for i in coaching.list_items()})
        if errors:
            return {"error": "could not build a quick kit: " + "; ".join(errors)}, 500
        pack = build_pack(srv, job, norm, "manual", "manual")
        save_pack(srv, jid, pack)
        return {"pack": pack, "warnings": warnings}, 200
    kit = b.get("kit")
    if isinstance(kit, str):
        try:
            kit = json.loads(kit)
        except ValueError:
            return {"errors": ["kit is not valid JSON"], "warnings": []}, 200
    errors, warnings, norm = validate(job, kit, srv, posting_lines(srv, job), {i["id"] for i in coaching.list_items()})
    res = {"errors": errors, "warnings": warnings}
    if b.get("save") and not errors:
        gb = b.get("generated_by") if b.get("generated_by") in ("paste", "agent") else "paste"
        pack = build_pack(srv, job, norm, gb, onboarding.load_prompt("prep-kit")[1] or "v1")   # the prompt version actually in use
        save_pack(srv, jid, pack)
        res["pack"] = pack
    return res, 200
