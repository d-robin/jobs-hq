# Mail sweep setup

The sweep reads a mailbox over IMAP and files job-related mail under the matching application. It is off by default (feature `imap_sweep`).

## Read-only is enforced by the app

The sweep only reads. The app's code never deletes, moves, flags, drafts or sends mail. This is not provided by your mail provider: an app password can usually do more than reading, so the guarantee comes from this code and you can verify it in `tracker/`. If you want a provider-level guarantee, use a dedicated mailbox or a forwarding address.

## Settings

In Settings, under Mail, set:

| Field | Example |
| --- | --- |
| Host | `imap.gmail.com` |
| Port | `993` |
| User | your full email address |
| Folder | `INBOX` |
| Interval (minutes) | `120` |

Then enable the "Mail sweep" feature. Use "Sweep now" for a manual run.

## App passwords

Most providers need an app password, not your normal password, and two-step verification turned on first.

| Provider | Host | Help page |
| --- | --- | --- |
| Gmail | `imap.gmail.com` | https://support.google.com/accounts/answer/185833 |
| Fastmail | `imap.fastmail.com` | https://www.fastmail.help/hc/en-us/articles/360058752854 |
| iCloud Mail | `imap.mail.me.com` | https://support.apple.com/102654 |
| Yahoo Mail | `imap.mail.yahoo.com` | https://help.yahoo.com/kb/SLN15241.html |

Provider pages move. If a link is gone, search for "app password" on the provider's help site. Gmail also requires IMAP to be enabled in its settings.

Microsoft 365 and Outlook.com have mostly disabled basic-auth IMAP, so they are not supported in v0.1.

## Where the password goes

Choose one. The password is never stored in `data/settings.json` and never returned by the API.

Environment variable, in `.env`:

```bash
IMAP_PASSWORD=your-app-password
```

Or a file:

```bash
mkdir -p data/secrets
printf '%s' 'your-app-password' > data/secrets/imap_password
chmod 600 data/secrets/imap_password
```

Restart the app after changing `.env`:

```bash
docker compose up -d
```

## What gets stored

Matched mail is saved as plain JSON in `data/applications.json` (the thread), including bodies. Unmatched mail goes to the sweep state file. See [security-privacy.md](security-privacy.md).

## Reducing noise

Add regular expressions to `sweep_noise` in `data/profile.json` to drop newsletters and job alerts.

## Troubleshooting

- "Authentication failed": use an app password, not your login password.
- Nothing matched: check the unmatched list at `GET /api/sweep` or in the UI, and attach by hand.
- The feature is off: sweep runs return 403 until `imap_sweep` is enabled.
