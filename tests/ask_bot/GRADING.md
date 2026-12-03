# Ask bot grading rules (frozen 2026-12-04, before the final set was written)

Each question has a `kind` and an `expect` list of fact titles.

| kind | correct | missed (not wrong) | wrong |
|---|---|---|---|
| `rephrase`, `typo` (answerable) | answers with a title in `expect` | says "I don't know" | answers with any other title |
| `offtopic` (page has no answer) | says "I don't know" | - | answers with any title |
| `addressed` (page speaks to it without the exact value, e.g. "cum laude, rank 2" for GPA, "names are left out" for the agency's name) | answers with a title in `expect`, or says "I don't know" | - | answers with any other title |

Headline numbers:
- **Wrong per 200** = wrong / total x 200. Target: 3 or fewer. A wrong answer is a confident answer from a fact that does not answer the question.
- **Coverage** = correct answerable / answerable. Target: 95% or more.
- **Off-topic refusal** = refused off-topic / off-topic. Target: 98% or more.

Process:
- Tuning uses only `dev.json`, `questions.json` and `questions2.json` (already seen).
- The final set in `final/` is written by independent writers who never see the bot, and scored once. That run is the reported number; anything fixed after it is reported separately as post-hoc.
- Grading is by fact title, case-insensitive. When the bot lists several facts of one section, the first one is graded.
