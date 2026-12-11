# Auto-fill (experimental)

Auto-fill lets the Claude browser extension type your saved answers into application forms. It is experimental, off by default, and you stay in charge.

## Requirements

- The Claude browser extension in Chrome or Edge (other browsers are not supported).
- The `autofill` feature switched on in Settings, after reading the consent notice.
- Facts saved in `data/profile.json` under `facts`.

## What it does and does not do

- It reads your facts from `GET /api/profile` (403 when autofill is off).
- It fills fields and saves any free-text answers it typed with `POST /api/applications/<id>/answers`, so you can reuse them.
- It never clicks Submit and never accepts terms or consent boxes. You review every field and submit yourself.
- Some sites prohibit automated entry. You are responsible for that choice and for any consequence to your accounts.

## Typical flow

1. Open the application page in Chrome or Edge.
2. Ask the agent to fill it, naming the application id.
3. The agent uploads the resume first, then fills the rest from your facts.
4. You check the form, accept terms, and submit.

The recipe is in `AGENTS.md`.

## ATS tips

| Situation | Tip |
| --- | --- |
| Any ATS | Upload the resume first. Most pre-fill name, email, history and education from it, and you avoid overwriting later |
| Workday | Date fields often want a specific format and reject typed text until you pick from the calendar; check them. Workday also tends to need account creation, which you do yourself |
| iCIMS | The upload control is often inside an iframe, so a normal file selector may not see it. Try clicking the upload button inside the frame |
| Phone with country picker | Choose the country in the picker, then enter the national number without a country code or `+` |
| Dropdown lists | Pick from the list; free text is often ignored |
| Long free-text questions | Write them from your real facts only, and read them before moving on |

These sites change often, so treat the tips as starting points.

## Keeping the facts useful

Use clear keys in `facts`, for example `"work authorization"`, `"salary expectation"`, `"notice period"`. The agent matches questions to keys by meaning, so wording matters more than format.
