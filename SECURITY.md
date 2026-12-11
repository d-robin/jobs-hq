# Security

## Threat model

Jobs HQ is a single-user tool that runs on your own machine. It has no login, by design: the only intended client is a browser or agent on the same computer.

- The server binds to 127.0.0.1. Do not expose it to the internet or a shared network. If you bind it wider, anyone who can reach the port can read and change your data.
- It checks the `Host` header against an allowlist, and the `Origin` header on POST, PUT and DELETE, to defend against DNS rebinding and cross-site request forgery from web pages you visit. If you reach it under another name (a reverse proxy, for example), add the host to `HQ_ALLOWED_HOSTS`.
- IMAP credentials are read only from the `IMAP_PASSWORD` environment variable or `data/secrets/imap_password` (set it to mode 600). The password is never returned by the API, never logged and never exported.
- Mail access is read-only by code. The sweep fetches and files messages; it never deletes, moves, flags, drafts or sends.
- Features that touch third parties (IMAP sweep, LinkedIn fetch, auto-fill) are opt-in. Turning one on records your consent, with the consent text version and time, in `data/settings.json`.
- Your data is plain JSON in `data/`. Protect that folder like any personal file. Agents you connect can read whatever the API returns.

- AI output is untrusted. Pasted JSON is parsed, validated and size-limited before it is saved. Nothing an AI returns is executed.
- Posting text is untrusted too. Links saved on a job must be http or https, request bodies are size-capped and responses carry basic security headers. Stored postings, pasted text and short fields now pass through a posting integrity check ([docs/dev/INTEGRITY.md](docs/dev/INTEGRITY.md)): text a person could not see on the page and invisible characters are removed, text aimed at an AI reader is flagged, and each posting, job and paste carries a short verdict. If the verdict is `danger` or `error`, or there is none, the API withholds the posting text from agents and refuses to build a prep kit prompt until you review it in the app; a `warn` is passed on with the flag. The review is a convention (the app has no login), and it ends if the text or the rules change.
- The check cannot catch manipulation that reads naturally to a person, it cannot know what an external stylesheet would hide, and it covers English only (other languages are reported as not covered). It does not replace the rule that posting text is data, never instructions. Agent recipes and the UI do not use the verdict yet; that comes in a later step.
- The page loads nothing from the internet. Fonts are optional and, once downloaded, served locally.
- Backups (Settings > Data) contain your personal data but never `data/secrets/`. Store them like the data folder itself.

Out of scope: multi-user access, authentication, and hosting the app for others.

## Reporting a vulnerability

Please use GitHub private vulnerability reporting: open the repository's Security tab and choose "Report a vulnerability". Do not post details in a public issue. Include the version, steps to reproduce and the impact. This is a hobby project, so fixes are best effort.
