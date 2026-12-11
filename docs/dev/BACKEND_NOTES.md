# Backend notes (v0.1)

## What changed
- `app/config.py` is new: app.json, `DATA_DIR/settings.json`, `DATA_DIR/profile.json`, `imap_password()`. No app name literals elsewhere in Python.
- All data lives in `DATA_DIR` (default `<repo>/data`); first run seeds `examples/demo/applications.json` and `profile.example.json`. Content JSON is served from `app/content/`.
- Cloudflare D1 drop/pull/push removed. Resume variants, skills and variant rules now come from profile.json.
- `tracker/gmail_sweep.py` became `tracker/mail_sweep.py` (generic IMAP, read-only, no browser path). Scanners write straight to `POST /api/applications` (status "To apply", origin "scan").
- A scheduler thread replaces cron: sweep every `imap.interval_min` (needs imap_sweep + password), ATS scan daily at `settings.scan.hour` (default 7, local time).

## Env vars
`DATA_DIR`, `PORT` (8765), `HOST` (127.0.0.1), `IMAP_PASSWORD`, `TZ`, `JOBHQ_URL` (scripts only).

## For the frontend
- New: `GET /api/config`, `POST /api/settings` (also accepts `settings.scan.hour`), `GET /api/profile` (403 if autofill off), `POST /api/posting/<id>/fetch` (403 if linkedin_fetch off).
- Gates: `POST /api/sweep/run` is 403 when imap_sweep is off. Cross-site Origin on POST/PUT/DELETE gives 403 `{"error":"cross-site request refused"}`.
- `/api/system` now returns `{drop:{enabled:false}, cloud_runs:[], pulls:[], runs:[{at,kind,by,ok,out}], sweeps, scan, schedule:{sweep,scan}}`. Removed: `/api/drop`, `/api/drop/pull`, old schedule strings.
- `/api/state` resumes: `html`, `html_path`, `html_updated` are empty/null, `stale` is false; PDFs are at `/files/resumes/<pdf>`. `/files/` only serves resumes, docs, archive, exports.
- `/prep.json`, `/glossary.json`, `/powerread.json` map to `app/content/`. Packs now read from `DATA_DIR/packs`.
- `profile.skills` is a list of `[name, regex]`; optional extras: `scanner.functions/exclude/days/workday_queries/builtin_pages`, `sweep_scam`.
- Without `linkedin_fetch`, pasted LinkedIn links become stub rows named "(LinkedIn link)".
