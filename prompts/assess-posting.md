# Assess a posting

Purpose: give a fit verdict for one job, a 0-100 match score with a one-line reason, the real gaps, and the resume variant to use. Save it on the application.

## Inputs

- `GET http://127.0.0.1:8765/api/applications/<id>`: the job (company, role, `posting_key`, `requirements`, notes).
- `GET http://127.0.0.1:8765/api/posting/<posting_key>`: cached posting text, if there is one. Otherwise use the pasted text or `url`.
- `data/profile.json`: the only source of truth about the user. Read `resume_variants`, `variant_rules`, `skills`, `facts`.

## Steps

1. Read the job and the posting text. Read the profile.
2. List what the posting requires. Mark each item as shown in the profile, partly shown, or missing.
3. Pick the resume variant from `resume_variants` (use `variant_rules` as a hint). Use the exact `name`.
4. Score 0-100 for how well the profile fits. Write one line saying why (under 140 characters).
5. Write the gaps: skills or levels the profile does not show. Say so plainly if there are none.
6. Choose `fit`: a short verdict such as `Strong`, `Maybe` or `Not fit`.

## Output

```bash
curl -s -X PUT http://127.0.0.1:8765/api/applications/<id> \
  -H 'Content-Type: application/json' \
  -d '{"fit":"Maybe","match":72,"match_why":"one line","gaps":"missing X; Y is thin","variant":"<variant name>"}'
```

Only these fields change: `fit`, `match`, `match_why`, `gaps`, `variant`. Leave `status` alone. Tell the user the verdict in two or three sentences.

## Hard rules

- Use only facts in `data/profile.json` and the user's own documents. If a skill is not there, it is a gap.
- Do not change `status`, dates or contacts.
- No em dashes in anything you write.
