## What and why

<!-- One or two sentences: what changes, and the problem it solves. Link the issue if there is one. -->

## How I checked it

- [ ] `python3 -m unittest discover -s tests` passes
- [ ] `bash tools/leak_check.sh` passes
- [ ] Tried it in the browser (say which screens)

## Ground rules

- [ ] Standard library only on the server; no build step for the UI
- [ ] No personal data (names, emails, companies from a real search, anything from `data/`)
- [ ] Opt-in features stay opt-in; mail access stays read-only
- [ ] Docs and `CHANGELOG.md` updated if behavior changed
