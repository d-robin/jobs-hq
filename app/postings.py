"""The one place that reads and writes cached postings (DATA_DIR/postings/<key>.json).

Every reader (the API, the digest, prep kits) goes through ensure(), which checks the text on read: when a file has no
verdict, the text no longer matches the verdict's hash, or the rules are newer than the verdict, the text is checked
again and the file is rewritten atomically. That covers fetched postings, files an agent dropped in by hand, and old data.

The stored `description` is the cleaned text. Raw markup and removed text are never kept, only the bounded samples that
sit inside the verdict. Stdlib only.
"""
import datetime
import hashlib
import json
import os
import re
import threading

import integrity

KEY_RE = re.compile(r"^[\w-]+$")
SHORT_FIELDS = ("title", "company", "location", "salary")
URL_KEYS = ("url", "apply_url")
CARRY_WHERE = ("hidden", "comment", "attribute", "invisible")   # places that cannot be found again in cleaned text
WITHHELD_MESSAGE = "withheld: needs the user's review in the app"
LOCK = threading.RLock()
_TAGS = re.compile(r"</?[A-Za-z][^<>]{0,200}>")


def sha(text):
    return hashlib.sha256(str(text).encode("utf-8", "replace")).hexdigest()


def path(d, key):
    return os.path.join(d, f"{key}.json") if isinstance(key, str) and KEY_RE.match(key) else None


def write_atomic(f, obj):
    tmp = f"{f}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, f)


def safe_url(u):
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s]+$", u, re.I) else ""


def _nonblank(text):
    return [l for l in str(text).replace("\r", "").split("\n") if l.strip()]


def _stable_text(orig, cleaned):
    """Prep kits cite posting:<n>, the n-th non-blank line. If cleaning made a whole line vanish, rebuild the text
    line by line and put a placeholder where the line was, so every later line keeps its number."""
    before = _nonblank(orig)
    if len(before) == len(_nonblank(cleaned)) or len(before) > 5000:
        return cleaned
    out = []
    for line in before:
        t, _ = integrity.check_text(line)
        out.append(t.strip() or "[removed]")
    return "\n".join(out)


def clean_record(rec, raw_html=None, prior=None, force_keep_review=False):
    """Check and clean one posting record in place. raw_html (when given) replaces the description and is checked as markup."""
    rec = dict(rec)
    desc_in = str(rec.get("description") or "")
    if raw_html is not None:
        cleaned, v = integrity.check_html(raw_html)
    elif _TAGS.search(desc_in):
        cleaned, v = integrity.check_html(desc_in)
    else:
        cleaned, v = integrity.check_text(desc_in)
        if v["status"] != "error":
            cleaned = _stable_text(desc_in, cleaned)
    if v["status"] == "error":
        cleaned = desc_in if raw_html is None else ""      # never wipe stored text because a check failed
    parts = [v]
    for k in SHORT_FIELDS:
        val = rec.get(k)
        if isinstance(val, str) and val:
            t, fv = integrity.check_field(k, val)
            parts.append(fv)
            if t != val and not fv["input"]["truncated"] and (fv["status"] not in ("ok", "info") or fv["removed"]["invisible_chars"]):
                rec[k] = t
    crit = rec.get("criteria")
    if isinstance(crit, dict):
        clean_crit = {}
        for k, val in crit.items():
            if isinstance(val, str) and val:
                t, fv = integrity.check_field("criteria", val)
                parts.append(fv)
                if t != val and not fv["input"]["truncated"] and (fv["status"] not in ("ok", "info") or fv["removed"]["invisible_chars"]):
                    val = t
            clean_crit[k] = val
        rec["criteria"] = clean_crit
    for k in URL_KEYS:
        val = rec.get(k)
        if isinstance(val, str) and val and not safe_url(val):
            rec[k] = ""
            parts.append(integrity.extra_signal("unsafe_scheme", "warn", k))
    merged = integrity.merge_verdicts(parts)
    merged["text_sha256"] = sha(cleaned)
    if prior and isinstance(prior, dict) and prior.get("text_sha256") == merged["text_sha256"]:
        carried = [s for s in prior.get("signals", []) if s.get("where") in CARRY_WHERE]
        if carried:
            merged = integrity.merge_verdicts([merged, {"signals": carried, "removed": {}}])
        old = prior.get("removed") or {}
        merged["removed"] = {k: max(n, old.get(k, 0)) for k, n in merged["removed"].items()}
        if force_keep_review and prior.get("rules_version") == merged["rules_version"]:
            merged["reviewed_at"] = prior.get("reviewed_at", "")
    rec["description"] = cleaned
    rec["integrity"] = merged
    return rec


def _current(rec):
    v = rec.get("integrity")
    return (isinstance(v, dict) and v.get("status") in integrity.SEVERITIES and isinstance(v.get("rules_version"), int)
            and v["rules_version"] >= integrity.RULES_VERSION and v.get("text_sha256") == sha(rec.get("description") or ""))


def ensure(d, key, force=False):
    """Load a posting, checking it first when needed. Returns the record or None (no such posting)."""
    f = path(d, key)
    if not f or not os.path.isfile(f):
        return None
    with LOCK:
        try:
            with open(f, encoding="utf-8") as fh:
                rec = json.load(fh)
        except (OSError, ValueError):
            return None
        if not isinstance(rec, dict):
            return None
        if force or not _current(rec):
            prior = rec.get("integrity") if isinstance(rec.get("integrity"), dict) else None
            rec = clean_record(rec, prior=prior, force_keep_review=force)
            write_atomic(f, rec)
        return dict(rec, integrity=effective(rec))     # in memory only; the file keeps what the last real check stored


_FRESH = {}          # (text_sha256, RULES_VERSION) -> verdict of a fresh check of that text
_FRESH_MAX = 512


def _fresh_check(desc, h):
    key = (h, integrity.RULES_VERSION)
    v = _FRESH.get(key)
    if v is None:
        v = (integrity.check_html if _TAGS.search(desc) else integrity.check_text)(desc)[1]
        if len(_FRESH) >= _FRESH_MAX:
            _FRESH.clear()
        _FRESH[key] = v
    return v


def effective(rec):
    """The verdict to act on: the stored verdict merged with a fresh check of the stored text, higher severity per
    signal and overall. A stored verdict (which anyone with file access could forge) can only add severity. The review
    stays as stored; it still binds to the text hash and the rules version (see is_reviewed)."""
    v = rec.get("integrity")
    desc = rec.get("description") or ""
    fresh = _fresh_check(desc, sha(desc))
    if not isinstance(v, dict):
        return fresh
    eff = integrity.merge_verdicts([v, fresh], mode="max")
    eff["reviewed_at"] = v.get("reviewed_at", "")
    return eff


def is_reviewed(rec):
    v = rec.get("integrity")
    return bool(isinstance(v, dict) and v.get("reviewed_at") and v.get("rules_version") == integrity.RULES_VERSION
                and v.get("text_sha256") == sha(rec.get("description") or ""))


def withheld(rec):
    """True when agents must not get the text: danger, error or unchecked, and no review that still applies."""
    v = rec.get("integrity")
    status = v.get("status") if isinstance(v, dict) else None
    return status not in ("ok", "info", "warn") and not is_reviewed(rec)


def strip_samples(v):
    """A copy of a verdict without its samples. Samples are for the person (shown in the app), never for agents."""
    if not isinstance(v, dict):
        return v
    return dict(v, signals=[{k: x for k, x in s.items() if k != "sample"} for s in v.get("signals", [])])


def public(rec, human=False):
    """What the API returns. The verdict is always included; the text only when allowed (or asked for by the app).
    Samples are included only for the app (human=True)."""
    if human:
        return rec
    if not withheld(rec):
        return dict(rec, integrity=strip_samples(rec.get("integrity")))
    keep = ("id", "url", "title", "company", "location", "fetched", "closed", "apply_url")
    out = {k: rec[k] for k in keep if k in rec}
    out["integrity"] = strip_samples(rec.get("integrity"))
    out["withheld"] = WITHHELD_MESSAGE
    return out


def put(d, key, body):
    """PUT /api/posting/<key>: the server checks and stores. Body: text or html, url, title, company, location, salary."""
    f = path(d, key)
    if not f:
        return None
    with LOCK:
        try:
            rec = json.load(open(f, encoding="utf-8")) if os.path.isfile(f) else {}
        except (OSError, ValueError):
            rec = {}
        if not isinstance(rec, dict):
            rec = {}
        prior = rec.get("integrity") if isinstance(rec.get("integrity"), dict) else None
        rec.setdefault("id", key)
        for k in SHORT_FIELDS + URL_KEYS:
            if k in body:
                rec[k] = str(body[k] or "").strip()
        raw_html = None
        if isinstance(body.get("html"), str):
            raw_html = body["html"]
        elif isinstance(body.get("text"), str):
            rec["description"] = body["text"]
        rec.setdefault("fetched", datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
        rec["source"] = "api"
        rec = clean_record(rec, raw_html=raw_html, prior=prior)
        write_atomic(f, rec)
        return rec


def review(d, key):
    """Record that the person read the flagged posting. Tied to this text's hash and the current rules version."""
    rec = ensure(d, key)
    if rec is None:
        return None
    with LOCK:
        rec["integrity"]["reviewed_at"] = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        write_atomic(path(d, key), rec)
    return rec


def keys(d):
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json") and KEY_RE.match(f[:-5])) if os.path.isdir(d) else []
