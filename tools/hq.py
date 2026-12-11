#!/usr/bin/env python3
"""hq: a small command line for Jobs HQ, made for AI coding agents (and humans who like terminals).

It wraps the local HTTP API so an agent never has to hand-build base64 uploads or JSON bodies.
Standard library only. Talks to HQ_URL (default http://127.0.0.1:8765).

  python3 tools/hq.py doctor                 what is installed, is the server up, where setup stands
  python3 tools/hq.py start                  start the server in the background if it is not running
  python3 tools/hq.py status                 setup progress and the suggested next step
  python3 tools/hq.py upload FILE...         upload resumes (pdf, docx, txt, md)
  python3 tools/hq.py text NAME              extracted text of an uploaded resume, with line numbers
  python3 tools/hq.py settext NAME FILE|-     replace a resume's extracted text (when a PDF came out empty or garbled)
  python3 tools/hq.py targets FILE|-         save target roles from JSON: [{"title","notes","keywords":[...]}]
  python3 tools/hq.py warning                print the AI responsibility notice to show the user
  python3 tools/hq.py ack --user-agreed      record that the USER accepted that notice (only after they said yes)
  python3 tools/hq.py prompt profile         the profile-builder prompt, filled with the numbered resumes
  python3 tools/hq.py prompt tailor ROLE_ID  the tailor prompt for one target role
  python3 tools/hq.py prompt coaching KIND TARGET   KIND and TARGET as listed by: coaching suggestions
  python3 tools/hq.py prompt kit JOB_ID
  python3 tools/hq.py career FILE [--save]   validate (and save) a career JSON
  python3 tools/hq.py variant FILE --role ROLE_ID [--save]   check (and save) a tailored resume JSON {name, markdown, source_achievement_ids}
  python3 tools/hq.py coaching suggestions   coaching topics worth building
  python3 tools/hq.py coaching builtin KIND TARGET   saves the built-in material at once (no --save needed)
  python3 tools/hq.py coaching save KIND TARGET FILE [--save]
  python3 tools/hq.py kit save JOB_ID FILE [--save]
  python3 tools/hq.py kit quick JOB_ID       a prep kit without AI
  python3 tools/hq.py fonts                  download the app fonts once (recommended; about 320 KB)
  python3 tools/hq.py demo load|remove       fictional demo jobs to look around with
  python3 tools/hq.py step N | finish        move the setup wizard to step N, or mark setup done

Day to day:
  python3 tools/hq.py jobs [--status S] [--unscored]   list jobs (id, company, role, status, fit, match)
  python3 tools/hq.py job ID                 one job in full: the posting check first, then the cached posting text (left out when withheld)
  python3 tools/hq.py check FILE|- [--html] [--show-samples]   check pasted text or markup; exit 0 ok/info, 2 warn, 3 danger/error
  python3 tools/hq.py recheck [--all]        check postings, jobs and pastes that have no verdict yet (--all: every one again)
  python3 tools/hq.py update ID FILE|-       change fields on a job from JSON, e.g. {"fit":"Strong","match":80}
  python3 tools/hq.py inbox                  roles the user pasted in by hand that still need curating
  python3 tools/hq.py sweep [--no-wait]      run the read-only mail sweep (needs the mail feature on)
  python3 tools/hq.py unmatched              swept mail that matched no job
  python3 tools/hq.py scan [--no-wait]       scan the job boards on the user's watchlist (needs board scanning on)
  python3 tools/hq.py review                 scanner batches waiting for the user's decision

Every command prints JSON (or plain text for prompts and resume text). Exit code 1 means an error.
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = os.environ.get("HQ_URL", "http://127.0.0.1:" + os.environ.get("PORT", "8765")).rstrip("/")
WARNING = ("Jobs HQ only supplies prompts; whatever your AI writes is yours to check. You are responsible for making sure "
           "every resume and answer is accurate and contains no experience, skills or numbers that are not truly yours.")


class Fail(Exception):
    pass


def call(method, path, body=None, timeout=60):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(URL + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            msg = json.loads(raw).get("error", raw)
        except ValueError:
            msg = raw
        raise Fail(f"{method} {path}: HTTP {e.code}: {msg}")
    except (urllib.error.URLError, OSError) as e:
        raise Fail(f"Jobs HQ is not reachable at {URL} ({e}). Run: python3 tools/hq.py start")
    return json.loads(raw) if raw.strip() else {}


def up():
    try:
        call("GET", "/api/config", timeout=3)
        return True
    except Fail:
        return False


def load(path):
    text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    try:
        return json.loads(text)
    except ValueError as e:
        raise Fail(f"{path} is not valid JSON: {e}")


def out(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False))


def next_step(s):
    st = s.get("state", {})
    if st.get("done"):
        return "Setup is done. Open the app in a browser; the short tour starts on its own."
    if not s.get("originals"):
        return "Ask the user for their resume files, then: hq.py upload FILE..."
    if not s.get("target_roles"):
        return "Ask the user which roles they want (title, notes, keywords), then: hq.py targets FILE"
    if not s.get("career"):
        return "Build the profile: show the warning (hq.py warning), get the user's yes (hq.py ack --user-agreed), then hq.py prompt profile"
    return "Optional: coaching (hq.py coaching suggestions) and tailored resumes (hq.py prompt tailor ROLE_ID). Then hq.py finish"


def doctor():
    py = sys.version_info
    r = {"python": f"{py.major}.{py.minor}.{py.micro}", "python_ok": py >= (3, 11),
         "docker": bool(shutil.which("docker")), "pdftotext": bool(shutil.which("pdftotext")),
         "pypdf": _has("pypdf"), "openpyxl": _has("openpyxl"), "url": URL, "server_up": up()}
    if r["server_up"]:
        s = call("GET", "/api/setup")
        r.update({"setup": s.get("state"), "resumes": len(s.get("originals", [])),
                  "target_roles": len(s.get("target_roles", [])), "career": s.get("career"),
                  "fonts_installed": call("GET", "/api/fonts").get("installed"), "next": next_step(s)})
    else:
        r["next"] = "python3 tools/hq.py start" if r["python_ok"] else "Install Python 3.11+ or use Docker (see README)"
    if not (r["pdftotext"] or r["pypdf"]):
        r["note"] = "No PDF text extractor: PDF resumes will need their text pasted. Optional: pip install pypdf"
    return r


def _has(mod):
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def start():
    if up():
        return {"ok": True, "already_running": True, "url": URL}
    data = os.environ.get("DATA_DIR") or os.path.join(ROOT, "data")
    os.makedirs(data, exist_ok=True)
    log = open(os.path.join(data, "server.log"), "a")
    subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "server.py")], cwd=ROOT, stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        time.sleep(0.25)
        if up():
            return {"ok": True, "started": True, "url": URL, "log": os.path.join(data, "server.log")}
    raise Fail(f"server did not come up; see {os.path.join(data, 'server.log')}")


def main(a):
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    c, rest = a[0], a[1:]
    flag = lambda f: f in rest
    args = [x for x in rest if not x.startswith("--")]
    if c == "doctor":
        out(doctor())
    elif c == "start":
        out(start())
    elif c == "status":
        s = call("GET", "/api/setup")
        out({"state": s["state"], "resumes": [o["name"] for o in s["originals"]], "target_roles": s["target_roles"],
             "career": s["career"], "next": next_step(s)})
    elif c == "upload":
        if not args:
            raise Fail("give one or more files")
        res = []
        for p in args:
            with open(p, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            res.append(call("POST", "/api/setup/upload", {"name": os.path.basename(p), "data_b64": b64})["file"])
        out(res)
    elif c == "text":
        t = call("GET", f"/api/setup/originals/{urllib.parse.quote(args[0])}/text")["text"]
        print("\n".join(f"{i}| {l}" for i, l in enumerate(t.split("\n"), 1)))
    elif c == "settext":
        t = sys.stdin.read() if args[1] == "-" else open(args[1], encoding="utf-8").read()
        r = call("PUT", f"/api/setup/originals/{urllib.parse.quote(args[0])}/text", {"text": t})
        out({"ok": True, "lines": r["lines"]})
    elif c == "targets":
        roles = load(args[0])
        out(call("POST", "/api/setup/targets", {"target_roles": roles if isinstance(roles, list) else roles.get("target_roles", [])}))
    elif c == "warning":
        print(WARNING)
    elif c == "ack":
        if not flag("--user-agreed"):
            raise Fail("Show the user the notice (hq.py warning) and get an explicit yes first, then run: hq.py ack --user-agreed")
        call("POST", "/api/settings", {"ack": "ai_content_responsibility", "prompt_version": "v1"})
        out({"ok": True, "recorded": "ai_content_responsibility"})
    elif c == "prompt":
        kind = args[0] if args else ""
        q = urllib.parse.quote
        if kind == "profile":
            r = call("GET", "/api/setup/prompt?kind=profile")
        elif kind == "tailor":
            r = call("GET", f"/api/setup/prompt?kind=tailor&role={q(args[1])}")
        elif kind == "coaching":
            r = call("GET", f"/api/coaching/prompt?kind={q(args[1])}&target={q(args[2])}")
        elif kind == "kit":
            r = call("GET", f"/api/packs/{int(args[1])}/prompt")
        else:
            raise Fail("prompt profile | tailor ROLE_ID | coaching KIND TARGET | kit JOB_ID")
        print(r["prompt"])
    elif c == "career":
        r = call("POST", "/api/setup/career", {"career": load(args[0]), "save": flag("--save")})
        r.pop("career", None)
        r["saved"] = bool(flag("--save") and r.get("ok"))
        out(r)
        if not r.get("ok"):
            sys.exit(1)
        if r["saved"]:
            call("POST", "/api/setup/state", {"path": "ai", "step": 6})
    elif c == "variant":
        v = load(args[0])
        if "--role" in rest:
            v["target_role_id"] = rest[rest.index("--role") + 1]
        errors = []
        if not str(v.get("name") or "").strip() or not str(v.get("markdown") or "").strip():
            errors.append("name and markdown are required")
        ids = v.get("source_achievement_ids") if isinstance(v.get("source_achievement_ids"), list) else []
        if not ids:
            errors.append("source_achievement_ids is empty: list the career achievement ids this resume uses")
        known = {a.get("id") for r in call("GET", "/api/career").get("roles", []) for a in r.get("achievements", [])}
        unknown = [i for i in ids if i not in known]
        if unknown:
            errors.append("unknown source_achievement_ids: " + ", ".join(map(str, unknown)))
        roles = {r["id"] for r in call("GET", "/api/setup").get("target_roles", [])}
        if v.get("target_role_id") not in roles:
            errors.append(f"--role must be one of: {', '.join(sorted(roles)) or 'none (save target roles first)'}")
        saved = False
        if flag("--save") and not errors:
            v.setdefault("prompt_version", call("GET", f"/api/setup/prompt?kind=tailor&role={urllib.parse.quote(v['target_role_id'])}").get("prompt_version", ""))
            call("POST", "/api/setup/variant", v)
            saved = True
        out({"ok": not errors, "errors": errors, "saved": saved,
             "note": "Saved as 'AI-generated, not reviewed'. Only the user marks it reviewed, in the app." if saved else ""})
        if errors:
            sys.exit(1)
    elif c == "coaching":
        sub = args[0] if args else "suggestions"
        if sub == "suggestions":
            out(call("GET", "/api/coaching"))
        elif sub == "builtin":
            r = call("POST", "/api/coaching/generic", {"kind": args[1], "target": args[2]})
            r["saved"] = True
            out(r)
        elif sub == "save":
            r = call("POST", "/api/coaching", {"kind": args[1], "target": args[2], "content": load(args[3]), "save": flag("--save")})
            out(r)
            if r.get("errors"):
                sys.exit(1)
        else:
            raise Fail("coaching suggestions | builtin KIND TARGET | save KIND TARGET FILE [--save]")
    elif c == "kit":
        sub = args[0] if args else ""
        if sub == "quick":
            out(call("POST", f"/api/packs/{int(args[1])}/skeleton", {}))
        elif sub == "save":
            r = call("POST", f"/api/packs/{int(args[1])}", {"kit": load(args[2]), "save": flag("--save"), "generated_by": "agent"})
            out(r)
            if r.get("errors"):
                sys.exit(1)
        else:
            raise Fail("kit quick JOB_ID | kit save JOB_ID FILE [--save]")
    elif c == "fonts":
        out(call("POST", "/api/fonts/download", {}, timeout=120))
    elif c == "demo":
        out(call("POST", f"/api/demo/{'remove' if args and args[0] == 'remove' else 'load'}", {}))
    elif c == "jobs":
        apps = call("GET", "/api/state")["applications"]
        if "--status" in rest:
            s = rest[rest.index("--status") + 1].lower()
            apps = [a for a in apps if str(a.get("status", "")).lower() == s]
        if flag("--unscored"):
            apps = [a for a in apps if a.get("match") in (None, "")]
        out([{k: a.get(k) for k in ("id", "company", "role", "status", "fit", "match", "variant", "interview_at")} for a in apps])
    elif c == "job":
        a = call("GET", f"/api/applications/{int(args[0])}")
        key = a.get("posting_key") or a.get("posting_id")
        first = {}
        if key:
            try:
                p = call("GET", f"/api/posting/{urllib.parse.quote(str(key))}")   # no ?view=human: that is for the app, not for agents
            except Fail:
                p = None
            if p and p.get("withheld"):
                first["posting_check"] = {"status": p["integrity"]["status"], "codes": sorted({s["code"] for s in p["integrity"]["signals"]}),
                                          "withheld": p["withheld"] + ". Do not read or ask for the text; tell the user."}
                a.pop("posting_digest", None)       # derived from the same text
                a["posting"] = None
            else:
                if p:
                    first["posting_check"] = {"status": p["integrity"]["status"], "codes": sorted({s["code"] for s in p["integrity"]["signals"]})}
                a["posting"] = p
        out({**first, **a})
    elif c == "check":
        text = sys.stdin.read() if args[0] == "-" else open(args[0], encoding="utf-8").read()
        v = call("POST", "/api/integrity/check", dict({"html": text} if flag("--html") else {"text": text}, samples=flag("--show-samples")))["integrity"]
        counts = {}
        for s in v["signals"]:
            counts[s["code"]] = counts.get(s["code"], 0) + s.get("count", 1)
        res = {"status": v["status"], "codes": sorted(counts), "counts": counts, "removed": v["removed"],
               "truncated": v["input"]["truncated"], "rules_version": v["rules_version"]}
        if flag("--show-samples"):      # samples are for the human; they are left out unless asked for
            res["samples"] = [{"code": s["code"], "sample": s["sample"]} for s in v["signals"] if "sample" in s]
        out(res)
        sys.exit({"ok": 0, "info": 0, "warn": 2}.get(v["status"], 3))
    elif c == "recheck":
        out(call("POST", "/api/integrity/recheck", {"all": flag("--all")}, timeout=300))
    elif c == "update":
        fields = load(args[1])
        if not isinstance(fields, dict):
            raise Fail("give a JSON object of fields to change")
        r = call("PUT", f"/api/applications/{int(args[0])}", fields)
        out({"ok": True, "id": int(args[0]), "changed": sorted(fields)} if isinstance(r, dict) else r)
    elif c == "inbox":
        out([i for i in call("GET", "/api/paste-inbox").get("items", []) if i.get("status", "pending") == "pending"])
    elif c in ("sweep", "scan"):
        path = "/api/sweep/run" if c == "sweep" else "/api/scan/run"
        r = call("POST", path, {})
        while not flag("--no-wait") and r.get("running"):
            time.sleep(3)
            r = call("GET", path)
        r["out"] = (r.get("out") or "")[-1500:]
        if c == "sweep" and not r.get("running"):
            r["unmatched"] = len(call("GET", "/api/sweep").get("unmatched", []))
        out(r)
    elif c == "unmatched":
        out(call("GET", "/api/sweep").get("unmatched", []))
    elif c == "review":
        out(call("GET", "/api/review").get("batches", []))
    elif c == "step":
        out(call("POST", "/api/setup/state", {"step": int(args[0])})["state"])
    elif c == "finish":
        out(call("POST", "/api/setup/state", {"done": True, "step": 8})["state"])
    else:
        raise Fail(f"unknown command {c!r}; run: python3 tools/hq.py help")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Fail as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
    except (IndexError, ValueError) as e:
        print(json.dumps({"error": f"bad arguments ({e}); run: python3 tools/hq.py help"}), file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
