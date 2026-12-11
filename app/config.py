"""Configuration for the tracker: static app.json, user settings.json, profile.json and secrets.

Everything user-specific lives under DATA_DIR (env DATA_DIR, default <repo>/data).
Stdlib only. Imported by server.py and the scripts in tracker/.
"""
import json
import os
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.abspath(os.environ.get("DATA_DIR") or os.path.join(ROOT, "data"))
APP_JSON = os.path.join(ROOT, "app.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
PROFILE_FILE = os.path.join(DATA_DIR, "profile.json")
PROFILE_EXAMPLE = os.path.join(ROOT, "examples", "profile.example.json")
SECRET_FILE = os.path.join(DATA_DIR, "secrets", "imap_password")
SETUP_FILE = os.path.join(DATA_DIR, "setup.json")
DEMO_FLAG = os.path.join(DATA_DIR, ".demo")

_LOCK = threading.RLock()
_APP = {}


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, obj, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    if mode:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def get_app():
    """app.json (branding + feature defaults), cached."""
    if not _APP:
        _APP.update(_read(APP_JSON, {"name": "Jobs HQ", "short_name": "HQ", "tagline": "", "author": "", "repo_url": "",
                                      "version": "0", "tour_version": 1, "features": {}}))
    return _APP


def _default_settings():
    return {"user_name": "", "timezone": os.environ.get("TZ") or "UTC", "tour_seen_version": 0,
            "features": {k: {"enabled": bool(v.get("default"))} for k, v in get_app().get("features", {}).items()},
            "imap": {"host": "imap.gmail.com", "port": 993, "user": "", "folder": "INBOX", "interval_min": 120},
            "scan": {"hour": 7},
            "consents": []}


def _merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def get_settings():
    """settings.json merged over the defaults; created on first run."""
    with _LOCK:
        if not os.path.exists(SETTINGS_FILE):
            _write(SETTINGS_FILE, _default_settings())
        return _merge(_default_settings(), _read(SETTINGS_FILE, {}))


def save_settings(st):
    with _LOCK:
        _write(SETTINGS_FILE, st)
    return st


def feature_on(key):
    return bool(get_settings().get("features", {}).get(key, {}).get("enabled"))


def empty_profile():
    """The profile a fresh install starts with: no example person."""
    return {"name": "", "email": "", "phone": "", "location": "", "linkedin": "", "resume_variants": [], "skills": [],
            "core_skills": {}, "variant_rules": [], "target_roles": [],
            "scanner": {"lanes": [], "levels": [], "locations": [], "watchlist": []}, "sweep_noise": [], "facts": {}}


def get_profile():
    """DATA_DIR/profile.json; an empty profile is written on first run (the setup wizard fills it)."""
    with _LOCK:
        if not os.path.exists(PROFILE_FILE):
            _write(PROFILE_FILE, empty_profile())
        return _read(PROFILE_FILE, {})


def save_profile(pr):
    with _LOCK:
        _write(PROFILE_FILE, pr)
    return pr


def setup_summary():
    st = _read(SETUP_FILE, {})
    return {"done": bool(st.get("done")), "skipped": bool(st.get("skipped")), "demo": os.path.exists(DEMO_FLAG)}


def imap_password():
    """IMAP password from env IMAP_PASSWORD or DATA_DIR/secrets/imap_password. Never exposed by any API."""
    pw = os.environ.get("IMAP_PASSWORD", "").strip()
    if not pw and os.path.exists(SECRET_FILE):
        try:
            pw = open(SECRET_FILE, encoding="utf-8").read().strip()
        except OSError:
            pw = ""
    return pw.replace(" ", "")


def user_agent():
    """Honest User-Agent for outbound fetches: app name plus the repo URL."""
    a = get_app()
    name = (a.get("name") or "app").replace(" ", "-")
    return f"{name}/{a.get('version', '0')} (+{a.get('repo_url') or 'local job-search tracker'})"


def public_config():
    """The GET /api/config body."""
    a, st = get_app(), get_settings()
    feats = {}
    for k, v in a.get("features", {}).items():
        consent = v.get("consent")
        feats[k] = {"enabled": bool(st["features"].get(k, {}).get("enabled")), "needs_consent": bool(consent),
                    "consent": consent or None, "consent_version": v.get("consent_version") if consent else None}
    im = dict(st["imap"])
    im["password_set"] = bool(imap_password())
    return {"app": {k: v for k, v in a.items() if k != "features"}, "features": feats,
            "settings": {"user_name": st.get("user_name", ""), "salary_floor": st.get("salary_floor", 0), "timezone": st.get("timezone", "UTC"),
                         "tour_seen_version": st.get("tour_seen_version", 0), "imap": im,
                         "scan": st.get("scan", {"hour": 7}), "consents": st.get("consents", [])},
            "export_url": "/files/exports/" + (a.get("short_name") or "HQ").replace(" ", "_") + "_Applications.xlsx?download=1",
            "tour_version": a.get("tour_version", 1), "setup": setup_summary()}
