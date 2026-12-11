# Security and privacy

Jobs HQ is built for one person on one machine.

## No login, by design

There is no login. Anyone who can reach the server can read your data and change settings, including turning features on. Login is not planned for v0.1. If you need it, open an issue and describe your setup.

## Keep it local

- Bind to 127.0.0.1 (the default, also in Docker compose).
- Never expose it to the internet: no port forwarding, no public tunnel, no reverse proxy without authentication in front of it.
- If you bind to 0.0.0.0 or a LAN address, anyone on that network can use it. Do that only on a network you fully trust.
- Cloud-hosted agents cannot reach `127.0.0.1` on your machine. That is expected.

## CSRF protection

State-changing requests (POST, PUT, DELETE) with a cross-site `Origin` header are rejected, so a web page you visit cannot silently change your data through your browser. This is not a login and does not stop other programs on your machine or network.

## What is stored

Everything is plain JSON in `data/`, not encrypted:

- Applications, notes and contacts.
- Mail thread bodies matched by the sweep.
- Your profile, including contact details and form facts.
- Cached postings and resumes.
- Prep kits and coaching items.
- Backup: Settings > Data downloads a zip of `data/` without `secrets/`, fonts and `.backups/`. It still holds all of the above, so treat it as sensitive. To restore, stop the app and unzip it into `data/`.

Use full-disk encryption and treat backups of `data/` as sensitive. `data/` and `.env` are gitignored; check before you share a repository or zip.

## Secrets

The IMAP password comes from the `IMAP_PASSWORD` environment variable or `data/secrets/imap_password` (mode 600). It is not written to `settings.json`, not returned by any API and not exported. Use an app password, not your main one.

## Mail

The sweep is read-only, enforced by the app's code (not by the provider). See [mail-setup.md](mail-setup.md).

## Third parties

- The app itself loads nothing from the internet: system fonts by default. Settings > Fonts can download the open-source fonts once from Google Fonts (one request, which shares your IP address with Google); after that they are served from `data/fonts/`.
- Board scanning calls public APIs of Greenhouse, Lever and Ashby.
- If you use an AI agent, the content it reads goes to that provider.
- Optional features can conflict with third-party terms (LinkedIn fetch, auto-fill). Consent entries are logged as "someone on this install".

## Reporting a problem

Open an issue. For something sensitive, say so without including the details and ask for a private channel.

## Using it from another machine on your network

The server only answers requests addressed to `127.0.0.1`, `localhost` or `[::1]`. This blocks DNS-rebinding pages from reading or changing your data. To reach it from another device, use an SSH tunnel (`ssh -L 8765:127.0.0.1:8765 your-server`), or list the extra host names in `HQ_ALLOWED_HOSTS` (comma separated) and bind wider at your own risk: there is no login.
