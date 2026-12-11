# Changelog

## Unreleased

- Sponsor button (GitHub Sponsors) and a Support section in the README.
- When a job reaches Offer, its panel says congratulations and offers one "say thanks" link (dismiss it once and it never returns; demo jobs never show it). Set `sponsor_url` in `app.json` to point it elsewhere, or leave it empty to hide it.
- `app.json` version is 0.2.0 (it still said 0.2.0-dev).
- Security: links on jobs (posting, apply, portal) are kept only when they are http(s); the UI renders any other link inert, so a `javascript:` or `data:` link can no longer run in the app. Request bodies are capped at 16 MB. Every response sends `nosniff`, a basic Content-Security-Policy (no framing, no plugins) and `Referrer-Policy: no-referrer`.
- README: a "See it all at a glance" section on what the screens show (interview strip, conversation per job, stage tabs, Interviews page, keyboard shortcuts, stats).

## 0.2.0 (2026-12-11)

First public release. Includes everything listed under 0.1.0, which was never published on its own.

- Agent setup: point Claude Code, opencode or Codex at the repository and say "Set up Jobs HQ for me. Follow AGENTS.md." A "First run" playbook in AGENTS.md, interactive or automatic, stops for your yes at every point that matters.
- `tools/hq.py`: a small command line over the API (doctor, start, upload, targets, prompts, validate and save, coaching, kits, fonts, finish).
- The setup wizard's Welcome step offers the agent route with a copyable line.
- Day-to-day guide in AGENTS.md: what users ask ("sweep my inbox", "score my jobs", "find new jobs", "what's next?") and how to do each. New hq.py commands: jobs, job, update, inbox, sweep, unmatched, scan, review.
- Start a board scan on demand: `POST /api/scan/run` (status at `GET /api/scan/run`).
- Demo data no longer copies the example watchlist, so loading it never scans real job boards.
- Starts empty. A setup wizard turns your own resumes (PDF, DOCX, TXT, MD) into a career history and profile, with your AI (copy-paste prompts) or by hand.
- Every AI-built achievement must cite the file and line it came from; numbers that do not match the source are flagged.
- Per-role tailored resume prompts; generated resumes are marked "AI-generated, not reviewed" until you review them.
- Responsibility notice before any generation prompt, logged in the consent log.
- New icon and wordmark (`app/brand/`). No outside requests by default: system fonts, with an optional one-time local font download in Settings.
- Interview prep kits per job: company brief, fit map (met, partial, gap) with your evidence, likely questions with outlines, reading and a quiz. Build with any AI (checked before saving: claims must exist, numbers must match, unsourced company facts marked unverified) or as a quick kit without AI. Offered when a job reaches Recruiter screen, Interviewing or Offer.
- Coaching library: refreshers per target role and per skill gap, built with your AI or from the built-in material; they appear in Prep.
- Setup is 8 steps (adds Welcome and Coaching); a "Finish setup" chip resumes it. Tour trimmed to 5 stops.
- Job panel tabs by stage, safer editing (unsaved edits are kept), live refresh of the job list.
- One-click backup (zip, without secrets). Links straight to a view, job, prep kit or setup step (#tracker/all, #job/4, #kit/4, #setup/6).
- Code of conduct, PR and feature templates, roadmap, architecture doc.
- Optional demo data with one-click removal. Salary floor is a setting (off by default).

## 0.1.0 (2026-12-10, internal)

- Application tracker with stages, notes, contacts and an email thread view.
- Posting cache and a paste inbox for roles found by hand.
- Resume variants and a match helper driven by `data/profile.json`.
- Interview prep packs and a question bank with scored attempts.
- Job board scanner for Greenhouse, Lever and Ashby (watchlist driven).
- Optional read-only IMAP mail sweep (off by default).
- Optional LinkedIn posting fetch and browser auto-fill, each with a consent step (off by default).
- Optional spreadsheet export.
- Copy auto-fill prompt button in the job panel.
- First-run tour, settings page and local HTTP API for AI agents.
- `AGENTS.md` and copy-paste agent prompts in `prompts/`.
- Local-only by design: binds to 127.0.0.1, Host and Origin checks, no login.
