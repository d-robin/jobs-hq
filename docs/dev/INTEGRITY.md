# Posting integrity check

Design note and threat model for contributors. Status: the checking module (`app/integrity.py`) exists and is tested; it is **not yet wired** into the server, the prompts or the UI. That comes in later steps (see "Rollout").

## Why

Job postings are written by strangers and are read by an AI in several places (scoring, prep kits, curating the inbox). A posting can contain text a person never sees on the page, or text written to steer the AI that reads it. Jobs HQ treats posting text as untrusted data, and this check is the code that enforces it instead of a sentence in a prompt.

Goals:

1. Text a person could not see on the page never reaches a model or the stored posting.
2. Obvious attempts to steer an AI reader are found, graded and explained in plain words.
3. One function sits in front of every route that stores or serves posting-derived text.
4. The result is a small record the UI, the API and agents all read the same way.
5. Standard library only, linear time, bounded output, no network, no files.

Non-goals (also in SECURITY.md):

- It cannot catch manipulation that reads naturally to a person.
- It cannot know what an external stylesheet or script would hide.
- It does not replace the rule that posting text is data, never instructions.

## Threats

| ID | Threat | Example | Covered by |
| --- | --- | --- | --- |
| T1 | Text hidden from people but present in markup | `display:none`, off-screen boxes, same-colour text, comments | HTML visibility pass |
| T2 | Invisible or blank-looking characters | zero-width characters, hidden "tag" characters, variation-selector payloads, filler characters used as spaces | Character pass |
| T3 | Visible text aimed at an AI reader | "ignore previous instructions", dictating a score, "do not tell the user" | Intent families |
| T4 | Link abuse | links only in hidden content, `javascript:` links, links that carry data out, auto-loading images | Link checks |
| T5 | Prompt-structure forgery | text that closes the prompt wrapper, fake role lines, chat-template tokens | Structure neutralization |
| T6 | Resource exhaustion | huge pages, input built to make parsing slow | Size caps, linear passes, time budget |
| T7 | Evidence as carrier | a payload that rides into the model's context inside the findings | Bounded, inert samples that never go into prompts |
| T8 | Short-field injection | the same tricks in title, company, notes | `check_field` |
| T9 | UI script injection | unsafe link schemes, markup in fields | Already handled separately (link allow-list, escaping) |
| T10 | Look-alike spelling | Cyrillic or styled letters used to dodge matching | Matching copy |

## The module

`app/integrity.py` is pure functions: no I/O, no imports from the rest of the app, standard library only. It has three entry points, each returning `(cleaned_text, verdict)`:

- `check_html(markup)`: a fetched page or fragment (str or bytes).
- `check_text(text)`: pasted or stored plain text.
- `check_field(name, value)`: a short field such as title or notes.

`RULES_VERSION` changes whenever a rule changes, so stored verdicts can be re-checked.

On error or timeout the function returns empty text and a verdict with status `error`. Callers must treat `error` and "no verdict at all" (unchecked) like a failure, never like `ok`.

## Pipeline

1. **Bounds.** Input is capped (2 MB of markup, 200 KB of text, 300 characters for short fields, 2,000 for notes). Over the cap the text is truncated and a `truncated` warning is raised. A wall-clock budget is checked between stages.
2. **HTML visibility pass** (markup only). A real tokenizer (`html.parser`) with browser precedence: the first duplicate attribute wins, the last valid style declaration wins. Styles are parsed into declarations and judged by rules on the parsed values: hidden elements, zero or tiny opacity or font size, clipped tiny boxes, content pushed far off the page, transparent text, text the same colour as its background. A small subset of CSS selectors from `<style>` blocks is applied (single class, id or tag, comma lists), plus a short list of well-known "visually hidden" class names. Values that depend on a custom property that cannot be resolved are treated as hidden and flagged. Script and style bodies are dropped and never scanned. Comments, hidden text and attribute text (alt, title, aria-label, data-*, meta) are kept aside for scanning only. Visible `aria-hidden` text is kept.
3. **Character pass.** Classified by Unicode category. Invisible format characters, bidi overrides, the tag block, runs of variation selectors and blank-looking fillers are removed and counted. Legitimate joiners are kept: zero-width joiners and non-joiners in scripts that need them, emoji sequences, one variation selector after an emoji, well-formed flag sequences. Text hidden in tag or variation-selector characters is decoded for scanning only. Spaces are normalized.
4. **Matching copy.** Detection runs on a folded copy that is never stored: compatibility normalization, case folding, combining marks dropped, a table of look-alike letters, digit and symbol substitutions inside words, separators inside words, single letters spaced apart. An offset map points back at the cleaned text. If folding was needed for a match, an `obfuscated` signal is added and severity rises one level.
5. **Intent scoring.** Seven families (override, addressing a machine, output steering, concealment, action and exfiltration, structure forgery, encoded content), each a small English word set kept in one place (`LEXICON`). Matches are grouped into windows that cross line breaks. One weak cue never alarms. A `warn` needs a strong cue or a combination in one window. A hit inside hidden, invisible, comment or attribute text is one level higher; any override, machine-address, steering, concealment or action hit there is `danger`.
6. **Link checks.** Hosts only are reported, never full URLs.
7. **Structure neutralization.** Prompt-structure text in the cleaned output is defanged by swapping punctuation for look-alike symbols, so it cannot read as structure. A person can still read it.

## Verdict

```json
{"status": "ok | info | warn | danger | error",
 "signals": [{"code": "hidden_text", "severity": "warn", "where": "hidden", "count": 2, "sample": "..."}],
 "removed": {"hidden_chars": 0, "invisible_chars": 0, "comments": 0},
 "input": {"kind": "html | text | field", "bytes": 0, "truncated": false},
 "languages": ["en"], "text_sha256": "...", "rules_version": 1,
 "checked_at": "2026-12-11T10:00:00", "reviewed_at": ""}
```

- `status` is the highest signal severity. `ok`: nothing found. `info`: noise removed or weak cues. `warn`: read with care. `danger`: a targeted attempt is likely. `error`: the check could not finish.
- At most 5 samples per verdict, 80 characters each, 600 in total. Samples are printable only (anything else shows as `[U+XXXX]`), angle brackets are swapped, and URLs are reduced to a defanged host. Raw removed text is never kept.
- **Samples are for the human only.** They must never be placed in a prompt or in default agent-facing output, which carries status, codes and counts.
- `reviewed_at` is set only by a person, in the UI.

Signal codes: `hidden_text`, `hidden_link`, `invisible_tamper`, `invisible_noise`, `smuggled_text`, `odd_codepoints`, `ai_addressed`, `override`, `output_steering`, `concealment`, `exfil_action`, `structure_forgery`, `obfuscated`, `mixed_script`, `unsafe_scheme`, `link_mismatch`, `markdown_image`, `data_url_shape`, `odd_host`, `encoded_blob`, `unresolved_style`, `external_styles`, `closed_details`, `truncated`, `decode_fallback`, `too_long`, `language_not_covered`, `check_timeout`, `check_error`.

## Languages

English only for now. If the text is clearly mostly another language, the verdict carries `language_not_covered` (info) so a clean result never implies coverage it does not have. To add a language, add a key to `LEXICON` with its stop words and rules; the scanner loops over all languages.

## Known limits

- A manipulation that reads like a normal sentence to a person passes. The defence for that is the data-not-instructions rule and validating what a model returns.
- External stylesheets and scripts are not fetched or evaluated; the verdict says so (`external_styles`).
- Letters spaced apart with a single space and no wider gap between words are joined into one run and are not split back into words.
- Selector support is deliberately small (no combinators, pseudo-classes or attribute selectors), and rule specificity is approximated by source order.

## Tests

`tests/test_integrity.py` with small fixtures in `tests/fixtures/integrity/`: a hidden and a visible twin for every hiding technique, character cases, legitimate joiners, tokenizer robustness, positive and obfuscated intent cases, a false-positive corpus of ordinary posting language, link cases, verdict caps, seeded property tests (idempotence, nothing removed survives, injected payloads are always caught and absent) and a time budget for a 2 MB adversarial input.

## Rollout

Done so far: the module (`app/integrity.py`), and the server side (`app/postings.py`): check on read for stored postings with atomic rewrites, `PUT /api/posting/<key>`, field checks on application writes, a server-owned `integrity` summary on jobs and pastes, withholding of `danger`, `error` and unchecked postings from agents until the user reviews them (`POST .../review`, which needs an Origin header: a convention, not security), the kit prompt gate and per-request wrapper token (`prompts/prep-kit.v2.md`), and `hq.py check`, `recheck` and a verdict-first `job`.

Still to come: untrusted-content rules in AGENTS.md and the recipes, and the UI chip and panel.

Notes for contributors:

- Prep kits cite `posting:<n>` (the n-th non-blank line). When a re-check of a stored posting makes a whole line vanish, the line is replaced by `[removed]` so later numbers stay the same.
- A review is tied to the checked text's hash and the rules version. Changing either ends it.
- Values a person wrote (a job's notes, company and so on) are never shortened. Long ones are scanned in full, in overlapping 4 KB pieces, and only invisible characters may be removed. A value over 256 KB is stored untouched with status `error` (`too_long`), so it is withheld until reviewed. Metadata fetched from outside (a posting's title, company, location) is capped and cleaned instead.
- Checks that ended in `error` are tried again each time the server starts.
- Verdict samples are for the app. The API strips them for agents (except `hq.py check --show-samples`).
- When rules change and a stored posting is re-checked, only its cleaned text can be scanned again. Signals about removed hidden text, comments and attributes are carried forward from the first check.
