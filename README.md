<h1 align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="app/brand/wordmark-dark.svg"><img src="app/brand/wordmark-light.svg" alt="Jobs HQ" height="56"></picture></h1>

<p align="center"><b>Your whole job search in one calm place: every application, every email, every interview, and the prep to walk in ready.</b></p>

<p align="center">
<a href="https://github.com/d-robin/jobs-hq/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/d-robin/jobs-hq/actions/workflows/ci.yml/badge.svg"></a>
<a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-2f5d94"></a>
<img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-2f5d94">
<img alt="Runs locally" src="https://img.shields.io/badge/runs-locally-4a5fc4">
<img alt="No account needed" src="https://img.shields.io/badge/account-not%20needed-7c5cff">
</p>

<p align="center">
<a href="#quickstart">Quickstart</a> ·
<a href="#what-it-does-for-you">Features</a> ·
<a href="#use-it-your-way">With or without AI</a> ·
<a href="#your-data-stays-yours">Privacy</a> ·
<a href="docs/README.md">Docs</a>
</p>

![Jobs HQ tracking a job search](docs/img/screenshot.png)

## Why I built this

I was applying to a lot of jobs at once and lost track of which interview was which. Finding the right email thread for each one took longer than preparing for it. I wanted one place that showed where every application stood and helped me get ready for the next conversation, so I built it, and now it is yours too.

## What it does for you

### Know where every application stands
- **One table for everything.** Status, dates, follow-ups, salary, fit and the last thing that happened, with filters and stage tabs (To apply, In progress, Closed).
- **Paste and go.** Paste links or notes into the Inbox; each new posting becomes a row and duplicates are skipped.
- **Never dig through your mailbox again.** The optional mail sweep reads your inbox (read-only) and files recruiter replies and interview invites under the right job, so each job has its own conversation thread.
- **Today view.** Upcoming interviews, follow-ups that are due and what changed recently, at a glance.

### See it all at a glance
- **Your next interviews, always on top.** A strip above every page shows each upcoming interview with a countdown ("in 2 days"). One click adds it to Google Calendar, Outlook or any calendar app (.ics); another opens the job.
- **Every email conversation inside its job.** Open a job and its Thread tab shows the whole conversation in order, with a link back to each original message. Long threads have a search box.
- **A job panel that follows the stage.** Tabs for Overview, Apply, Interview, Thread and Notes. A job you are interviewing for opens on Interview, with the next step on top ("Tue, Dec 15 2:00 PM with Maya Chen"). Click any value to edit it; unsaved edits are never lost.
- **An Interviews page.** Coming up and past rounds, a **Join** link found in the invite email, the prep kit, the conversation and the people you met, with a LinkedIn search for each.
- **"Last activity" that tells you what happened**, not just when: an email arrived, the status changed, you applied.
- **Fast by keyboard.** `j`/`k` to move, `Enter` to open, `o` to open the posting, `a` to mark applied, `s` to skip, `Ctrl/Cmd+K` to search. Select several rows to change them at once.
- **Stats**: step-to-step conversion through your pipeline, the gaps behind rejections, and the industries you applied to. Light and dark mode follow your system.

### Start from the resumes you already have
- **Upload every resume you have**, old and new (PDF, Word, text). Jobs HQ reads them and, with your AI or by hand, builds one career history.
- **Every claim is traced.** Each achievement cites the file and line it came from, and numbers that do not match your resume are flagged. Nothing gets invented quietly.
- **Tailored resumes per target role**, built only from your real achievements, flagged "not reviewed" until you check them.

### Walk into every interview prepared
- **One click when you are shortlisted.** Move a job to Recruiter screen or Interviewing and Jobs HQ offers to build a **prep kit**:
  - a company brief (facts without a source are marked *unverified*),
  - a **fit map**: each requirement marked met, partial or gap, with your evidence,
  - likely questions with answer outlines drawn from your own achievements,
  - reading from your coaching library, a quiz, and the interview logistics.
- **A coaching library for your target roles** and for the skill gaps it finds, so you can revise before the calls come in. Built-in study tracks, a glossary and timed mock quizzes are included.
- **Every round in one place**: who you met, when, notes and links, per interview.

### Find roles worth applying to
- **Board scanner** for companies on your watchlist (Greenhouse, Lever and Ashby public job boards).
- **Match and fit** scored against your own profile, with the reasons shown.
- **Saved answers** for application forms (your Facts, plus what you typed for each job), and optional auto-fill through the Claude browser extension (off by default; it never submits).

### Stay in control
- Runs on your machine. No account, no cloud, no telemetry.
- Plain JSON files you can read, back up (one click) and take with you. Export to a spreadsheet too (with the optional `openpyxl`).
- A guided setup and a one-minute tour you can replay.

<table>
<tr>
<td width="50%"><img src="docs/img/prep-kit.png" alt="An interview prep kit with a fit map"><br><sub>A prep kit: fit map, likely questions and reading, built from your own career history.</sub></td>
<td width="50%"><img src="docs/img/setup.png" alt="The setup wizard reviewing claims against resume lines"><br><sub>Setup: every claim sits next to the resume line it came from.</sub></td>
</tr>
</table>

## Use it your way

| | No AI | Any AI chat (copy and paste) | An AI agent |
|---|---|---|---|
| Track jobs, stages, interviews | ✓ | ✓ | ✓ |
| Build your profile from resumes | Simple form | Paste the prompt, paste the answer back | Agent runs setup for you, asking before each save |
| Prep kit for an interview | Quick kit from your history and the posting | Full kit, checked before saving | Full kit, checked before saving |
| Coaching library | Built-in study tracks | Tailored to your roles and gaps | Tailored to your roles and gaps |
| Keep the tracker current | Paste links and notes | Same | Agent curates the inbox and scores jobs |

Works with ChatGPT, Claude, Gemini or any capable model for copy and paste, and with agents such as Claude Code or opencode (see [AGENTS.md](AGENTS.md)). The mail sweep and board scanner run on their own, no AI needed.

**About AI output:** Jobs HQ only supplies the prompts. Whatever an AI writes is yours to check: you are responsible for making sure every resume and answer is accurate and contains nothing that is not truly yours. The checks above help; they do not replace your review.

## Quickstart

With Docker (Compose 2.24 or newer):

```bash
git clone https://github.com/d-robin/jobs-hq.git
cd jobs-hq
cp .env.example .env
mkdir -p data
docker compose up -d
```

On macOS or Linux, set `UID` and `GID` in `.env` to the output of `id -u` and `id -g`, so the files in `data/` belong to you.

Or with Python 3.11+ and nothing else to install:

```bash
python3 app/server.py
```

Open http://127.0.0.1:8765. The setup wizard starts: upload your resumes, name the roles you want, and you are tracking in minutes. Want to look around first? Press **Load demo data** on the empty Jobs page (and **Remove demo data** when you are done).

Or let your AI coding agent do the whole setup. In the `jobs-hq` folder, start Claude Code, opencode or Codex and say:

```text
Set up Jobs HQ for me. Follow AGENTS.md.
```

It starts the app, asks for your resumes and target roles, shows you the responsibility notice, builds and checks your profile, and saves nothing about you without your yes. It never turns on a feature or asks for a password. See [agent setup](docs/onboarding.md#let-an-ai-coding-agent-do-it).

More: [quickstart](docs/quickstart.md) · [setup](docs/onboarding.md) · [prep kits](docs/prep-kits.md) · [coaching](docs/coaching.md) · [mail sweep](docs/mail-setup.md) · [all docs](docs/README.md)

## Your data stays yours

- Everything lives in `data/` on your machine as plain JSON. Back it up from Settings > Data.
- The server listens on 127.0.0.1 only and checks Host and Origin headers. The page loads nothing from the internet (fonts are an optional one-time download).
- No login, by design: it is a single-user tool for your own computer. Never expose its port to the internet. Want login for a home server? [Open an issue](https://github.com/d-robin/jobs-hq/issues).
- Mail access is read-only by code: it never deletes, moves, flags, drafts or sends.
- Anything that talks to a third party is off until you turn it on, and your consent is logged.

Details: [security and privacy](docs/security-privacy.md) · [architecture](docs/architecture.md) · [SECURITY.md](SECURITY.md)

## Disclaimer

Not affiliated with, endorsed by, or sponsored by LinkedIn, Anthropic, Google, OpenAI or any applicant tracking system vendor. Names are used only to describe compatibility.

Optional features such as the LinkedIn posting fetch and form auto-fill are off by default and may conflict with third-party terms of service. You alone decide whether to enable them and are responsible for any consequence to your accounts, IP address or other property.

Provided under the MIT license "as is", without warranty of any kind.

## Contributing

Issues and pull requests are welcome, especially from people in the middle of a job search: you know what hurts. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md), and see the [roadmap](ROADMAP.md). Keep personal data out of issues and commits.

## Support

**Did it help you land a job?** Congratulations! Jobs HQ is free and always will be. If it made your search easier and you'd like to say thanks, you can [sponsor the project](https://github.com/sponsors/d-robin). A star, or an issue telling what worked for you, helps too.

## License

MIT. See [LICENSE](LICENSE).

<sub>Made by Robin D · <a href="docs/about-the-author.md">about the author</a> · <a href="https://github.com/sponsors/d-robin">sponsor this project</a></sub>
