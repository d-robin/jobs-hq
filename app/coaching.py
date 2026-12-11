"""Coaching library: study material per target role or skill gap, shown in Prep as extra tracks.

Items live in DATA_DIR/coaching/<id>.json. "built" items hold a lesson and quiz written by the user's own AI
(pasted and validated here). "generic" items hold links to the built-in Prep tracks instead. Stdlib only.
"""
import json
import os
import re
import urllib.parse

import config
import kits
import onboarding

COACH_SCHEMA = {"schema_version": 1, "for": "", "lesson": [["heading", "paragraph"]],
                "questions": [{"q": "", "o": ["", "", "", ""], "a": [0], "x": "why", "lv": 1}],
                "sources": [{"title": "", "url": "https://..."}]}
KINDS = ("role", "gap")
ICONS = {"role": "\U0001F4D8", "gap": "\U0001F9E9"}
AI_WARNING = "AI-written study material: check facts before relying on it."
ID_RE = re.compile(r"^(role|gap)-[a-z0-9][a-z0-9-]{0,80}$")
MAX_GAPS = 8


def cdir():
    return os.path.join(config.DATA_DIR, "coaching")


def _s(v):
    return str(v).strip() if v is not None else ""


def _read_all():
    out = []
    d = cdir()
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith(".json") and ID_RE.match(f[:-5]):
                it = onboarding.read_json(os.path.join(d, f), None)
                if isinstance(it, dict) and it.get("id") == f[:-5]:
                    out.append(it)
    return out


def list_items():
    ch = kits.career_hash()
    res = []
    for it in _read_all():
        generic = it.get("generated_by") == "generic"
        res.append({"id": it["id"], "kind": it.get("kind", "role"), "target": it.get("target", ""),
                    "name": it.get("name", it["id"]), "status": "generic" if generic else "built",
                    "stale": bool(not generic and ch and it.get("career_hash") != ch),
                    "generated_at": it.get("generated_at", ""), **({"links": it.get("links", [])} if generic else {})})
    return res


def item_id(kind, target):
    if kind == "role":
        for r in config.get_profile().get("target_roles", []):
            if _s(r.get("title")).lower() == target.lower() and r.get("id"):
                return f"role-{r['id']}"
    return f"{kind}-{onboarding.slug(target)}"[:80]


# ---------- suggestions ----------

def suggestions(srv, built_ids):
    pr = config.get_profile()
    roles = [r for r in pr.get("target_roles", []) if isinstance(r, dict) and _s(r.get("title"))]
    out = []
    for r in roles:
        sid = f"role-{r.get('id') or onboarding.slug(r['title'])}"
        out.append({"id": sid, "kind": "role", "target": _s(r["title"]), "why": "A target role in your profile."})
    c = kits.career() or {}
    corpus = " ".join(list(kits.claims(c).values()) + [x for x in c.get("skills", []) if isinstance(x, str)]
                      + [_s(s[0]) if isinstance(s, list) and s else _s(s.get("name")) if isinstance(s, dict) else _s(s)
                         for s in pr.get("skills", [])]).lower()
    cand = []
    for r in roles:
        for k in r.get("keywords", []) or []:
            k = _s(k)
            if k and k.lower() not in [x.lower() for x in cand]:
                cand.append(k)
    # Gaps come only from the keywords you gave your target roles: job-title words (senior, software...) are noise.
    n = 0
    for k in cand:
        if k.lower() in corpus:
            continue
        if n >= MAX_GAPS:
            break
        n += 1
        out.append({"id": f"gap-{onboarding.slug(k)}"[:80], "kind": "gap", "target": k,
                    "why": "A keyword for your target roles that is not in your achievements or skills yet."})
    seen, res = set(), []
    for s in out:
        if s["id"] not in built_ids and s["id"] not in seen:
            seen.add(s["id"])
            res.append(s)
    return res


def listing(srv):
    items = list_items()
    return {"items": items, "suggestions": suggestions(srv, {i["id"] for i in items})}


# ---------- prompt ----------

def career_summary():
    c = kits.career() or {}
    lines = []
    for r in c.get("roles", []):
        if isinstance(r, dict):
            lines.append(f"- {_s(r.get('title'))} at {_s(r.get('company'))} ({_s(r.get('start'))} to {_s(r.get('end'))}): "
                         f"{len(r.get('achievements') or [])} achievements")
    skills = [x for x in c.get("skills", []) if isinstance(x, str)]
    titles = sorted({_s(r.get("title")) for r in c.get("roles", []) if isinstance(r, dict) and _s(r.get("title"))})
    return "Titles: " + ", ".join(titles) + "\nSkills: " + ", ".join(skills) + "\nRoles:\n" + "\n".join(lines)


def get_prompt(q):
    kind = (q.get("kind") or [""])[0]
    target = _s((q.get("target") or [""])[0])
    if kind not in KINDS or not target:
        return {"error": "kind must be role or gap, and target is required"}, 400
    tpl, ver = onboarding.load_prompt("coaching")
    if tpl is None:
        return {"error": "prompt file prompts/coaching.v1.md is missing"}, 503
    return {"prompt": onboarding.fill(tpl, {"KIND": kind, "TARGET": target, "CAREER_SUMMARY": career_summary(),
                                            "SCHEMA": json.dumps(COACH_SCHEMA, indent=1)}), "prompt_version": ver}, 200


# ---------- validation and save ----------

def validate(content):
    """Returns (errors, warnings, normalized {for, lesson, questions, sources})."""
    errors, warnings = [], [AI_WARNING]
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            return ["content is not valid JSON"], warnings, {}
    if not isinstance(content, dict):
        return ["content must be an object"], warnings, {}
    if content.get("schema_version") != 1 or isinstance(content.get("schema_version"), bool):
        errors.append("schema_version must be 1")
    lesson, norm_l = content.get("lesson"), []
    if not isinstance(lesson, list) or not 2 <= len(lesson) <= 15:
        errors.append("lesson must be a list of 2 to 15 [heading, paragraph] pairs")
    else:
        for i, p in enumerate(lesson, 1):
            if (not isinstance(p, list) or len(p) < 2 or not isinstance(p[0], str) or not isinstance(p[1], str)
                    or not p[0].strip() or not p[1].strip()):
                errors.append(f"lesson {i}: needs a non-empty heading and paragraph")
            else:
                norm_l.append([p[0].strip(), p[1].strip()])
    qs = content.get("questions")
    if qs is None:
        qs = []
    norm_q = []
    if not isinstance(qs, list):
        errors.append("questions must be a list")
    else:
        norm_q = kits.validate_quiz(qs, errors, warnings, "question", 40)
        if not qs:
            warnings.append("no quiz questions; the track will have a lesson only")
    srcs, norm_s = content.get("sources"), []
    if srcs is not None and not isinstance(srcs, list):
        errors.append("sources must be a list")
    for i, s in enumerate(srcs if isinstance(srcs, list) else [], 1):
        if not isinstance(s, dict) or not re.match(r"^https?://[^\s]+$", _s(s.get("url"))):
            errors.append(f"source {i}: url must start with http:// or https://")
        else:
            norm_s.append({"title": _s(s.get("title")), "url": _s(s["url"])})
    return errors, warnings, {"for": _s(content.get("for")), "lesson": norm_l, "questions": norm_q, "sources": norm_s}


def _base(kind, target):
    return {"id": item_id(kind, target), "kind": kind, "target": target,
            "name": f"Refresher: {target}" if kind == "role" else f"Gap: {target}", "icon": ICONS[kind]}


def _save(item):
    with config._LOCK:
        config._write(os.path.join(cdir(), item["id"] + ".json"), item)


def post_item(b):
    kind, target = b.get("kind"), _s(b.get("target"))
    if kind not in KINDS or not target:
        return {"error": "kind must be role or gap, and target is required"}, 400
    errors, warnings, norm = validate(b.get("content"))
    res = {"errors": errors, "warnings": warnings}
    if b.get("save") and not errors:
        item = _base(kind, target)
        item.update(norm)
        item["for"] = norm["for"] or f"Study material for {target}"
        item.update(generated_by="agent" if b.get("generated_by") == "agent" else "paste", generated_at=onboarding.now_iso(),
                    prompt_version=_s(b.get("prompt_version"))[:20] or "v1", career_hash=kits.career_hash())
        _save(item)
        res["item"] = item
    return res, 200


def generic_item(srv, b):
    kind, target = b.get("kind"), _s(b.get("target"))
    if kind not in KINDS or not target:
        return {"error": "kind must be role or gap, and target is required"}, 400
    words = kits.tokens(target) or {w for w in re.findall(r"[a-z0-9+#]{2,}", target.lower())}
    bank = onboarding.read_json(srv.content_file("prep.json"), {}).get("tracks", [])
    links = []
    for t in bank:
        hay = (_s(t.get("name")) + " " + " ".join(_s(x[0]) + " " + _s(x[1]) for x in t.get("lesson", []) if isinstance(x, list) and len(x) > 1)).lower()
        if any(re.search(r"\b" + re.escape(w) + r"\b", hay) for w in words):
            links.append(t["id"])
    if not links:
        return {"error": "no built-in material matches this topic; use your AI to build it"}, 404
    item = _base(kind, target)
    item.update({"for": "Using built-in material", "links": links, "generated_by": "generic", "generated_at": onboarding.now_iso(),
                 "prompt_version": "generic", "career_hash": kits.career_hash()})
    _save(item)
    return {"item": item}, 200


def built_tracks():
    """Built (not generic) items as Prep tracks."""
    out = []
    for it in _read_all():
        if it.get("generated_by") != "generic" and it.get("lesson"):
            out.append({"id": it["id"], "name": it.get("name", it["id"]), "icon": it.get("icon", "\U0001F4D8"), "for": it.get("for", ""),
                        "lesson": it["lesson"], "questions": it.get("questions", []), "coach": True})
    return out


# ---------- routes ----------

def route(srv, method, path, query, body_fn):
    if not (path == "/api/coaching" or path.startswith("/api/coaching/")):
        return None
    try:
        return _route(srv, method, path, query, body_fn)
    except (ValueError, TypeError) as e:
        return {"error": f"bad request: {e}"}, 400


def _route(srv, method, path, query, body_fn):
    def body():
        b = body_fn()
        if not isinstance(b, dict):
            raise ValueError("body must be a JSON object")
        return b

    if method == "GET":
        if path == "/api/coaching":
            return listing(srv), 200
        if path == "/api/coaching/prompt":
            return get_prompt(urllib.parse.parse_qs(query))
    elif method == "POST":
        if path == "/api/coaching":
            b = body()
            return post_item({**b, "content": b.get("content")})
        if path == "/api/coaching/generic":
            return generic_item(srv, body())
    elif method == "DELETE":
        m = re.match(r"^/api/coaching/([a-z0-9-]+)$", path)
        if m and ID_RE.match(m.group(1)):
            p = os.path.join(cdir(), m.group(1) + ".json")
            if not os.path.exists(p):
                return {"error": "not found"}, 404
            with config._LOCK:
                os.remove(p)
            return {"ok": True}, 200
    return {"error": "not found"}, 404
