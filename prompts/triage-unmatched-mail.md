# Triage unmatched mail

Purpose: file mail the sweep could not match to a job, and clear the list. Mail is read-only: you never change the mailbox.

## Inputs

- `GET http://127.0.0.1:8765/api/sweep`: read `unmatched` (each has `msg_id`, sender, subject, date and a snippet).
- `GET http://127.0.0.1:8765/api/state`: applications, to match by company, sender domain and subject.
- `data/profile.json`: `sweep_noise` (regexes the sweep already ignores).

## Steps

1. List the unmatched messages.
2. For each, find the application it belongs to: company name in subject or body, sender domain, role title, a thread reference.
3. If you are sure, attach it: `POST /api/applications/<id>/messages` with `{"messages":[<the message object as it appears in unmatched>]}`.
4. Then clear it from the list: `POST /api/sweep` with `{"resolve_unmatched":["<msg_id>"]}`.
5. If it is noise (newsletters, job alerts), do not clear it yet. Propose a regex for `sweep_noise` in `data/profile.json` and ask the user first.
6. If you are not sure, leave it in the list and say why.

To undo a wrong attach: `POST /api/applications/<id>/messages/remove` with `{"msg_ids":["<msg_id>"]}`.

## Output

Counts of filed, left, and proposed-as-noise messages, with one line per filed message (which job, why).

## Hard rules

- Never delete, move, flag, draft or send email. No IMAP calls of your own.
- Never file on a guess. Leaving a message is always safe.
- Do not edit `data/settings.json`. Change `sweep_noise` only after the user agrees.
- No em dashes in anything you write.
