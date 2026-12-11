# Prep kits

A prep kit is a study pack for one job. It opens in the same reader as other interview packs, so you can mark sections read and take the quiz.

## What a kit contains

- **Your interview**: the next round and who it is with, plus earlier rounds.
- **Company brief**: short facts, each with a source.
- **Fit map**: each requirement from the posting marked met, partial or gap, with the achievements from your profile that back it.
- **Likely questions**: each with a short outline and the evidence you would use.
- **Read next**: items from your [coaching library](coaching.md).
- **Quiz**: optional multiple-choice questions.

A kit needs your profile first (see the [setup wizard](onboarding.md)). Find it on the job's Interview tab.

## Three ways to build one

1. **Build with my AI.** Acknowledge the warning, copy the prompt into your own AI, paste the JSON back, and press Validate. Errors block saving. Warnings do not.
2. **Agent.** An AI agent can read the prompt from `GET /api/packs/<id>/prompt` and post the kit to `POST /api/packs/<id>`. See [AGENTS.md](../AGENTS.md).
3. **Quick kit (no AI).** The server matches the posting's requirements to your achievements by shared words and picks 8 stock questions. It works offline and gives the same result every time. It is a starting point: the company brief is empty and the quiz is blank.

## Honesty rules

- Every claim must point to an achievement in your profile. An unknown id is an error.
- A requirement marked gap cannot cite a claim. A met or partial row must cite one.
- A number in an answer outline that is not in the cited claim gets a warning.
- The kit is AI output and you are responsible for it. Do not say anything in an interview that is not true.

## Unverified

A company fact is checked against its source. A source must be a line number in the saved posting (`posting:<n>`) or a link that already appears on the job. Anything else is saved as **unverified** and shows "(unverified)" in the reader. The job row counts them. Check each one yourself before you rely on it.

## Stale

A kit remembers a fingerprint of your profile. If you change your profile afterward, the kit shows "Out of date". It still works. Rebuild it when you have time.

## Delete and backup

Delete removes the kit's pack file. Kits are plain files in `data/packs/`, included in the [backup](security-privacy.md).
