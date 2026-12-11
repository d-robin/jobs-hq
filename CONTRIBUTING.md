# Contributing

Issues and pull requests are welcome. For bigger changes, open an issue first.

## Run it

```bash
python3 app/server.py        # Python 3.11+, then open http://127.0.0.1:8765
```

Or `docker compose up -d`. Data goes in `data/` (gitignored).

## Check before a PR

```bash
python3 -m unittest discover -s tests
bash tools/leak_check.sh
```

The leak check looks for personal data and secrets in tracked files. Run both.

## Ground rules

- The server is standard library only. Do not add dependencies (`openpyxl` stays optional).
- The UI is one file, `app/index.html`, in vanilla JavaScript. No build step.
- No personal data in PRs: no real names, emails, companies from your search, or contents of `data/`. Use the demo data in `examples/`.
- Keep opt-in features opt-in, and keep mail access read-only.

## Style

- Plain, direct prose. No em dashes (use commas, colons or parentheses). Do not overclaim.
- Match the surrounding code. Small, focused changes.
- Update the docs when behavior changes, and add a line to `CHANGELOG.md`.
