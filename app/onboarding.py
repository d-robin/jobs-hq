"""Onboarding backend: resume upload and text extraction, setup state, career validation, prompts, variants, demo data.

Routes are dispatched from server.py via route(). Stdlib only. Everything lives under DATA_DIR.
"""
import base64
import datetime
import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

import config

MAX_UPLOAD = 10 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024
EXTS = ("pdf", "docx", "txt", "md")
CONSENT_AI = "ai_content_responsibility"
NUM_RE = re.compile(r"\d[\d,.]*%?")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _dir(*a):
    return os.path.join(config.DATA_DIR, *a)


def originals_dir():
    d = _dir("resumes", "originals")
    os.makedirs(d, exist_ok=True)
    return d


def prompts_dir():
    return os.environ.get("HQ_PROMPTS_DIR") or os.path.join(config.ROOT, "prompts")


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path, default):
    return config._read(path, default)


def add_consent(entry):
    with config._LOCK:
        st = config.get_settings()
        st["consents"].append(dict(entry, enabled_at=now_iso()))
        config.save_settings(st)


# ---------- text extraction ----------

def pdf_extract():
    if shutil.which("pdftotext"):
        return "pdftotext"
    if importlib.util.find_spec("pypdf"):
        return "pypdf"
    return "none"


def normalize_text(t):
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").replace("\x00", "")
    return "\n".join(l.rstrip() for l in t.split("\n")).strip("\n")


def extract_docx(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = []
    for p in root.iter(W + "p"):
        buf = []
        for el in p.iter():
            if el.tag == W + "t":
                buf.append(el.text or "")
            elif el.tag == W + "tab":
                buf.append("\t")
            elif el.tag in (W + "br", W + "cr"):
                buf.append("\n")
        paras.append("".join(buf))
    return "\n".join(paras)


def extract_pdf(path):
    """Returns (text, method)."""
    m = pdf_extract()
    try:
        if m == "pdftotext":
            r = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=60)
            return r.stdout.decode("utf-8", "replace"), m
        if m == "pypdf":
            import pypdf
            return "\n".join((pg.extract_text() or "") for pg in pypdf.PdfReader(path).pages), m
    except Exception:
        pass
    return "", "none"


def extract_file(path, ext):
    """Returns (normalized text, method). Raises ValueError for an unreadable docx."""
    if ext == "docx":
        try:
            return normalize_text(extract_docx(path)), "docx"
        except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
            raise ValueError("not a valid .docx file") from e
    if ext == "pdf":
        t, m = extract_pdf(path)
        return normalize_text(t), m
    with open(path, "rb") as f:
        return normalize_text(f.read().decode("utf-8", "replace")), "txt"


# ---------- originals ----------

def safe_name(raw):
    n = os.path.basename(str(raw or "").replace("\\", "/"))
    n = re.sub(r"[^A-Za-z0-9._ -]", "_", n).strip().lstrip(".")
    return n


def txt_path(name):
    return os.path.join(originals_dir(), name + ".txt")


def orig_path(name):
    """Path of an uploaded original by name, or None (never traverses)."""
    if not name or name != safe_name(name):
        return None
    p = os.path.join(originals_dir(), name)
    return p if os.path.isfile(p) else None


def read_text(name):
    try:
        with open(txt_path(name), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def line_count(text):
    return len(text.split("\n")) if text else 0


def list_originals():
    d = originals_dir()
    names = sorted(os.listdir(d))
    out = []
    for n in names:
        if n.startswith(".") or not os.path.isfile(os.path.join(d, n)):
            continue
        if n.endswith(".txt") and n[:-4] in names:  # the extracted-text companion of another original
            continue
        out.append(entry(n))
    return out


def entry(name):
    p = os.path.join(originals_dir(), name)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    text = read_text(name)
    method = {"docx": "docx", "txt": "txt", "md": "txt"}.get(ext) or (pdf_extract() if text else "none")
    return {"name": name, "size": os.path.getsize(p), "ext": ext, "chars": len(text), "extract": method}


def do_upload(b):
    name = safe_name(b.get("name"))
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in EXTS:
        return {"error": "file type not allowed; use pdf, docx, txt or md"}, 400
    try:
        raw = base64.b64decode(str(b.get("data_b64") or ""), validate=False)
    except Exception:
        return {"error": "bad base64 data"}, 400
    if not raw:
        return {"error": "empty file"}, 400
    if len(raw) > MAX_UPLOAD:
        return {"error": "file too large (max 10 MB)"}, 413
    d = originals_dir()
    stem = name[: -(len(ext) + 1)] or "resume"
    final, i = f"{stem}.{ext}", 1
    while os.path.exists(os.path.join(d, final)) or os.path.exists(os.path.join(d, final + ".txt")):
        i += 1
        final = f"{stem}-{i}.{ext}"
    path = os.path.join(d, final)
    with open(path, "wb") as f:
        f.write(raw)
    try:
        text, _ = extract_file(path, ext)
    except ValueError as e:
        os.remove(path)
        return {"error": str(e)}, 400
    with open(txt_path(final), "w", encoding="utf-8") as f:
        f.write(text)
    return {"file": entry(final)}, 200


def do_delete(name):
    p = orig_path(name)
    if not p:
        return {"error": "not found"}, 404
    os.remove(p)
    if os.path.exists(txt_path(name)):
        os.remove(txt_path(name))
    return {"deleted": name}, 200


# ---------- setup state ----------

def get_state():
    st = {"step": 1, "done": False, "skipped": False, "path": None, "updated_at": ""}
    st.update({k: v for k, v in read_json(config.SETUP_FILE, {}).items() if k in st})
    return st


def get_setup():
    pr = config.get_profile()
    return {"state": get_state(), "originals": list_originals(), "target_roles": pr.get("target_roles", []),
            "career": os.path.exists(_dir("career.json")), "demo": os.path.exists(config.DEMO_FLAG),
            "pdf_extract": pdf_extract()}


def set_state(b):
    st = get_state()
    if "step" in b:
        try:
            st["step"] = min(8, max(1, int(b["step"])))
        except (TypeError, ValueError):
            return {"error": "bad step"}, 400
    for k in ("done", "skipped"):
        if k in b:
            st[k] = bool(b[k])
    if "path" in b:
        if b["path"] not in ("ai", "manual", None):
            return {"error": "bad path"}, 400
        st["path"] = b["path"]
    st["updated_at"] = now_iso()
    config._write(config.SETUP_FILE, st)
    return get_setup(), 200


def set_targets(b):
    items = b.get("target_roles")
    if not isinstance(items, list):
        return {"error": "target_roles must be a list"}, 400
    out = []
    for t in items:
        if not isinstance(t, dict) or not str(t.get("title") or "").strip():
            continue
        kw = t.get("keywords")
        if isinstance(kw, str):
            kw = [x for x in re.split(r"[,\n]", kw)]
        out.append({"id": f"r{len(out) + 1}", "title": str(t["title"]).strip()[:200], "notes": str(t.get("notes") or "").strip()[:2000],
                    "keywords": [str(k).strip() for k in (kw or []) if str(k).strip()][:50]})
    with config._LOCK:
        pr = config.get_profile()
        pr["target_roles"] = out
        config.save_profile(pr)
    return {"target_roles": out}, 200


# ---------- prompts ----------

CAREER_SCHEMA = {
    "roles": [{"id": "role-1", "company": "", "title": "", "start": "", "end": "", "location": "",
               "achievements": [{"id": "a-1-1", "text": "", "source": {"file": "<uploaded file name>", "line": 1},
                                 "verbatim": True, "flags": []}]}],
    "education": ["<degree, school, year as one string>"], "certifications": ["<name, issuer, year as one string>"],
    "skills": ["<one skill per string>"], "gaps": [{"question": "", "context": ""}],
    "contact": {"name": "", "email": "", "phone": "", "location": "", "linkedin": ""}}
VARIANT_SCHEMA = {"name": "", "markdown": "", "source_achievement_ids": []}


def load_prompt(stem):
    """Latest prompts/<stem>.vN.md -> (text, 'vN') or (None, None)."""
    best = None
    for f in glob.glob(os.path.join(prompts_dir(), stem + ".v*.md")):
        m = re.search(r"\.v(\d+)\.md$", f)
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), f)
    if not best:
        return None, None
    with open(best[1], encoding="utf-8") as fh:
        return fh.read(), f"v{best[0]}"


def fill(t, vals):
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: vals.get(m.group(1), m.group(0)), t)  # single pass: inserted text is never re-scanned


def numbered_resumes():
    parts = []
    for e in list_originals():
        text = read_text(e["name"])
        if not text:
            continue
        lines = text.split("\n")
        parts.append(f"=== FILE: {e['name']} ===\n" + "\n".join(f"{i}| {l}" for i, l in enumerate(lines, 1)))
    return "\n\n".join(parts)


def get_prompt(q):
    kind = (q.get("kind") or [""])[0]
    if kind == "profile":
        tpl, ver = load_prompt("profile-builder")
        if tpl is None:
            return {"error": "prompt file prompts/profile-builder.v1.md is missing"}, 503
        roles = config.get_profile().get("target_roles", [])
        return {"prompt": fill(tpl, {"RESUMES": numbered_resumes(), "TARGET_ROLES": json.dumps(roles, indent=1, ensure_ascii=False),
                                     "SCHEMA": json.dumps(CAREER_SCHEMA, indent=1)}), "prompt_version": ver}, 200
    if kind == "tailor":
        tpl, ver = load_prompt("resume-tailor")
        if tpl is None:
            return {"error": "prompt file prompts/resume-tailor.v1.md is missing"}, 503
        rid = (q.get("role") or [""])[0]
        role = next((r for r in config.get_profile().get("target_roles", []) if r.get("id") == rid), None)
        if not role:
            return {"error": "unknown target role"}, 404
        career = read_json(_dir("career.json"), None)
        if not career:
            return {"error": "no career.json yet; finish the profile step first"}, 400
        return {"prompt": fill(tpl, {"CAREER": json.dumps(career, indent=1, ensure_ascii=False),
                                     "TARGET_ROLE": json.dumps(role, indent=1, ensure_ascii=False),
                                     "SCHEMA": json.dumps(VARIANT_SCHEMA, indent=1)}), "prompt_version": ver}, 200
    return {"error": "kind must be profile or tailor"}, 400


# ---------- career ----------

def _s(v):
    return str(v).strip() if v is not None else ""


def validate_career(c):
    """Returns (errors, warnings, normalized)."""
    errors, warnings = [], []
    if not isinstance(c, dict):
        return ["career must be an object"], [], {}
    if not isinstance(c.get("roles"), list):
        return ["career.roles must be an array"], [], {}
    texts = {}

    def src_lines(f):
        if f not in texts:
            texts[f] = read_text(f).split("\n")
        return texts[f]

    roles = []
    for ri, r in enumerate(c["roles"], 1):
        if not isinstance(r, dict):
            errors.append(f"role {ri}: must be an object")
            continue
        nr = {"id": _s(r.get("id")) or f"role-{ri}"}
        for k in ("company", "title", "start", "end", "location"):
            nr[k] = _s(r.get(k))
        achs = r.get("achievements")
        nr["achievements"] = []
        for ai, a in enumerate(achs if isinstance(achs, list) else [], 1):
            where = f"role {ri} ({nr['company'] or nr['title'] or '?'}), achievement {ai}"
            if not isinstance(a, dict):
                errors.append(f"{where}: must be an object")
                continue
            na = {"id": _s(a.get("id")) or f"a-{ri}-{ai}", "text": _s(a.get("text")), "source": None,
                  "verbatim": bool(a.get("verbatim")), "flags": [str(x) for x in a.get("flags", []) if isinstance(x, (str, int))]
                  if isinstance(a.get("flags"), list) else []}
            s = a.get("source")
            if not isinstance(s, dict) or not _s(s.get("file")):
                errors.append(f"{where}: missing source (file and line)")
            else:
                f = _s(s["file"])
                if f == "user":
                    na["source"] = {"file": "user", "line": s.get("line") if isinstance(s.get("line"), int) else 0}
                elif not orig_path(f):
                    errors.append(f"{where}: source file '{f}' is not an uploaded resume")
                else:
                    try:
                        ln = int(s.get("line"))
                    except (TypeError, ValueError):
                        ln = 0
                    lines = src_lines(f)
                    if ln < 1 or ln > len(lines):
                        errors.append(f"{where}: source line {s.get('line')} is out of range for {f} (1-{len(lines)})")
                    else:
                        na["source"] = {"file": f, "line": ln}
                        line = lines[ln - 1]
                        for tok in dict.fromkeys(NUM_RE.findall(na["text"])):
                            if tok.rstrip(",.") not in line:
                                warnings.append(f"{where}: number '{tok}' does not appear on {f} line {ln}")
            nr["achievements"].append(na)
        roles.append(nr)
    out = {"roles": roles}
    for k in ("education", "certifications", "skills"):
        out[k] = c[k] if isinstance(c.get(k), list) else []
    gaps = []
    for g in c.get("gaps") if isinstance(c.get("gaps"), list) else []:
        if isinstance(g, dict):
            gaps.append({"question": _s(g.get("question")), "context": _s(g.get("context"))})
        elif _s(g):
            gaps.append({"question": _s(g), "context": ""})
    out["gaps"] = gaps
    if gaps:
        warnings.append(f"{len(gaps)} open question(s) from the AI; ask the user (in the app this is the Review step)")
    ct = c.get("contact") if isinstance(c.get("contact"), dict) else {}
    out["contact"] = {k: _s(ct.get(k)) for k in ("name", "email", "phone", "location", "linkedin")}
    return errors, warnings, out


def save_career(b):
    errors, warnings, career = validate_career(b.get("career"))
    if b.get("save") and not errors:
        with config._LOCK:
            config._write(_dir("career.json"), career)
            pr = config.get_profile()
            for k, v in career["contact"].items():
                if v and not _s(pr.get(k)):
                    pr[k] = v
            sk = [x for x in pr.get("skills", []) if isinstance(x, str)] if isinstance(pr.get("skills"), list) else []
            have = {x.lower() for x in sk}
            for x in career["skills"]:
                if isinstance(x, str) and x.strip() and x.strip().lower() not in have:
                    sk.append(x.strip())
                    have.add(x.strip().lower())
            pr["skills"] = sk
            config.save_profile(pr)
    return {"ok": not errors, "errors": errors, "warnings": warnings, "career": career}, 200


# ---------- variants ----------

def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "resume"


def career_ach_ids():
    c = read_json(_dir("career.json"), {})
    return {a.get("id") for r in c.get("roles", []) for a in r.get("achievements", [])}


def save_variant(b):
    name = _s(b.get("name"))
    md = str(b.get("markdown") or "")
    if not name or not md.strip():
        return {"error": "name and markdown are required"}, 400
    ids = b.get("source_achievement_ids")
    ids = [str(i) for i in ids] if isinstance(ids, list) else []
    unknown = [i for i in ids if i not in career_ach_ids()]
    if unknown:
        return {"error": "unknown source_achievement_ids: " + ", ".join(unknown)}, 400
    rid = _s(b.get("target_role_id"))
    with config._LOCK:
        pr = config.get_profile()
        role = next((r for r in pr.get("target_roles", []) if r.get("id") == rid), None)
        rel = f"resumes/{slug(name)}.md"
        os.makedirs(_dir("resumes"), exist_ok=True)
        with open(_dir(rel), "w", encoding="utf-8") as f:
            f.write(md.replace("\r\n", "\n"))
        v = {"name": name, "pdf": "", "for": role["title"] if role else "", "target_role_id": rid, "ai_generated": True,
             "prompt_version": _s(b.get("prompt_version")), "generated_at": now_iso(), "source_achievement_ids": ids,
             "reviewed_by_user": False, "reviewed_at": "", "file": rel}
        vs = [x for x in pr.get("resume_variants", []) if x.get("name") != name]
        pr["resume_variants"] = vs + [v]
        config.save_profile(pr)
    return v, 200


def variant_from_original(b):
    orig = _s(b.get("original"))
    p = orig_path(orig)
    name = _s(b.get("name"))
    if not p or not name:
        return {"error": "unknown original or missing name"}, 400
    with config._LOCK:
        pr = config.get_profile()
        v = {"name": name, "pdf": "", "for": _s(b.get("for")), "target_role_id": "", "ai_generated": False, "prompt_version": "",
             "generated_at": "", "source_achievement_ids": [], "reviewed_by_user": True, "reviewed_at": now_iso(),
             "file": "resumes/originals/" + orig}
        if orig.lower().endswith(".pdf"):  # the app serves PDFs from resumes/, so put a copy there
            dest = os.path.join(_dir("resumes"), orig)
            if not os.path.exists(dest):
                shutil.copy2(p, dest)
            v["pdf"] = orig
        pr["resume_variants"] = [x for x in pr.get("resume_variants", []) if x.get("name") != name] + [v]
        config.save_profile(pr)
    return v, 200


def mark_reviewed(name):
    with config._LOCK:
        pr = config.get_profile()
        v = next((x for x in pr.get("resume_variants", []) if x.get("name") == name), None)
        if not v:
            return {"error": "unknown variant"}, 404
        v["reviewed_by_user"] = True
        v["reviewed_at"] = now_iso()
        config.save_profile(pr)
        add_consent({"feature": "variant_reviewed", "variant": name})
    return v, 200


# ---------- demo data ----------

def profile_is_empty(pr):
    return not (_s(pr.get("name")) or _s(pr.get("email")) or pr.get("resume_variants"))


def demo_load(srv):
    demo = os.path.join(config.ROOT, "examples", "demo", "applications.json")
    src = read_json(demo, {"applications": []})
    with srv.LOCK:
        if os.path.exists(config.DEMO_FLAG):
            return {"ok": True, "loaded": 0}, 200
        db = srv.load()
        n = 0
        for a in src.get("applications", []):
            a = dict(a, demo=True, id=db["next_id"])
            srv.apply_integrity(a)      # demo jobs get a verdict like any other job
            db["next_id"] += 1
            db["applications"].append(a)
            n += 1
        srv.save(db)
    with config._LOCK:
        if profile_is_empty(config.get_profile()):
            ex = read_json(config.PROFILE_EXAMPLE, None)
            if ex:
                sc = dict(ex.get("scanner") or {}, watchlist=[])  # demo never scans real job boards
                config.save_profile(dict(ex, demo=True, scanner=sc))
        with open(config.DEMO_FLAG, "w", encoding="utf-8") as f:
            f.write(now_iso())
    return {"ok": True, "loaded": n}, 200


def demo_remove(srv):
    with srv.LOCK:
        db = srv.load()
        before = len(db["applications"])
        db["applications"] = [a for a in db["applications"] if not a.get("demo")]
        srv.save(db)
    with config._LOCK:
        if config.get_profile().get("demo"):
            config.save_profile(config.empty_profile())
        if os.path.exists(config.DEMO_FLAG):
            os.remove(config.DEMO_FLAG)
    return {"ok": True, "removed": before - len(db["applications"])}, 200


# ---------- routing ----------

def route(srv, method, path, query, body_fn):
    """Handle onboarding routes. Returns (obj, status), or None when the path is not ours.
    body_fn() parses the JSON body (called only when needed)."""
    if not (path.startswith("/api/setup") or path == "/api/career" or path.startswith("/api/demo/")
            or re.match(r"^/api/variants/[^/]+/reviewed$", path)):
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
        if path == "/api/setup":
            return get_setup(), 200
        if path == "/api/career":
            return read_json(_dir("career.json"), {}), 200
        if path == "/api/setup/prompt":
            return get_prompt(urllib.parse.parse_qs(query))
        m = re.match(r"^/api/setup/originals/([^/]+)/text$", path)
        if m:
            name = urllib.parse.unquote(m.group(1))
            if not orig_path(name):
                return {"error": "not found"}, 404
            t = read_text(name)
            return {"text": t, "lines": line_count(t)}, 200
    elif method == "POST":
        if path == "/api/setup/state":
            return set_state(body())
        if path == "/api/setup/upload":
            return do_upload(body())
        if path == "/api/setup/targets":
            return set_targets(body())
        if path == "/api/setup/career":
            return save_career(body())
        if path == "/api/setup/variant":
            return save_variant(body())
        if path == "/api/setup/variant-from-original":
            return variant_from_original(body())
        if path == "/api/demo/load":
            return demo_load(srv)
        if path == "/api/demo/remove":
            return demo_remove(srv)
        m = re.match(r"^/api/variants/([^/]+)/reviewed$", path)
        if m:
            return mark_reviewed(urllib.parse.unquote(m.group(1)))
    elif method == "PUT":
        m = re.match(r"^/api/setup/originals/([^/]+)/text$", path)
        if m:
            name = urllib.parse.unquote(m.group(1))
            if not orig_path(name):
                return {"error": "not found"}, 404
            t = body().get("text")
            if not isinstance(t, str) or len(t) > MAX_TEXT:
                return {"error": "text must be a string under 2 MB"}, 400
            t = normalize_text(t)
            with open(txt_path(name), "w", encoding="utf-8") as f:
                f.write(t)
            return {"text": t, "lines": line_count(t)}, 200
    elif method == "DELETE":
        m = re.match(r"^/api/setup/originals/([^/]+)$", path)
        if m:
            return do_delete(urllib.parse.unquote(m.group(1)))
    return {"error": "not found"}, 404
