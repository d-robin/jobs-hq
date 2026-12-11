# Curate the paste inbox

Purpose: turn items the user pasted into the inbox into tracker rows, without duplicates.

## Inputs

- `GET http://127.0.0.1:8765/api/paste-inbox`: `{"items":[{id, text, status, created_rows, ...}]}`. Work on items with `status` `pending`.
- `GET http://127.0.0.1:8765/api/state`: existing applications, for duplicate checks.

## Steps

1. For each pending item, mark it started: `POST /api/paste-inbox/<item id>/processing`.
2. Read the item text. Extract company, role, location, comp (if stated) and link for each job. One item can hold several jobs.
3. Check `/api/state` for the same company and role, or the same link. Skip duplicates and say which row they match.
4. Items may already have stub rows (`created_rows`). If so, update those rows instead of creating new ones.
5. Create each new job: `POST /api/applications` with `{"company":"...","role":"...","location":"...","url":"...","status":"To apply","source":"paste inbox"}`.
6. Update an existing stub: `PUT /api/applications/<id>` with the fields you filled in.
7. When every job in the item is handled, mark it: `POST /api/paste-inbox/<item id>/done`. If you could not finish, `POST /api/paste-inbox/<item id>/pending` and say why.

## Output

A short list for the user: rows created, rows updated, duplicates skipped, items left pending and why.

## Hard rules

- Ask the user about anything ambiguous. Do not guess a company or role.
- Do not score or assess here (use assess-posting.md for that).
- Do not delete rows or items. Never touch email.
- No em dashes in anything you write.
