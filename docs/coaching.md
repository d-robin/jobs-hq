# Coaching library

The coaching library holds study material for the roles you want and the skills you lack. Each item is a track in Prep, with a short lesson and a quiz, so there is no separate reader.

## What it suggests

- **One item per target role** in your profile.
- **Gaps**: keywords you gave your target roles that appear nowhere in your achievements or skills. At most 8. Add keywords in setup (step 4) to get better suggestions.

Suggestions you have already built are hidden. Open the Coaching page from the sidebar to see them.

## Two ways to build an item

1. **Build with my AI.** Acknowledge the warning, copy the prompt, paste the JSON your AI returns, and validate. The lesson needs 2 to 15 headings with text. Questions need 2 to 6 options and a correct answer. Source links must start with http or https.
2. **Use built-in material.** No AI. Jobs HQ links the built-in Prep tracks whose name or text mention your topic. If none match, it says so and you can use your AI instead.

## Honesty

AI-written study material can be wrong. Every save shows this warning: check facts before relying on it. Open the listed sources and confirm anything you will repeat in an interview.

## Status

- **Built**: lesson and quiz saved. It appears in Prep.
- **Built-in material**: links only. It does not add a new track.
- **Out of date**: your profile changed after the item was built. It still works.

Rebuild or delete an item at any time.

## Where it is stored

One JSON file per item in `data/coaching/`. Your career summary sent in the prompt contains titles, skills and one line per role, with no contact details. Prep kits can recommend items from the library in their "Read next" section, see [prep kits](prep-kits.md).
