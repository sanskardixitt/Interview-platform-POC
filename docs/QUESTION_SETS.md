# Question sets from a JD

Upload a job description, and the model suggests about 50 questions split into interview sections. A recruiter reviews them and keeps at least 20 that cover every section. For each candidate, the approved questions are ranked against the resume, and the best fits become the interview, in text or voice.

Open it from the console (**New from JD**), or go to `/app/sets/new`.

```
JD (paste / .pdf / .md / .txt)
  │  1 LLM call     analyze_jd: role, level, 5-7 sections, each with a weight and a JD quote
  ▼
Sections ──► ~50 slots split by weight (largest remainder, at least 4 per section)
  │  1 LLM call per section  generate_section → code checks every question
  ▼
Review (recruiter)  select / edit;  rule: ≥ 20 selected AND ≥ 1 from every section
  │  approve
  ▼
Signals  LLM writes 4-5 signals + an extend question per selected question, in batches of 4
  │       validated with the same rules as the reviewed bank
  ▼
Ready ──► Match resume  1 LLM call: score 0-3 per question + resume quote → code verifies the quote
  │        recommend: best fit per section first, then the best of the rest
  ▼
Interview  the chosen questions run through the same follow-up engine (text or voice)
```

## What code checks (the model only proposes)

| Stage | Check | On failure |
| --- | --- | --- |
| Sections | Each section's `jd_quote` must be found in the JD. | Flagged in the UI. |
| Questions | Protected attributes (age, religion, caste, …). | Dropped. |
| Questions | Near-duplicate of any earlier question (≥ 82% similar). | Dropped. |
| Questions | Too long, not a question, more than 2 sub-questions. | Kept, with a warning badge. |
| Questions | `jd_quote` not found in the JD. | Kept, flagged "JD quote not found". |
| Questions | A section comes back short. | One retry, told which questions were rejected and why. |
| Recruiter edit | Protected attributes or empty text. | Rejected (422). |
| Recruiter edit | Text changed. | Old signals cleared, so they are rewritten for the new wording. |
| Signals | ≥ 2 core, 1 red flag, unique ids, probes that don't contain their own leak terms, no protected attributes, an extend question. | One retry. Still failing: that question is skipped in interviews and shown in red. |
| Resume match | A score of 2-3 needs a resume quote found in the resume. | Capped at 1. No quote, no credit. |
| Resume match | The model call fails. | Keyword-overlap ranking, labelled "Keyword fallback". |

The JD and resume are untrusted input. Every prompt says so and wraps them in tags. All model output is parsed against a schema before any code uses it.

## Why it's built this way

- **One call per section, not one call for 50 questions.** Each call stays well inside output limits and free-tier rate limits. One bad call costs one section, not the whole set. The UI fills in as sections finish.
- **Background jobs with saved progress.** Generation and signal writing run after the API has already answered `202 Accepted`. Progress is committed after every section, and the page polls every 2 seconds. If the server restarts mid-job, the set shows as stalled after 15 minutes, and **Retry** continues from the last finished section. Finished sections are never redone (tested).
- **Signals only for the selected 20.** About 30 fewer LLM calls than writing them for all 50, and the recruiter's wording edits come first.
- **Resume match is stored.** Each match is a `resume_matches` row, and the interview records `match_id`. The plan shows the fit score, quote and reason for every chosen question, and the questions not chosen are listed with their scores. This supports later audits ("why did this candidate get this question?").
- **Balanced plan.** The recommendation takes the best-fitting question from each section first, then fills the remaining slots with the best of the rest. The recruiter can change the picks before creating the interview.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v2/documents/text` | .txt / .md / .pdf → text (3 MB max; scanned PDFs are rejected with "paste it instead"). |
| POST | `/api/v2/question-sets` | `{jd_text, title?, level?}` → 202. The background job starts. |
| GET | `/api/v2/question-sets[/{id}]` | List, or one set with its progress, sections, suggestions, selection rules and model-call log. |
| PATCH | `/api/v2/question-sets/{id}/suggestions/{sid}` | `{selected?, text?}`. Only allowed while the set is in review. |
| POST | `/api/v2/question-sets/{id}/approve` | Checks the rules (422 lists what's missing) → 202, then signals are written. |
| POST | `/api/v2/question-sets/{id}/reopen` | Back to review. |
| POST | `/api/v2/question-sets/{id}/retry` | Resume a failed or stalled job. |
| POST | `/api/v2/question-sets/{id}/match` | `{resume_text, question_count}` → ranked list and recommended ids. |
| POST | `/api/v2/question-sets/{id}/interviews` | `{candidate_id, suggestion_ids, match_id?}` → an interview session (same shape as `/sessions`). |

New tables: `question_sets`, `question_suggestions`, `resume_matches` (migration `20261125_0005`).

Config: `QUESTION_SET_MIN_SELECTED` (default 20).

## Limits

- Suggested questions are not yet promoted into the reviewed JSON bank (`question_bank/`). An "export approved questions as bank drafts" step is the natural next one.
- Selection, matching and interview creation have no recruiter auth, like the rest of the recruiter API in this POC.
- Resume matching does not check candidate history. A repeat candidate can get a question they have already seen in an earlier interview from the same set.

## Live check

```powershell
docker compose cp scripts/question_set_smoke.py app:/app/scripts/question_set_smoke.py
docker compose exec -e PYTHONPATH=/app app python scripts/question_set_smoke.py
```
