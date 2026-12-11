# Configuration

Four places hold configuration.

| File | Owner | Purpose |
| --- | --- | --- |
| `app.json` | the project | Branding, version, feature defaults |
| `data/settings.json` | the server | Your settings, feature on/off, consent log |
| `data/profile.json` | you | Your facts, resume variants, scanner watchlist |
| `.env` and `data/secrets/` | you | Environment variables and secrets |

## app.json

Branding and defaults. Renaming the app is a one-file change: edit `name`, `short_name` and `tagline` here. The UI reads them from `GET /api/config`.

```json
{"name": "Jobs HQ", "short_name": "HQ", "tagline": "Your job search, run like a project.",
 "author": "Robin D", "author_url": "docs/about-the-author.md", "repo_url": "",
 "version": "0.1.0", "tour_version": 1,
 "features": {"ats_scan": {"default": true}, "imap_sweep": {"default": false}}}
```

The full file also lists `linkedin_fetch`, `autofill` and `ai_agents`, with consent text for the first two. Changing consent text without raising its `consent_version` is not recommended.

## data/settings.json

Created on first run. Keys: `user_name`, `timezone`, `tour_seen_version`, `features`, `imap`, `consents`. Change it through Settings. See [settings.md](settings.md).

## data/profile.json

Written empty on first run and filled by the setup wizard ([onboarding.md](onboarding.md)); you can also edit it by hand. Fields:

| Field | Meaning |
| --- | --- |
| `name`, `email`, `phone`, `location`, `linkedin` | Contact details |
| `resume_variants` | List of `{name, pdf, for}`: your resume versions and what each is for |
| `skills`, `core_skills` | Used to match postings |
| `variant_rules` | `[["regex", "Variant name"]]`: title pattern to variant |
| `scanner` | `lanes`, `levels`, `locations`, `watchlist` (see [scanners.md](scanners.md)) |
| `sweep_noise` | Regexes for mail to ignore |
| `facts` | Free-form key/value answers for forms (see [autofill.md](autofill.md)) |

Everything an AI agent says about you should trace back to this file.

## Environment variables

Set in `.env` (Docker reads it) or the shell.

| Variable | Meaning |
| --- | --- |
| `DATA_DIR` | Where data lives; default `<repo>/data` |
| `IMAP_PASSWORD` | Mail password or app password (alternative to `data/secrets/imap_password`) |

See `.env.example` for any other values and their defaults.

## Backups

The server keeps automatic backups in `data/.backups/`. Copy the whole `data/` folder to back up everything.
