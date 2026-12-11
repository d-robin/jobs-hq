# Auto-fill an application

Purpose: fill an application form from the user's saved facts, then stop and hand back. Needs the Claude browser extension (Chrome or Edge only) and the autofill feature turned on in Settings.

## Check first

`GET http://127.0.0.1:8765/api/config`: `features.autofill.enabled` must be true. If it is not, stop and tell the user to turn it on in Settings. Do not work around it.

## Inputs

- `GET http://127.0.0.1:8765/api/applications/<id>`: company, role, `apply_url` (else `url`, else `portal_url`), `variant`.
- `GET http://127.0.0.1:8765/api/profile`: name, email, phone, location, linkedin and `facts`. Fill only from these.
- The resume file for the job's variant: `data/resumes/<pdf>` (the variant's `pdf` from `GET /api/state` `resumes`).

## Steps

1. Open the apply URL in the browser.
2. Upload the resume first, so the site pre-fills fields.
3. Fill every remaining field you can from the profile facts. Phone fields with a country picker take the national number only (no country code).
4. For anything the facts do not cover, leave it blank and list it for the user at the end.
5. Save each free-text answer you typed: `POST /api/applications/<id>/answers` with `{"answers":[{"q":"question text","a":"answer text"}]}`.
6. Stop. Tell the user what you filled, what is blank, and what needs their decision.

## Hard rules

- Never accept terms, consent or attestation boxes.
- Never click Submit (or Apply, Send, Finish). The user does that.
- Do not type into a field the user may be editing. Do not invent facts, salary figures or dates.
- Do not enter passwords or create accounts.
- No em dashes in anything you write.
