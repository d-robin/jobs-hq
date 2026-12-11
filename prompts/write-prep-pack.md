# Write an interview prep pack

Purpose: build one prep pack for a job: short reading sections and a quiz. It shows up in the Prep area.

## Inputs

- `GET http://127.0.0.1:8765/api/applications/<id>`: company, role, requirements, notes, interviews.
- `GET http://127.0.0.1:8765/api/posting/<posting_key>`: posting text, if cached.
- `GET http://127.0.0.1:8765/api/packs`: existing packs, to copy the shape from.
- `data/profile.json`: the user's real background. The only source for claims about them.

## Output

Write `data/packs/<application id>.json` (the file name is the integer id). Shape:

```json
{
  "title": "Company, Role",
  "icon": "🎯",
  "for": "one line: who this pack is for",
  "sections": [
    {"id": "company", "h": "Company in 2 minutes", "group": "Know the company",
     "minutes": 3, "bullets": ["short pointer", "short pointer"]},
    {"id": "say-fit", "h": "Why me", "text": "optional paragraph",
     "say": "a line to say out loud", "avoid": "what not to say"}
  ],
  "questions": [
    {"q": "question text", "o": ["option A", "option B", "option C", "option D"],
     "a": [0], "x": "why that answer is right", "lv": 1, "s": "company"}
  ]
}
```

Section fields: `id` (unique, short), `h` (heading), optional `group`, `minutes`, `text`, `bullets`, `steps`, `say`, `avoid`, `links` (`[{"label","url"}]`), `table` (`{"cols":[...],"rows":[[...]]}`). Question fields: `q`, `o` (options), `a` (indexes of correct options), `x` (explanation), `lv` (1 to 3), `s` (section id to re-read).

## Steps

1. Read the job, posting and profile. Look at one existing pack from `/api/packs` for tone and length.
2. Write 6 to 10 sections: company, role and what they test, likely topics, the user's strongest stories, gaps and how to handle them, questions to ask them.
3. Write 10 to 20 quiz questions tied to the posting's requirements, each pointing to a section with `s`.
4. Save the file, then check that the pack appears under Prep.

## Style

Glanceable: bullets and short pointers, not full sentences or paragraphs. Plain words. No em dashes.

## Hard rules

- Use only facts from the profile and the user's documents for claims about the user. Mark anything unverified as "unverified".
- Do not invent facts about interviewers or the company. If you did not read it, do not state it.
- Do not overwrite an existing pack without asking.
