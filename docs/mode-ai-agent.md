# Using Jobs HQ with an AI agent

Jobs HQ has an HTTP API and an `AGENTS.md` file that tells an agent how to use it and what it must never do. You can run any agent that can read files and make HTTP calls to localhost.

## Status of agent support

Only Claude Code has been tested so far. The other setups below follow each tool's documented conventions but have not been verified by the author. Reports and fixes are welcome as issues or pull requests.

## Claude Code

1. Start Jobs HQ (see [quickstart.md](quickstart.md)).
2. In Settings, turn on "AI agents" (feature `ai_agents`).
3. Open a terminal in the repository folder and run `claude`.

Claude Code reads `CLAUDE.md`, which points to `AGENTS.md`. Then ask in plain words, for example:

```text
Assess the posting in my paste inbox against my profile and tell me which resume variant to use.
```

## opencode and other agent CLIs

Many tools read `AGENTS.md` directly (opencode and Codex document this). Start the tool in the repository folder. If yours does not pick it up, tell it once:

```text
Read AGENTS.md in this folder and follow it. The app runs at http://127.0.0.1:8765.
```

## Any other agent

Give it two things: the contents of `AGENTS.md`, and network access to http://127.0.0.1:8765 from the machine it runs on. Agents that run in a cloud sandbox cannot reach your localhost, and you should not expose the app to the internet to fix that (see [security-privacy.md](security-privacy.md)).

## Setting up with an agent

Ask your agent: "Set up Jobs HQ for me. Follow AGENTS.md." It follows the "First run" playbook in `AGENTS.md` using `tools/hq.py`. See [onboarding.md](onboarding.md#let-an-ai-coding-agent-do-it). Setup works whether or not the "AI agents" feature is on; that toggle only adds agent hints to the interface.

`tools/hq.py` is also handy by hand: `python3 tools/hq.py doctor` shows what is installed, whether the server is up and where setup stands.

## What agents are good for here

- Scoring and summarizing postings against `data/profile.json`.
- Cleaning up the paste inbox.
- Matching unmatched sweep mail to applications.
- Writing interview prep packs.
- Auto-fill with the Claude browser extension (see [autofill.md](autofill.md)).

Ready-to-paste prompts for each of these are in [`prompts/`](../prompts/README.md). An automatic runner for them is planned for v0.2.

## Rules the agent must follow

Mail is read-only. It must never submit a form or accept terms. It must not overclaim your experience. If a feature is off, it must not work around that. These rules are written in `AGENTS.md`, but an agent can make mistakes: review what it saves.

## Privacy note

Whatever the agent reads (postings, profile, mail threads) is sent to that agent's provider under its terms. Check them before you point an agent at your mail.
