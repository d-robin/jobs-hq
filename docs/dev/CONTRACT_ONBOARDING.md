# v0.2 onboarding contract (backend, frontend, prompts)

Goal: a fresh install starts EMPTY (no demo seeding). A setup wizard turns the user's own resumes into a career history and profile with AI prompts (or by hand), then helps build per-role resume variants. The user is responsible for AI output; every AI claim must trace to a line in their own resume text.

## Files (all under DATA_DIR, gitignored)
- `resumes/originals/<file>` uploaded untouched; `resumes/originals/<file>.txt` extracted or pasted text (UTF-8, the source of line numbers).
- `setup.json`: `{"step":1-6,"done":bool,"skipped":bool,"path":"ai|manual|null","updated_at":ISO}`
- `career.json`: `{"roles":[{"id","company","title","start","end","location","achievements":[{"id","text","source":{"file","line"},"verbatim":bool,"flags":[]}]}],"education":[],"certifications":[],"skills":[],"gaps":[{"question","context"}],"contact":{"name","email","phone","location","linkedin"}}`
- `profile.json` gains `target_roles:[{"id","title","notes","keywords":[]}]`; `resume_variants[]` items gain `target_role_id, ai_generated, prompt_version, generated_at, source_achievement_ids, reviewed_by_user, reviewed_at, file` (file = `resumes/<slug>.md` for generated variants).
- `.demo` marker file when demo data is loaded. Demo applications carry `"demo": true`.
- First run with no profile.json writes an EMPTY profile (no example person): `{"name":"","email":"","phone":"","location":"","linkedin":"","resume_variants":[],"skills":[],"core_skills":{},"variant_rules":[],"target_roles":[],"scanner":{"lanes":[],"levels":[],"locations":[],"watchlist":[]},"sweep_noise":[],"facts":{}}`. No applications seeded.

## API (JSON; state-changing routes keep the Host/Origin guards)
- `GET /api/setup` -> `{"state":setup.json,"originals":[{"name","size","ext","chars","extract":"docx|txt|pdftotext|pypdf|none"}],"target_roles":[...],"career":bool,"demo":bool,"pdf_extract":"pdftotext|pypdf|none"}`
- `POST /api/setup/state` body = partial setup.json fields -> returns GET /api/setup.
- `POST /api/setup/upload` `{"name","data_b64"}` (max 10 MB; ext pdf|docx|txt|md) -> `{"file":{...entry}}`. DOCX text via zipfile + xml.etree (paragraphs from word/document.xml); PDF via `pdftotext -layout` if on PATH, else `pypdf` if importable, else extract "none" and empty text (UI asks the user to paste). Safe filenames only (strip paths, keep [A-Za-z0-9._ -]).
- `DELETE /api/setup/originals/<name>` removes the file and its .txt.
- `GET /api/setup/originals/<name>/text` -> `{"text","lines":int}`; `PUT` same path `{"text"}` saves edited/pasted text.
- `POST /api/setup/targets` `{"target_roles":[{"title","notes","keywords"}]}` -> assigns ids `r1..`, saves to profile.json, returns them.
- `GET /api/setup/prompt?kind=profile` -> `{"prompt","prompt_version"}`: fills `prompts/profile-builder.v1.md` placeholders `{{RESUMES}}` (each file as `=== FILE: <name> ===` then lines prefixed `<n>| `), `{{TARGET_ROLES}}`, `{{SCHEMA}}` (the career.json schema above, as JSON).
- `GET /api/setup/prompt?kind=tailor&role=<id>` -> fills `prompts/resume-tailor.v1.md`: `{{CAREER}}` (career.json), `{{TARGET_ROLE}}` (the role object), `{{SCHEMA}}` (`{"name","markdown","source_achievement_ids":[]}`).
  prompt_version = the `vN` in the file name. Prompt files may be missing at first: return 503 with an error message.
- `POST /api/setup/career` `{"career":{...},"save":bool}` -> `{"ok","errors":[],"warnings":[],"career":normalized}`. Errors: not an object, missing roles array, achievement without source, source.file not an uploaded original (other than "user"), line out of range. Warnings: achievement text with a number not found verbatim on its source line, gaps present. Assign missing ids (`role-1`, `a-1-1`). With save true and no errors: write career.json, merge contact into profile.json (only fill empty fields), union skills.
- `GET /api/career` -> career.json or `{}`.
- `POST /api/setup/variant` `{"target_role_id","name","markdown","source_achievement_ids","prompt_version"}` -> writes `resumes/<slug>.md`, appends to profile.resume_variants with ai_generated true, reviewed_by_user false; rejects source ids not in career.json (error), returns the variant.
- `POST /api/setup/variant-from-original` `{"original","name","for"}` -> manual path: registers the original file as a variant (ai_generated false, reviewed_by_user true, pdf=original name if .pdf).
- `POST /api/variants/<name>/reviewed` -> sets reviewed_by_user true + reviewed_at; appends consent `{"feature":"variant_reviewed","variant":name,"enabled_at"}`.
- `POST /api/settings` also accepts `{"ack":"ai_content_responsibility","prompt_version":"v1"}` -> appends consent `{"feature":"ai_content_responsibility","text_version":prompt_version,"enabled_at"}`; returns config.
- `POST /api/demo/load` -> loads examples/demo/applications.json (each tagged demo true, appended with fresh ids) and, only if profile.json is empty, examples/profile.example.json marked `"demo":true`; writes `.demo`. `POST /api/demo/remove` -> removes demo-tagged applications, resets profile to empty if it is still the demo profile, deletes `.demo`.
- `GET /api/config` adds `"setup":{"done":bool,"skipped":bool,"demo":bool}`.

## Warning text (exact)
"Jobs HQ only supplies prompts; whatever your AI writes is yours to check. You are responsible for making sure every resume and answer is accurate and contains no experience, skills or numbers that are not truly yours."
Shown: wizard step 4 (checkbox gates the copy/send buttons, acknowledgement logged), a one-line reminder before every later prompt copy, an "AI-generated, not reviewed" badge on variants until marked reviewed, and a warning when an unreviewed variant is attached to a job.

## Wizard (frontend) steps
1 Upload resumes; 2 Check extracted text (edit or paste); 3 Target roles (free text plus title chips); 4 Build profile: choose "Use my AI" (warning, copy prompt, paste JSON back, validate) or "I don't use AI" (manual form: contact, skills, roles; originals become variants); 5 Review (each role and achievement shown next to its source line; edit, delete, add own lines with source "user"; Save); 6 Tailored resumes (per target role: copy tailor prompt, paste result, save as variant; skippable). Resumable from setup.json. Order on first run: wizard first, then the tour. Settings > General gets "Run setup again". Empty Today/Jobs views show "Start setup" and "Load demo data"; a banner shows while demo data is loaded, with "Remove demo data".
