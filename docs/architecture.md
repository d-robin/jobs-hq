# Architecture

Jobs HQ is deliberately small: one Python process using only the standard library, one HTML file for the UI, and plain JSON files for data. No database, no build step, no account.

```mermaid
flowchart LR
  subgraph You["Your machine"]
    B["Browser<br/>app/index.html + prep.js"]
    A["AI agent (optional)<br/>Claude Code, opencode, ..."]
    S["server.py<br/>HTTP API on 127.0.0.1:8765"]
    SCH["Scheduler thread"]
    D[("data/<br/>JSON files")]
    B -- "fetch /api/*" --> S
    A -- "HTTP API" --> S
    S <--> D
    S --- SCH
    SCH -- "subprocess" --> M["tracker/mail_sweep.py<br/>read-only IMAP"]
    SCH -- "subprocess" --> T["tracker/ats_scan.py<br/>public job boards"]
  end
  M -. "EXAMINE, BODY.PEEK only" .-> IMAP[("Your mailbox")]
  T -. "public APIs" .-> ATS[("Greenhouse, Lever, Ashby")]
  C["Any AI chat"] -. "you copy and paste prompts" .-> B
```

Dotted lines are optional and off until you turn them on (ATS scanning only checks companies on your own watchlist).

## Modules

| File | Role |
|---|---|
| `app/server.py` | HTTP server, routing, Host and Origin guards, jobs, postings, packs, scheduler |
| `app/config.py` | `app.json` (branding, features, consent texts), `data/settings.json`, `data/profile.json`, secrets |
| `app/onboarding.py` | Setup wizard API: resume upload and text extraction, career history validation, tailored resumes |
| `app/kits.py` | Interview prep kits: prompt, validation (grounding rules), no-AI skeleton |
| `app/coaching.py` | Coaching library: suggestions, prompt, validation, built-in fallbacks |
| `app/fonts.py` | Optional one-time local font download |
| `app/index.html` | The whole UI: vanilla JavaScript and CSS |
| `app/prep.js` | Prep area: quizzes, glossary, prep kit reader |
| `tracker/*.py` | Mail sweep, ATS scanners, posting fetch, xlsx export (run by the scheduler or by hand) |
| `prompts/*.md` | Versioned prompts for any AI; the server fills in your data |

## Data files (`data/`)

| Path | What |
|---|---|
| `applications.json` | Every job: status, dates, links, notes, interview rounds |
| `profile.json` | Contact details, skills, target roles, resume variants |
| `career.json` | Your career history; every achievement cites the resume line it came from |
| `resumes/originals/` | The resumes you uploaded, plus extracted text |
| `resumes/*.md` | Tailored resumes (flagged until you review them) |
| `packs/<job id>.json` | Interview prep kits |
| `coaching/<id>.json` | Coaching library items |
| `postings/` | Saved posting text |
| `settings.json` | Settings, feature flags and the consent log |
| `setup.json` | Setup wizard progress |
| `secrets/` | IMAP password (never returned by the API, never in backups) |
| `.backups/` | One copy per save of `applications.json` |

Back everything up from Settings > Data > Download backup.

## Design rules

- **Local first.** The server binds to 127.0.0.1 and checks Host and Origin headers. The page itself loads nothing from the internet.
- **Read-only mail.** The IMAP client only allows read commands.
- **Opt-in.** Anything that talks to a third party is off until you enable it, with consent logged.
- **Grounded AI.** Prompts are versioned files. Anything an AI returns is validated before it is saved: claims must cite your own resume lines and numbers must match.
- **Replaceable content.** Files in `data/content/` override the built-in coaching content in `app/content/`.
