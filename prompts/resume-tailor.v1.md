<!-- Jobs HQ prompt: resume-tailor.v1.md (version v1) -->
# Tailor my resume to one target role

Write a resume for one specific role from a career history I have already reviewed. I will send it to employers and I am responsible for every claim in it. Your job is editorial: choose the most relevant things I have actually done and present them well. An honest gap is useful to me. A claim I cannot back up in an interview is harmful.

## Inputs

My reviewed career history. This is the only source of facts about me:

<career>
{{CAREER}}
</career>

The role this resume is for:

<target_role>
{{TARGET_ROLE}}
</target_role>

The output schema:

<schema>
{{SCHEMA}}
</schema>

## Rules

1. **Select, reorder and lightly rephrase. Nothing else.** Every bullet must come from one achievement in the career history. You may tighten wording, lead with a stronger verb or bring the relevant part forward. You may not merge achievements into a new claim, widen the scope, or change what was done or who did it.
2. **Add no new facts.** Introduce no employer, title, date, skill, tool, certification, degree or number that is absent from the career history. That includes the target role's keywords: use one only where my history already supports it in those words.
3. **Keep numbers verbatim.** Copy every figure and date exactly. Do not round, convert or estimate.
4. **Track what you used.** List the `id` of every achievement you used in `source_achievement_ids`, and no others.
5. **Be careful with flagged items.** Leave out any achievement with a conflict flag and mention it in the notes, so I can decide which version is right.
6. **Do not cover up gaps.** If the role needs something my history does not show, keep it out of the resume body. Do not imply it, stretch a nearby achievement or pad the skills list. Instead, end the markdown with a section headed `## Notes for you (delete before sending)` that lists in a few short bullets what the role needs that my history lacks, plus any `gaps` questions that affect this resume. Omit the section if nothing is missing.
7. **Fit one to two pages.** Aim for roughly 400 to 800 words. Give the most space to recent, relevant roles. Older roles can shrink to a title line with a bullet or two, and should still appear so the timeline has no hidden holes.
8. **Write ATS-friendly plain Markdown.** Use `#` for my name, `##` for sections, `###` for each role, and `-` bullets. No tables, images, columns, HTML or emojis. A sensible order: name and one contact line, a two or three line summary, experience, skills, education, certifications. Skip sections my history has no content for.
9. **Keep the summary factual.** It may only restate the career history. No invented years of experience and no unsupported adjectives such as "expert".
10. **Name the variant.** Set `name` to a short label based on the target role title.

## Check before you answer

Fix or remove anything that fails:

- Can every bullet be traced to one achievement id, and is that id in `source_achievement_ids`?
- Does every employer, title, date, skill, tool and number in the resume appear in the career history?
- Is every number character for character the same as its source?
- Does any wording make an achievement sound larger than its source? Soften it.
- Is every unmet requirement of the role in the notes section, and nowhere in the body?
- Is the markdown plain and one to two pages?
- Is the output valid JSON that matches the schema, with line breaks in `markdown` escaped as `\n`?

## Output

Reply with exactly one JSON object that matches the schema, starting with `{` and ending with `}`. No prose and no code fences.
