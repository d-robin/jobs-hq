# First-run tour

The tour runs once, right after the setup wizard (or after you skip setup). It has up to five stops, takes about a minute, and each stop switches to the screen it describes and lets you act on it there. Skip or Done returns you to where you started.

## Steps

1. **Make it look right (recommended).** Shown only if the fonts are not installed yet. One click downloads the app's open-source fonts (about 320 KB) once; they are then served from your machine.
2. **Your jobs.** The tracker, + Add job, pasting links into Inbox, and the prep kit on each job's Interview tab.
3. **Coaching.** Your study library for target roles and gaps; built items also appear in Prep.
4. **Inbox sweep (optional).** Read-only IMAP. **Set up mail** jumps to the IMAP settings.
5. **Optional features.** Toggles for ATS scanning (on; your own watchlist only), LinkedIn fetch, auto-fill and AI agents (off). Risky ones ask for consent first.

## Replay it

- Settings > General > Restart tour, or
- the `?` button in the header.

## When it shows again

The app stores `tour_seen_version` in `data/settings.json`. If a release raises `tour_version` in `app.json` (because the tour changed), it is shown once more.

To reset it by hand:

```bash
curl -s -X POST http://127.0.0.1:8765/api/settings \
  -H 'Content-Type: application/json' \
  -d '{"tour_seen_version":0}'
```

