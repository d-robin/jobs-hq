# Setup wizard

A fresh install is empty. The wizard turns your own resumes into a career history, a profile and tailored resume variants. It runs on first launch, and you can rerun it from Settings > General ("Run setup again").

## Steps

1. **Welcome.** It runs only on this machine, with no login. One click downloads the app's fonts (recommended; see [settings.md](settings.md#fonts)).
2. **Upload resumes.** PDF, DOCX, TXT or MD, up to 10 MB each. Files stay in `data/resumes/originals/` on your machine.
3. **Check the text.** The extracted text is shown with line numbers. Fix it or paste it in. PDFs need `pdftotext` or `pypdf`; without either, paste the text.
4. **Target roles.** Add the roles you want, with notes and keywords. Keywords drive the skill-gap suggestions in step 7.
5. **Build your profile.** Pick one path:
   - *Use my AI*: acknowledge the warning below, copy the prompt into your own AI, paste the JSON it returns, and validate it.
   - *I don't use AI*: fill the form by hand; your uploaded resumes become variants.
6. **Review.** Each role and achievement sits next to the resume line it came from. Edit, delete, or add your own lines (source "user"), then save.
7. **Coaching library (optional).** A refresher per target role and per skill gap: build each with your AI or use the built-in material. See [coaching.md](coaching.md).
8. **Tailored resumes (optional).** Per target role, copy the tailor prompt, paste the result, and save it as a variant.

Progress is saved. "Finish later" leaves a "Finish setup" chip on Today and Jobs that brings you back to the same step.

## Let an AI coding agent do it

Instead of clicking through the wizard, you can hand setup to an AI coding agent that runs on your machine (Claude Code, opencode, Codex or similar). Open a terminal in the repository folder, start the agent and say:

```text
Set up Jobs HQ for me. Follow AGENTS.md.
```

The same line, with a Copy button, is on the wizard's Welcome step. The agent follows the "First run" playbook in [`AGENTS.md`](../AGENTS.md) and uses [`tools/hq.py`](../tools/hq.py), a small command line over the app's API:

- **Interactive** (default): it asks one question at a time and confirms before each save.
- **Automatic**: say "just do it" and it picks sensible defaults, but it still stops to ask for your resumes, your target roles, your acceptance of the warning below, and your approval of the profile summary.

Either way it goes through the same steps as the wizard, and the same checks apply: every achievement must point at a line of your resume, and errors block saving. It never enables a feature, never records your consent without your yes in the chat, never asks for your email password, and never copies your data into the repository. Tailored resumes it writes stay "not reviewed" until you review them in the app.

You can mix the two: let the agent start, then continue in the wizard (or the other way round). Progress is shared.

## Warning

Jobs HQ only supplies prompts; whatever your AI writes is yours to check. You are responsible for making sure every resume and answer is accurate and contains no experience, skills or numbers that are not truly yours.

AI-written variants carry an "AI-generated, not reviewed" badge until you mark them reviewed. You are warned if you attach an unreviewed variant to a job. Your acknowledgement and each review are logged in Settings.

## Checks on pasted JSON

Every achievement must name a source file and line from your uploads. Missing or out-of-range sources are errors. A number in the text that is not on its source line is a warning.

## Demo data

Use "Load demo data" on an empty view to explore with fictional jobs. A banner offers "Remove demo data", which deletes only the demo rows.
