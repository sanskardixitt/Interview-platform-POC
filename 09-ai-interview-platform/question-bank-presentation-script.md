# Question Bank Design: Presentation Script

> **Use with:** [`diagrams/11-question-bank-design.excalidraw`](diagrams/11-question-bank-design.excalidraw)
> **Duration:** ~15 minutes, plus Q&A
> **Format:** every step has a **Say** part to speak aloud and **Key points** to keep on screen or in your notes.

**Running example used throughout**
- **Job:** Senior Backend Engineer at a fintech (payments) company
- **Candidate:** Aman. Resume claim: *"Migrated payment reconciliation from batch to streaming (Kafka), cutting settlement delay from 24 hours to 15 minutes."*
- **Interview:** 45 minutes, voice + scratchpad + code

---

## Step 0: Opening (30 sec)

**Say:**
> "Today I'll walk you through how our question bank works: what we measure, how we create and pick questions, and how a candidate finally gets a score. One idea frames the whole thing: our question bank is not a list of questions. It's a **measurement system**. A candidate's ability is invisible. All we can observe is how they behave in the interview. Everything in this design answers one question: how do we measure something invisible fairly and consistently?"

**Key points:**
- Question bank = measurement system, not a list
- Ability is hidden; we only observe behaviour
- Goal: fair, consistent, evidence-backed scores

---

## Step 1: The core idea, how measurement works (1 min)

*[Diagram: Section 1]*

**Say:**
> "The chain has five links. We ask a **question**. The candidate gives an **answer**, by speaking, coding or drawing. In that answer we look for specific **signals**, which are concrete things we can point to. Those signals are compared against a **rubric**, a fixed 1-to-4 scale. The result is a **competency score**, with quotes from the interview as proof.
>
> Think of it like a doctor. The disease is hidden, so the doctor looks at symptoms, runs tests, orders follow-up tests based on the results, and diagnoses using standard guidelines. For us, the competency is the disease, signals are the symptoms, questions are the tests, follow-ups are the next tests, and the rubric is the guideline."

**Key points:**
- Question → Answer → Signals → Rubric → Competency Score
- Every score is backed by quotes; no evidence means no score

---

## Step 2: Competency, *what* we measure (1 min)

**Say:**
> "A competency is an ability the job needs. It's one level above a skill. 'Knows Redis' is a skill. 'Can pick the right trade-offs in system design' is a competency. A skill is a yes or no. A competency can be measured on a scale, with evidence.
>
> For Aman's role we measure four competencies. Each one has a weight, and some are **must-haves**. If a candidate is weak on a must-have, the answer is no, whatever the total score is.
>
> Competencies live in a **global library**. 'System design: trade-offs' means the same thing for a fintech job and an e-commerce job. Only the weight changes from job to job."

| Competency | Weight | Must-have | Tested through |
|---|---|---|---|
| System design: trade-offs | 35% | Yes | Scratchpad design question |
| Backend coding | 30% | Yes | Code editor problem |
| Ownership / impact | 20% | No | Resume claim probe |
| Communication | 15% | No | Observed throughout |

**Key points:**
- Competency = ability; skill = a single piece of knowledge
- Each job gets 4–5 competencies, each with a weight and a must-have flag
- One global library, weights set per job

---

## Step 3: Rubric, *how* we measure (1.5 min)

**Say:**
> "The rubric is the ruler for a competency. We use **BARS**, which stands for behaviourally anchored rating scale. Every level describes what the candidate actually **did**, not vague words like 'good' or 'average'.
>
> Two answers to the same question show how it works. Candidate X says: 'I'll use a double-entry ledger in Postgres. Caching balances is risky because stale money data is dangerous, so balances always come from the database. If the primary fails, writes stop, so I'll add a synchronous replica and accept a bit more latency.' That's **level 4**: options compared, a choice driven by a constraint, and a failure mode raised without prompting.
>
> Candidate Y says: 'Microservices, Kafka, Redis, Kubernetes. It'll scale.' That's **level 1 to 2**: buzzwords with no reasoning.
>
> The key decision is that **the rubric belongs to the competency, not to the question.** If every question had its own ruler, we could never compare two candidates."

| Level | Anchor: System design trade-offs |
|---|---|
| 4 · Strong | Compares 2+ options · chooses based on constraints · raises failure modes unprompted |
| 3 · Solid | Correct design · explains trade-offs when asked · 1–2 gaps |
| 2 · Partial | One option only · vague trade-offs · partly recovers on follow-up |
| 1 · Weak | Buzzwords · design won't work · collapses on follow-up |

**Key points:**
- Rubric = a fixed ruler, the same for every candidate
- Levels describe observable behaviour, not opinions
- Rubrics are versioned; changing one creates a new version

---

## Step 4: Signals, the bridge between question and rubric (1 min)

**Say:**
> "The rubric tells us what level 4 means in general. **Signals** tell us what level 4 looks like **for this particular question**. For the payment ledger question, the signals are a double-entry or immutable log, choosing consistency over latency for money, idempotency on retries, and handling the primary database going down. Some signals are **core**: without them a candidate can't reach level 3. Some are **red flags**, like caching balances with no invalidation.
>
> One question can produce evidence for more than one competency. The ledger question also gives us evidence on communication. That's why signals are the most important table in the design. Without them, the question bank is just text."

**Key points:**
- Signal = a specific, observable piece of evidence with a stable ID
- Each signal maps to a competency and indicates a level
- Core signals gate the higher levels; red flags pull the score down
- Signals are the bridge: question ↔ competency

---

## Step 5: Question structure, family, version, variant (1 min)

*[Diagram: Section 2, middle column]*

**Say:**
> "A question is stored at four levels. The **family** is the idea, for example 'design a payment ledger'. The **version** is the exact content: prompt, difficulty, level, mode, duration and signals. The **variant** is the same question with a different surface: 'digital wallet' instead of 'payment ledger', with the same difficulty and the same signals. And the **asked question** is exactly what was said in one specific interview.
>
> Versions are **immutable**. Editing creates a new version. Here's why: if Aman interviews in March and we overwrite the question in April, Aman's report would show a question they never saw. If that decision is ever challenged, we'd have no evidence."

**Key points:**
- Family = idea · Version = exact content · Variant = new surface · Asked question = what was actually said
- Edits create a new version and never overwrite
- Leaks are tracked per family, scoring happens per version, rotation happens per variant

---

## Step 6: Data model at a glance (1 min)

*[Diagram: Section 2]*

**Say:**
> "The data falls into three groups. **Taxonomy and scoring**: domains, a skill tree with aliases so 'Redis' maps to caching, competencies and rubrics. **Question content**: families, immutable versions, and under each version its signals, follow-ups, variants and skills. **Runtime**: asked questions, frozen as spoken, and question stats such as exposure, real difficulty and leak status. Stats get their own table because they change after every interview, while content never changes. It all lives in one Postgres database, with row-level security, transactions and pgvector for search."

**Key points:**
- Three groups: taxonomy · content · runtime
- Columns for anything we filter or sort on; JSONB for type-specific content (test cases, constraints)
- One database: Postgres + pgvector

---

## Step 7: Question generation, where questions come from (2 min)

**Say:**
> "Questions come from four sources.
>
> **One, the bank.** These are created offline. An LLM drafts a question from a structured brief: the competency, level, difficulty, time and the rubric. Automated checks follow: schema validation, near-duplicate detection, and a bias lint. If a draft is 94% similar to an existing question, it gets flagged. Then an SME reviews it, fixes it and approves it.
>
> **Two, variants.** These are the same question with a new surface, used for rotation. If one variant leaks, we keep using the others. If the whole idea leaks, we retire the family.
>
> **Three, resume-based questions, generated at runtime.** This is our differentiator. The LLM doesn't write freely. It fills a **fixed template**. Aman's claim is '24 hours down to 15 minutes'. The template is 'metric improvement', and its signals are fixed: baseline, measurement method, personal role, and trade-off. The generated question is: 'You cut settlement delay from 24 hours to 15 minutes. What was the real bottleneck in the batch system, and how did you handle duplicate or out-of-order events after moving to streaming?' Every candidate gets a different question, but everyone is scored on the same four signals. The questions can't leak, and the scores stay comparable.
>
> **Four, gap fill.** When the bank has nothing suitable, the planner drafts a new question, and a recruiter must approve it before it's used."

**Key points:**
- Bank: LLM draft → automated checks → SME approval
- Variants: rotate surfaces to limit leaks
- Resume probes: a fixed template with fixed signals; only the wording is personalised
- Generated questions are checked: references a real claim, at most 2 sub-questions, no protected attributes
- Gap fill: needs recruiter approval

---

## Step 8: Question pickup, how the planner chooses (1.5 min)

**Say:**
> "Before the interview, the planner picks a question for each competency in three steps.
>
> **First, hard filters.** For system design we need senior level, scratchpad mode, at most 15 minutes, and difficulty around 4. The URL shortener is out because it's too easy. Chat system is out because it takes 25 minutes. Rate limiter is out because Aman saw it in an earlier round. Video feed is out because it leaked.
>
> **Second, ranking.** The survivors are ranked by semantic match with the JD, plus keyword match, minus a penalty for overuse. Payment ledger wins: the JD is fintech, and it has only been used five times. The read-heavy cache question has been used 40 times, so it drops.
>
> **Third, variant choice.** We pick the least-used variant that this company hasn't used recently. That's variant B, the digital wallet.
>
> The planner repeats this for each competency and produces a **blueprint**. A recruiter approves the blueprint, and then it's locked."

**Key points:**
- Filter: approved · level · mode · time · difficulty ±1 · not leaked · not already seen
- Rank: semantic match + keyword match − exposure penalty
- Variant: least used, not used recently by this company
- Output: a blueprint, approved by a recruiter and then locked

---

## Step 9: During the interview, adaptive follow-ups (1 min)

**Say:**
> "Follow-ups aren't a random list. Each one is triggered by a signal. Aman describes a double-entry ledger, so the core signal is present, but says nothing about idempotency. That missing signal triggers a **probe**: 'The client retried after a timeout. Will the user be charged twice?' Aman answers well, but only after being asked. Since the core signal is in place, we **challenge**: 'The primary database is down for two minutes. What happens to payments?' Aman says, 'Hmm, we'll retry?' That's a weak answer on the failure mode.
>
> The code's state machine decides which follow-up comes next. The LLM only phrases it naturally. Signal-driven follow-ups are also our strongest anti-cheating tool: an AI copilot can produce a good first answer, but it struggles to hold up through three levels of targeted questions."

**Key points:**
- Signal missing → **probe** · signal present but shallow → **challenge** · everything covered → **extend**
- Code decides the follow-up; the LLM only phrases it
- If a hint is given, the score is capped

---

## Step 10: Scoring, from answer to recommendation (2 min)

**Say:**
> "Scoring happens after the interview, in five steps.
>
> **One: find the signals.** The judge reads the transcript and marks which signals appeared, saving the exact quote and timestamp for each.
>
> **Two: match them to the rubric.** Aman's double-entry ledger was there, idempotency came only when asked, and the failure mode was weak. That matches level 3: 'correct design, trade-offs explained when asked, a few gaps'. The judge writes the evidence first and the level last. A score without a quote is rejected.
>
> **Three: two judges.** Two independent judges score each competency. If they're more than one level apart, a third judge or a human reviews it. Otherwise we take the median.
>
> **Four: weights.** Each level is multiplied by the competency's weight. Aman scores 3.10 out of 4.
>
> **Five: the must-have gate.** System design and coding are must-haves, and both are at level 3 or above, so the gate passes. The recommendation is 'lean hire', with a note to probe ownership in the next round.
>
> A human always makes the final decision. The AI provides scores, evidence and a recommendation."

| Competency | Level | Weight | Score |
|---|---|---|---|
| System design | 3 | 35% | 1.05 |
| Coding | 4 | 30% | 1.20 |
| Ownership | 2 | 20% | 0.40 |
| Communication | 3 | 15% | 0.45 |
| **Total** | | | **3.10 / 4** |

**Key points:**
- Signals + quotes → rubric level → 2 judges → weighted total → must-have gate → recommendation
- Evidence first, score last
- The judge model is different from the interviewer model, to avoid self-grading bias
- Humans make the final decision

---

## Step 11: Keeping it healthy, calibration and leaks (1 min)

*[Diagram: Section 3 cards + Section 4 lifecycle]*

**Say:**
> "Two things keep the bank healthy over time. **Calibration**: when an SME says 'difficulty 3', that's a guess. After enough interviews, the data shows how hard a question really is. If strong and weak candidates score the same on a question, it isn't measuring anything, and we retire it. **Leak control**: we track how often each question is used, overall and per company, rotate variants, and retire anything that leaks.
>
> The lifecycle runs: draft, automated checks, SME review, approval, planner selection, interview, stats, and then back to revise or retire. It's a loop, and the bank gets better with every interview."

**Key points:**
- Difficulty is measured from data, not guessed
- A question that can't separate strong from weak candidates gets retired
- Exposure is tracked overall and per company; leaked questions are retired
- Draft → Checks → Review → Approved → Planner → Interview → Stats → revise or retire

---

## Step 12: PoC scope and pitfalls (45 sec)

*[Diagram: Section 5]*

**Say:**
> "For the PoC we're building only the essentials: taxonomy, competencies and rubrics; question families with immutable versions and signals; follow-ups for missing signals; three or four resume templates; and exposure tracking. Data-driven calibration, leak-monitoring crawlers and a self-serve authoring UI come later.
>
> We're deliberately avoiding four mistakes: rubrics per question, editing approved questions in place, free-text signals without stable IDs, and putting reference answers in the interviewer's prompt."

**Key points:**
- **Now:** taxonomy · rubrics · families + versions + signals · follow-ups · resume templates · exposure tracking
- **Later:** data-driven calibration · leak crawler · authoring UI · multi-language
- **Avoid:** rubric per question · in-place edits · free-text signals · reference answers in the interviewer's prompt

---

## Step 13: Closing (20 sec)

**Say:**
> "If you remember one thing: we keep **what we measure** (the competency), **what counts as proof** (signals and rubric), and **the task that draws it out** (the question) **separate**, and signals connect them. That's what lets us personalise every interview while keeping every score fair, comparable and backed by evidence. Happy to take questions."

---

## Appendix: likely questions and short answers

**"If every candidate gets a different question, how is that fair?"**
Every candidate is scored on the same competencies, the same rubric, and for resume probes, the same fixed signals. Only the wording changes.

**"Can't the LLM just make up a bad question?"**
Bank questions go through automated checks and SME approval. Runtime questions fill a fixed template and are validated before use. Gap-fill questions need recruiter approval.

**"What if the LLM judge scores wrong?"**
Two independent judges score each competency, and disagreements go to a third judge or a human. We also check judge scores against human ratings on a golden set before any prompt or model change goes live.

**"What stops candidates from memorising questions?"**
Variants, exposure-based rotation, leak retirement, resume-based questions that are unique to each candidate, and follow-ups that a memorised answer can't survive.

**"Why Postgres and not a separate vector database?"**
The bank is 10K–100K questions. pgvector handles that easily, and keeping everything in one database gives us transactions, row-level security and a single place to back up and audit.
