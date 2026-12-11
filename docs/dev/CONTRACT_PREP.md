# Contract: prep kits, coaching library, setup reorder (v0.2)

Shared by the backend builder (app/server.py, new app/kits.py, app/coaching.py, tests, docs) and the frontend builder (app/index.html, app/prep.js). Prompts live in prompts/ (written separately). Follow this exactly; note deviations in your report.

Ground rules (same as onboarding): stdlib only; all routes behind the existing Host/Origin guards; every write is atomic (write temp then os.replace); no em dashes in UI text or docs; AI output is the user's responsibility (reuse consent `ai_content_responsibility`: the UI must have the ack before any "Copy prompt").

## 1. Prep kit (per job)

Stored at `DATA_DIR/packs/<job id>.json`, the existing pack file, so the existing 🎯 reader and quiz keep working. The server adds kit fields AND derives `sections` and `questions` for the reader.

### 1.1 What the AI (or agent) returns: `KIT_SCHEMA`

```json
{
  "schema_version": 1,
  "company_brief": [{"text": "", "source": "posting:12 | https://... | none"}],
  "fit_map": [{"requirement": "", "posting_ref": "posting:7 | job | none", "claim_ids": ["a-1-2"], "status": "met|partial|gap"}],
  "questions": [{"q": "", "type": "behavioral|technical|role|company", "outline": ["short pointer"], "claim_ids": ["a-1-2"]}],
  "reading": [{"library_id": "", "why": ""}],
  "quiz": [{"q": "", "o": ["", "", "", ""], "a": [0], "x": "why", "lv": 1}]
}
```

### 1.2 Validation (`kits.validate(job, kit)` returns errors, warnings, normalized)

Errors (block save):
- not an object; any list field not a list; schema_version not 1.
- a `claim_ids` entry not an achievement id in career.json.
- fit_map status not met|partial|gap; met or partial with no claim_ids; gap with claim_ids.
- quiz item: `o` length 2 to 6, `a` a non-empty list of valid indices, `lv` in 1..3 (default 1).
- more than 40 fit rows, 30 questions, 30 quiz items, 20 brief items (size guard).

Warnings (save allowed; shown to the user):
- company_brief item whose source is not `posting:<n>` with n within the posting's line count, and not an http(s) URL that appears in the job record (url, apply_url, portal_url, notes): normalized with `"unverified": true`.
- a number token (`\d[\d,.]*%?`) in a question outline that is not in any cited claim's text: "number not in your claims".
- `reading.library_id` not in the coaching library: dropped with a warning.
- fit_map with zero `gap` rows when the posting has more than 8 requirement lines: "no gaps listed; check honestly".

### 1.3 Saved file (server builds this)

```json
{
  "title": "<company>, <role>", "icon": "🎯", "for": "Interview prep for <role>",
  "kit": { ...normalized KIT_SCHEMA... },
  "generated_by": "paste|agent|manual", "generated_at": "ISO", "prompt_version": "v1|manual",
  "career_hash": "first 12 hex of sha256(career.json bytes)",
  "logistics": {"interview_at": "", "interview_with": "", "rounds": [ {at, with, notes} ]},
  "sections": [...derived...], "questions": [...kit.quiz...]
}
```

Derived `sections` (existing reader shape: id, h, group, minutes, bullets, text, say, avoid):
1. group "Logistics": id `logistics`, h "Your interview", bullets: next round time and who, then each past round one line.
2. group "Know the company": id `company`, h "Company brief", bullets: each brief text, prefixed "(unverified) " when unverified.
3. group "Why you fit": id `fit`, h "Fit map", bullets: "Met: <req>. Evidence: <claim text>" / "Partial: ..." / "Gap: <req>. Prepare an honest answer: what you know, how you would close it."
4. group "Likely questions": one section per question, id `q<n>`, h = q, bullets = outline, then "Evidence: <claim text>" per claim id.
5. group "Read next" (only if reading not empty): id `reading`, h "From your coaching library", bullets "<title>: <why>".

### 1.4 No-AI quick kit (`kits.skeleton(job)`, generated_by "manual")

Deterministic, no network:
- requirements = posting digest requirements (+ preferred), else the job's `requirements` text split on lines/semicolons, else the job's `skills`; max 15.
- fit: tokenize requirement and each achievement text (lowercase words of 4+ letters minus a small stopword list); overlap >= 2 is met, 1 is partial, 0 is gap; claim_ids = best 1 to 2 achievements.
- questions: from `app/content/kit_questions.json` (new; 12 generic behavioral and role questions, each with `tags` and an `outline` template), pick 8; claim_ids = top matched achievements; outline gets one bullet "Use: <claim text>" per claim.
- company_brief: empty, plus one item `{"text":"Add 3 facts about the company from its site or the posting.","source":"none"}` (unverified).
- reading: coaching items whose target matches the job's role words, max 3.
- quiz: empty list.

### 1.5 Status

`career_hash` mismatch with the current career.json means stale. `GET /api/packs` (existing) adds per pack: `kit` (bool, has kit fields), `stale` (bool), `unverified` (count), `generated_by`.

### 1.6 API

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | /api/packs/<id>/prompt | | `{prompt, prompt_version}`; 404 unknown job; 409 `{"error":"build your profile first"}` without career.json; 503 if prompts/prep-kit.v1.md missing |
| POST | /api/packs/<id> | `{kit, save: bool, generated_by: "paste"|"agent"}` | `{errors, warnings, pack?}`; saves only when save and no errors |
| POST | /api/packs/<id>/skeleton | `{}` | `{pack, warnings}`; 409 without career.json |
| DELETE | /api/packs/<id> | | `{ok:true}` |

Prompt placeholders (single-pass fill, like onboarding): `{{JOB}}` (JSON: company, role, location, status, interview_at, interview_with, interviews, notes, url), `{{POSTING}}` (numbered `<n>| text` lines from the saved posting text, or "(no posting text saved)"), `{{CAREER}}` (career.json), `{{LIBRARY}}` (JSON list of `{id, title, kind, target}`), `{{SCHEMA}}` (KIT_SCHEMA).

## 2. Coaching library

Each item is a Prep track, so it appears in the Prep area with lessons and quizzes, no new reader.

Stored at `DATA_DIR/coaching/<id>.json`; id = `role-<target_role id>` or `gap-<slug>`:

```json
{"id": "role-r1", "kind": "role|gap", "target": "Senior Data Engineer", "name": "Refresher: Senior Data Engineer",
 "icon": "📘", "for": "one line", "lesson": [["heading", "paragraph"]], "questions": [{"q":"","o":[],"a":[0],"x":"","lv":1}],
 "sources": [{"title": "", "url": "https://..."}],
 "generated_by": "paste|agent|generic", "generated_at": "ISO", "prompt_version": "v1|generic", "career_hash": "..."}
```

`COACH_SCHEMA` (what the AI returns): `{"schema_version":1, "for":"", "lesson":[["",""]], "questions":[...], "sources":[{"title":"","url":""}]}`.
Validation errors: lesson 2 to 15 pairs of non-empty strings; questions valid like quiz (max 40); source urls http(s) only. Warning always: "AI-written study material: check facts before relying on it."

Suggestions (what to build):
- one per target role in profile.target_roles (kind role, target = title);
- gaps: keywords from target roles' `keywords` that appear in no achievement text and no skill (case-insensitive), max 8 (kind gap, target = keyword). Job-title words were dropped: too noisy.

`generic` items (no AI): the built-in tracks from app/content/prep.json whose name or lesson text contains the target's words; the item stores `{"links": ["<track id>", ...]}` instead of lesson/questions and is shown as "Using built-in material".

API:

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | /api/coaching | | `{items: [{id, kind, target, name, status: "built"|"generic", stale, generated_at}], suggestions: [{id, kind, target, why}]}` (suggestions exclude ids already built) |
| GET | /api/coaching/prompt?kind=&target= | | `{prompt, prompt_version}`; 503 if prompts/coaching.v1.md missing |
| POST | /api/coaching | `{kind, target, content, save}` | `{errors, warnings, item?}` |
| POST | /api/coaching/generic | `{kind, target}` | `{item}` |
| DELETE | /api/coaching/<id> | | `{ok:true}` |

Prompt placeholders: `{{KIND}}`, `{{TARGET}}`, `{{CAREER_SUMMARY}}` (titles, skills, one line per role; no contact data), `{{SCHEMA}}`.

`/api/prep` (existing) appends built coaching items to `tracks` (generic ones are not appended; they point at existing tracks).

## 3. Backup

`GET /api/backup` streams a zip of DATA_DIR excluding `secrets/`, `fonts/`, `.backups/`, `*.tmp`; filename `<short_name>-backup-<YYYY-MM-DD>.zip`. Restore is documented (stop the app, unzip into data/), not an endpoint.

## 4. Setup and tour (frontend)

Wizard becomes 8 steps (setup.json `step` 1 to 8; old values above 3 map +1 on load):
1. **Welcome**: runs locally, no login, keep it off the internet; "Make it look right (recommended)" font download (same as the tour step today); Start.
2. Upload resumes. 3. Check text. 4. Target roles. 5. Build profile. 6. Review.
7. **Coaching library** (skippable): a card per suggestion with "Build with my AI" (copy prompt, paste JSON, validate, save) or "Use built-in material"; "Skip for now".
8. Tailored resumes.

"Finish later" anywhere leaves a dismissible chip on Today and Jobs: "Finish setup (step N of 8)" that reopens the wizard at N.

Tour (tour_version 3), shown after the wizard closes: 4 stops:
1. **Fonts** only when not installed (dynamic skip).
2. **Your jobs**: the table, + Add job, Inbox paste; "Each job has an Interview tab with a prep kit".
3. **Coaching**: the new sidebar item; built items also appear in Prep.
4. **Inbox sweep** with "Set up mail".
5. **Optional features** toggles (current last step).

## 5. UI surfaces (frontend)

- **Interview tab, "Prep kit" card**:
  - no kit: buttons "Build with my AI" (ack gate, copy prompt, paste box, Validate shows errors and warnings, Save), "Quick kit (no AI)", short line on what a kit contains.
  - kit: "Open prep kit" (🎯 reader), Rebuild (same two paths), Delete; badges "Out of date" when stale and "<n> unverified company facts".
  - banner at the top of the Interview tab when status is Recruiter screen, Interviewing or Offer and there is no kit: "You are shortlisted. Build your prep kit."
- **Job row chip**: "Kit" small chip when a kit exists (reuse IV_PACKS where it fits).
- **Coaching page** (new sidebar item under Library, view id `coaching`):
  - header line: what it is; "Built items also appear in Prep".
  - "Suggested" card grid (role and gap cards) with the two build paths; "Your library" grid with status (Built, Built-in material, Out of date), Open (goes to the Prep track), Rebuild, Delete.
  - empty state when nothing exists and setup skipped: "Build your coaching library" button.
- **Settings > Data**: "Download backup (zip)" link to /api/backup.

## 6. Tests (backend)

kits: prompt 409 without career, 200 with placeholders filled; validate errors (bad claim id, gap with claims, met without claims, bad quiz index); warnings (unverified source, number not in claims, unknown library id); save writes sections in the derived order; skeleton deterministic for a fixed job and career (met/partial/gap counts); stale flips after career changes; delete. coaching: suggestions from targets and gap keywords; prompt 200/503; save validation; generic links; /api/prep includes built items. backup: zip lists files and excludes secrets/.
