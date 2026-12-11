# Quickstart

## With Docker

```bash
git clone https://github.com/d-robin/jobs-hq.git
cd jobs-hq
cp .env.example .env
docker compose up -d
```

Open http://127.0.0.1:8765. The compose file publishes the port on 127.0.0.1 only. Your data is stored in `data/` next to the code and survives restarts and upgrades.

Stop it with:

```bash
docker compose down
```

## Without Docker

You need Python 3.11 or newer. The server uses only the standard library.

```bash
python3 app/server.py
```

Optional, for spreadsheet export:

```bash
pip install openpyxl
```

To keep data somewhere else, set `DATA_DIR`:

```bash
DATA_DIR=$HOME/jobs-hq-data python3 app/server.py
```

## First run

Jobs HQ starts empty: no sample person, no sample jobs.

1. The setup wizard opens. Upload your resumes, check the text, list the roles you want, then build your profile with your own AI or by hand. See [onboarding.md](onboarding.md). You can skip it and run it later from Settings > General > Run setup again.
2. The first-run tour follows. You can replay it later (see [tour.md](tour.md)).
3. Open Settings and set your name, timezone and (optionally) a salary floor.
4. Add your first job, or paste a posting into the paste inbox.

## Try it with demo data

Press **Load demo data** on the empty Jobs or Today page to look around with fictional jobs. A banner stays on screen while demo data is loaded; **Remove demo data** deletes only those jobs and keeps everything you added.

## Optional features

Off by default: mail sweep ([mail-setup.md](mail-setup.md)), LinkedIn fetch ([scanners.md](scanners.md)), auto-fill ([autofill.md](autofill.md)), AI agent integration ([mode-ai-agent.md](mode-ai-agent.md)). Turn them on in Settings. Features with a consent notice ask you to confirm first.

## Next

- [mode-no-ai.md](mode-no-ai.md) or [mode-ai-agent.md](mode-ai-agent.md)
- [security-privacy.md](security-privacy.md): read this before changing how the server is bound

## With an AI coding agent

Clone the repository, open a terminal in it, start Claude Code, opencode or Codex, and say "Set up Jobs HQ for me. Follow AGENTS.md." The agent starts the app and walks you through setup. See [onboarding.md](onboarding.md#let-an-ai-coding-agent-do-it).
