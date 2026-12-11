# v0.1 build contract (shared by backend, frontend, docs)

Working name: "Jobs HQ" (placeholder; renaming must be a one-file change in `app.json`).

## Layout
```
app.json                 # branding + feature defaults (the ONLY place the app name lives, besides README)
app/server.py app/config.py app/index.html app/prep.js app/content/{prep,glossary,powerread}.json
tracker/*.py             # sweep, scanners, xlsx export, posting fetch
examples/profile.example.json examples/demo/applications.json
deploy/Dockerfile docker-compose.yml (repo root) .env.example
data/                    # gitignored; DATA_DIR env, default <repo>/data
  settings.json profile.json applications.json postings/ packs/ resumes/ .backups/ ...
```

## app.json
```json
{"name":"Jobs HQ","short_name":"HQ","tagline":"Your job search, run like a project.",
 "author":"Robin D","author_url":"docs/about-the-author.md","repo_url":"",
 "version":"0.1.0","tour_version":1,
 "features":{
   "ats_scan":{"default":true},
   "imap_sweep":{"default":false},
   "linkedin_fetch":{"default":false,"consent_version":1,
     "consent":"This fetches postings from a LinkedIn endpoint that LinkedIn's robots.txt and User Agreement do not permit automated access to. LinkedIn may restrict your account or IP; you alone are responsible for enabling this."},
   "autofill":{"default":false,"consent_version":1,
     "consent":"Auto-fill uses the Claude browser extension (Chrome/Edge) to type your saved answers into application forms; it never accepts terms or clicks Submit. Some sites prohibit automated entry, and you are responsible for reviewing every field and for any consequence to your accounts."},
   "ai_agents":{"default":false}}}
```

## data/settings.json (server-owned; created on first run)
```json
{"user_name":"","timezone":"UTC","tour_seen_version":0,
 "features":{"<key>":{"enabled":false}},
 "imap":{"host":"imap.gmail.com","port":993,"user":"","folder":"INBOX","interval_min":120},
 "consents":[{"feature":"linkedin_fetch","text_version":1,"enabled_at":"ISO8601"}]}
```
Secrets never live here: IMAP password comes from env `IMAP_PASSWORD` or file `data/secrets/imap_password` (0600). Never returned by any API, never exported.

## API
- `GET /api/config` -> `{"app":{...app.json minus features},"features":{key:{"enabled":bool,"needs_consent":bool,"consent":str|null,"consent_version":int|null}},"settings":{user_name,timezone,tour_seen_version,imap:{host,port,user,folder,interval_min,password_set:bool}},"tour_version":int}`
- `POST /api/settings` body any of: `{"settings":{user_name,timezone,imap:{...}}}`, `{"feature":"<key>","enabled":true|false,"consent_version":int}`, `{"tour_seen_version":int}`. Enabling a feature that has `consent` requires `consent_version` == current, else 400 `{"error":"consent required"}`; on success append to `consents`. Returns the same shape as GET /api/config.
- Feature gates enforced server-side: LinkedIn fetch returns 403 `{"error":"feature disabled: linkedin_fetch"}` when off; `GET /api/profile` (autofill facts from data/profile.json `facts`) returns 403 when autofill off; sweep run 403 when imap_sweep off.
- State-changing requests (POST/PUT/DELETE) reject a cross-site `Origin` header (allow missing Origin, or Origin host == request Host). This is CSRF protection, not login.
- All existing endpoints keep their paths.

## data/profile.json (user-editable; seeded from examples/profile.example.json)
`{"name","email","phone","location","linkedin","resume_variants":[{"name","pdf","for"}],"skills":[...],"core_skills":{...},"variant_rules":[["regex","Variant"]],"scanner":{"lanes":[...],"levels":[...],"locations":[...],"watchlist":[{"ats":"greenhouse|ashby|lever","slug":"..."}]},"sweep_noise":["regex"...],"facts":{"free-form key":"value"}}`
Example data is a fictional person "Alex Rivera", alex@example.com, 555-0100.

## Branding in JS
Boot: fetch /api/config into global `APP`. Elements with `data-brand="name|short_name|tagline|author"` get text filled; elements with `data-feature="<key>"` are hidden when that feature is off. `<title>` set from APP.app.name.
