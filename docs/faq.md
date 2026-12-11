# FAQ

## Does it need AI?

No. See [mode-no-ai.md](mode-no-ai.md). An agent makes some chores faster, nothing more.

## Is my data sent anywhere?

Not by the app itself. It talks to job-board APIs when the scanner runs, to your mail server when the sweep runs, and to LinkedIn only if you enable that fetch. If you use an AI agent, what the agent reads goes to its provider.

## Can I put it on a server so I can use it from my phone?

It has no login, so we do not recommend it. Do not expose it to the internet. See [security-privacy.md](security-privacy.md).

## Why no login?

It is a single-user local tool and v0.1 keeps it simple. If you want login, open an issue.

## Is it free?

Yes. It is open source under the MIT license, with no paid tier and no telemetry.

## Which languages does it support?

English only for now. Translations are on the [roadmap](../ROADMAP.md) if there is interest.

## Will an AI make things up on my resume or prep kit?

It can try, which is why Jobs HQ checks what you paste back. Every claim about you must cite a line from your own resumes, numbers must match, and requirements you do not meet are shown as gaps. Company facts without a source are marked unverified. You are still responsible for reading everything before you use it.

## Which agents work?

Only Claude Code has been tested. Others that read `AGENTS.md` may work. See [mode-ai-agent.md](mode-ai-agent.md).

## Can the sweep delete or send mail?

No. The app's code only reads. See [mail-setup.md](mail-setup.md).

## Why is LinkedIn fetch off?

LinkedIn does not permit automated access to that endpoint. Enabling it is your decision and your risk. Pasting text into the paste inbox is a safe alternative.

## Will auto-fill submit my application?

No. It stops before Submit and never accepts terms. See [autofill.md](autofill.md).

## Outlook or Microsoft 365 mail?

Not supported in v0.1, because basic-auth IMAP is generally disabled there.

## Where is my data?

In `data/` (or `DATA_DIR`). Copy that folder to back it up.

## How do I rename the app?

Edit `name`, `short_name` and `tagline` in `app.json`. See [configuration.md](configuration.md).

## How do I replay the tour?

Settings > General > Restart tour, or the `?` button. See [tour.md](tour.md).

## How do I report a bug or ask for a feature?

Open an issue. Do not paste personal data into it.
