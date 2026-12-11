"""Optional local fonts. By default the UI uses system fonts and makes no outside requests.
POST /api/fonts/download fetches the open-source fonts (IBM Plex Sans/Mono, Source Serif 4,
all SIL Open Font License) once from Google Fonts into DATA_DIR/fonts; they are served locally after that."""
import os, re, shutil, urllib.request

import config

FONTS_DIR = os.path.join(config.DATA_DIR, "fonts")
CSS_FILE = os.path.join(FONTS_DIR, "fonts.css")
CSS_URL = ("https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600"
           "&family=IBM+Plex+Mono:wght@400&family=Source+Serif+4:opsz,wght@8..60,600;8..60,700&display=swap")
# Google picks the font format from the User-Agent; this one gets woff2. It names the app honestly.
UA = "Mozilla/5.0 (Jobs HQ one-time font install) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
KEEP_SUBSETS = {"latin", "latin-ext"}
MAX_FILE = 2 * 1024 * 1024
MAX_FILES = 40
NAME_RE = re.compile(r"^[a-f0-9]{12}\.woff2$")


def status():
    files = [f for f in os.listdir(FONTS_DIR) if NAME_RE.match(f)] if os.path.isdir(FONTS_DIR) else []
    size = sum(os.path.getsize(os.path.join(FONTS_DIR, f)) for f in files)
    return {"installed": os.path.isfile(CSS_FILE) and bool(files), "files": len(files), "bytes": size}


def _get(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("download too large")
    return data


def download():
    """Fetch the CSS, keep the latin subsets, download each woff2, rewrite URLs to /fonts/<file>."""
    import hashlib
    css = _get(CSS_URL, 512 * 1024).decode("utf-8")
    blocks = re.findall(r"/\*\s*([a-z-]+)\s*\*/\s*(@font-face\s*\{[^}]*\})", css)
    tmp = FONTS_DIR + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    out, seen = [], {}
    try:
        for subset, block in blocks:
            if subset not in KEEP_SUBSETS:
                continue
            m = re.search(r"url\((https://fonts\.gstatic\.com/[A-Za-z0-9_./-]+\.woff2)\)", block)
            if not m:
                continue
            url = m.group(1)
            if url not in seen:
                if len(seen) >= MAX_FILES:
                    raise ValueError("too many font files")
                name = hashlib.sha256(url.encode()).hexdigest()[:12] + ".woff2"
                with open(os.path.join(tmp, name), "wb") as f:
                    f.write(_get(url, MAX_FILE))
                seen[url] = name
            out.append(block.replace(url, "/fonts/" + seen[url]))
        if not out:
            raise ValueError("no fonts found in the response")
        with open(os.path.join(tmp, "fonts.css"), "w", encoding="utf-8") as f:
            f.write("/* Downloaded once by Jobs HQ. IBM Plex and Source Serif 4: SIL Open Font License. */\n"
                    + "\n".join(out) + "\n")
        shutil.rmtree(FONTS_DIR, ignore_errors=True)
        os.replace(tmp, FONTS_DIR)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return status()


def remove():
    shutil.rmtree(FONTS_DIR, ignore_errors=True)
    return status()


def file_for(path):
    """Map /fonts/... to a local file, or None. fonts.css is handled by the caller when missing."""
    name = path[len("/fonts/"):]
    if name == "fonts.css":
        return CSS_FILE if os.path.isfile(CSS_FILE) else None
    if NAME_RE.match(name) and os.path.isfile(os.path.join(FONTS_DIR, name)):
        return os.path.join(FONTS_DIR, name)
    return None
