# Security

## Threat model

Jobs HQ is a single-user tool that runs on your own machine. It has no login, by design: the only intended client is a browser or agent on the same computer.

- The server binds to 127.0.0.1. Do not expose it to the internet or a shared network. If you bind it wider, anyone who can reach the port can read and change your data.
- It checks the `Host` header against an allowlist, and the `Origin` header on POST, PUT and DELETE, to defend against DNS rebinding and cross-site request forgery from web pages you visit. If you reach it under another name (a reverse proxy, for example), add the host to `HQ_ALLOWED_HOSTS`.
- IMAP credentials are read only from the `IMAP_PASSWORD` environment variable or `data/secrets/imap_password` (set it to mode 600). The password is never returned by the API, never logged and never exported.
- Mail access is read-only by code. The sweep fetches and files messages; it never deletes, moves, flags, drafts or sends.
- Features that touch third parties (IMAP sweep, LinkedIn fetch, auto-fill) are opt-in. Turning one on records your consent, with the consent text version and time, in `data/settings.json`.
- Your data is plain JSON in `data/`. Protect that folder like any personal file. Agents you connect can read whatever the API returns.

- AI output is untrusted. Pasted JSON is parsed, validated and size-limited before it is saved, and resume or posting text is passed to prompts as data. Nothing an AI returns is executed.
- The page loads nothing from the internet. Fonts are optional and, once downloaded, served locally.
- Backups (Settings > Data) contain your personal data but never `data/secrets/`. Store them like the data folder itself.

Out of scope: multi-user access, authentication, and hosting the app for others.

## Reporting a vulnerability

Please use GitHub private vulnerability reporting: open the repository's Security tab and choose "Report a vulnerability". Do not post details in a public issue. Include the version, steps to reproduce and the impact. This is a hobby project, so fixes are best effort.
