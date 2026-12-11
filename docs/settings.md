# Settings and feature flags

Open Settings in the app. Values are saved in `data/settings.json`, which the server owns. Prefer the UI or `POST /api/settings` over editing the file.

## General

| Setting | Meaning |
| --- | --- |
| `user_name` | Your name, used in the UI |
| `timezone` | IANA name such as `America/Chicago`; default `UTC` |
| `tour_seen_version` | Which version of the first-run tour you have seen |

## Fonts

Jobs HQ uses your system fonts and makes no outside requests. **Download fonts (one time)** fetches IBM Plex Sans, IBM Plex Mono and Source Serif 4 (SIL Open Font License, about 320 KB, Latin subsets) from Google Fonts into `data/fonts/` and serves them locally from then on. **Remove fonts** deletes them. With no internet access you can skip this; the app looks fine with system fonts.

## Mail (IMAP)

| Setting | Meaning |
| --- | --- |
| `host`, `port` | IMAP server and port (default `imap.gmail.com`, `993`) |
| `user` | Mailbox login |
| `folder` | Folder to read (default `INBOX`) |
| `interval_min` | Minutes between scheduled sweeps (default 120) |

The password is not a setting. See [mail-setup.md](mail-setup.md). The API only reports `password_set` as true or false.

## Feature flags

| Feature | Default | Consent notice | What it controls |
| --- | --- | --- | --- |
| `ats_scan` | on | no | Greenhouse, Lever and Ashby board scanner |
| `imap_sweep` | off | no | Read-only mail sweep |
| `linkedin_fetch` | off | yes | LinkedIn posting fetch |
| `autofill` | off | yes | Facts endpoint for browser auto-fill |
| `ai_agents` | off | no | Shows agent-related UI and hints |

The app's defaults are in `app.json`. Your choices override them in `data/settings.json`. When a feature is off, the server refuses its calls (403) and the UI hides it. A disabled feature is a hard stop, including for AI agents.

## Consent flow

Features with a consent notice (`linkedin_fetch`, `autofill`) show the notice when you switch them on. You must confirm. The request must carry the current `consent_version`, otherwise the server answers 400 `consent required`. If a notice's text changes in a later version, you are asked again.

## Consent log

Each confirmation is appended to `consents` in `data/settings.json` with the feature name, the notice version and a timestamp. Settings shows this log. Because there is no login, entries say "someone on this install", not a named person: anyone who can reach the app can change settings. See [security-privacy.md](security-privacy.md).

## Turning something off

Switch the feature off in Settings. Consent entries stay in the log as history.
