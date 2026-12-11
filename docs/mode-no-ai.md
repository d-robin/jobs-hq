# Using Jobs HQ without AI

Jobs HQ is a normal local web app. You do not need an AI agent, an API key or an account.

## What works and what you lose

| Area | Without AI | What you lose compared with an agent |
| --- | --- | --- |
| Tracking applications | Fully works: add, edit, stages, notes, contacts | Nothing |
| Paste inbox | You add each posting by hand | Automatic cleanup and duplicate checks |
| Posting match | Resume variant suggestion from your `variant_rules` regexes and skill matching | Written fit analysis, 0-100 score reasoning, gap lists |
| Board scanner | Works (Greenhouse, Lever, Ashby) and queues leads for you to import or skip | Automatic triage of leads |
| Mail sweep | Works (IMAP, read-only) and files mail that matches an application | Matching the "unmatched" list |
| Interview prep | Question bank, scored attempts, packs you write yourself | Tailored prep packs written for you |
| Auto-fill | Not available (needs the Claude extension) | Form filling from your saved facts |
| Spreadsheet export | Works with `openpyxl` | Nothing |

## A simple routine

1. Check the scanner leads and import the ones you like.
2. Paste anything you found elsewhere into the paste inbox, then add it as an application.
3. Run the mail sweep (if enabled) and file any unmatched mail by hand.
4. Update stages and notes after each contact.
5. Use the Prep area before interviews.

## Tuning it by hand

The `variant_rules` list in `data/profile.json` maps role-title patterns to resume variants. The `sweep_noise` list drops mail you never want to see. Both are plain regular expressions, see [configuration.md](configuration.md).

## Adding AI later

Nothing in your data changes. Turn on "AI agents" in Settings and follow [mode-ai-agent.md](mode-ai-agent.md).
