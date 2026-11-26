# Demo Copy-Paste Kit

Everything you type during the demo, in order. Use it with [DEMO_SCRIPT_SHORT.md](DEMO_SCRIPT_SHORT.md).

**How follow-ups work here:** the follow-up you get depends on what the model reads in the answer. Look at the follow-up on screen, find its **keywords** in the tables below, and paste the matching answer.

---

## 0. Before the meeting

```powershell
cd C:\Users\sanskar\Desktop\question-generation-and-evaluation-poc
docker compose up -d app
curl http://127.0.0.1:8000/api/health
```

Open these tabs:

```text
http://127.0.0.1:8000/app/
http://127.0.0.1:8000/docs
```

**Backup interview:** before the meeting, run one full interview with candidate ID `demo-aman-backup` using every answer below. Keep its review page open in a tab.

---

## 1. Console form (Create interview)

Clicking **Use sample** fills the candidate ID and resume for you. Type the values below only if that button doesn't work.

| Field | Paste |
| --- | --- |
| Role | Select **Senior Backend Engineer, Payments** |
| Candidate ID | `demo-aman-01` |
| Resume | The text below |

**Use a new candidate ID for each run** (`demo-aman-02`, `demo-aman-03` and so on). Reusing an ID hides questions that candidate has already seen.

**Resume text:**

```text
Aman Verma (synthetic sample candidate; not a real person)
Backend Engineer, 6 years

Experience

Senior Software Engineer, PayQuick (2022 - present)
- Cut merchant settlement delay from 24 hours to 15 minutes by moving the nightly batch job to event streaming on Kafka.
- Built the refunds service in Python and FastAPI, handling 300k refunds a month.
- Reduced p99 latency of the balance API from 900 ms to 120 ms.
- On-call lead for the payments platform; ran 12 postmortems.

Software Engineer, ShopKart (2019 - 2022)
- Built order and inventory APIs in Django and PostgreSQL.
- Migrated cron jobs to Celery workers, cutting failed jobs by 70%.

Skills: Python, FastAPI, Django, PostgreSQL, Redis, Kafka, Docker, AWS
```

**Expected plan:** 3 questions (payments ledger, webhook endpoint, resume probe on the "p99 latency 900 ms → 120 ms" claim) and 2 excluded (rate limiter: leaked; URL shortener: too easy).

---

## 2. Question 1: Payments ledger (live in the meeting)

> *Design the ledger behind a payments app where users send money to each other, at a few million transfers a day…*

**Main answer (Answer A).** This one is deliberately weak: no idempotency, plus a Redis red flag.

```text
I'd model it as a double-entry ledger in Postgres: every transfer writes a debit and a credit row in one transaction, with the sender's account row locked so two concurrent transfers can't overdraw. Balances are derived from entries. For speed we'd also cache balances in Redis.
```

**Expected first follow-up:** retries / charged twice → paste **B**.

### Follow-ups for question 1

| If the follow-up mentions… | Paste |
| --- | --- |
| **retries**, **charged twice**, **duplicate check**, **two copies of the retry** | B |
| **same millisecond**, **can only afford one**, **isolation level**, **locking** | C |
| **cache**, **old value**, **balance right after a transfer** | D |
| **primary database is down**, **failover** | E |
| **500 rupees**, **auditor**, **how a balance reached its value** | F |
| **reconciliation**, **settlement file** (extend question) | G |

**B: Idempotency** (the "Prompted" moment)

```text
The client generates a request id per transfer and sends it with every retry. We store it in the transfers table with a unique constraint, inside the same transaction as the ledger entries. A retry hits the constraint and we return the original result instead of moving money again. If two copies arrive at the same moment, the unique index lets only one commit; the other gets a conflict and reads back the stored result.
```

**C: Consistency and locking**

```text
I'd use READ COMMITTED with SELECT ... FOR UPDATE on the sender's account row, and lock accounts in a fixed order by account id so two transfers between the same accounts can't deadlock. Inside the lock I check the balance and only then write the entries, so the second transfer sees the updated balance and is rejected if funds are short. The cost is that transfers from one hot account run one at a time, so throughput per account drops. For money I accept that; correctness matters more than latency.
```

**D: Stale cache (red flag)**

```text
Fair point, that would be wrong for money. The Redis value would only be used for display, never for deciding whether a transfer is allowed; that check always reads Postgres under the row lock. After the transaction commits we delete the cache key, so the next read reloads from the database. If the delete fails, a short TTL of a few seconds limits how stale it can be, and the app shows the balance from the transfer response itself.
```

**E: Database failure**

```text
Postgres runs with a synchronous standby, so a transfer is only confirmed after it's on two machines. If the primary dies, we promote the standby, which takes about 30 seconds; during that time new transfers fail fast with a retryable error instead of hanging. A transfer was either committed on both nodes or not at all, so nothing confirmed is lost. Clients retry with the same request id, so nothing is applied twice.
```

**F: Ledger detail**

```text
For 500 rupees from A to B, in one transaction I insert a transfer row with the request id, then two immutable ledger entries: minus 500 on A's account and plus 500 on B's, both pointing to that transfer. Entries are never updated or deleted; a mistake is fixed with a new reversing entry. So for an auditor, a balance is just the sum of that account's entries, and every entry links back to the transfer that caused it.
```

**G: Reconciliation (extend)**

```text
Every ledger entry already has a transfer id and the bank reference, so a daily job loads the bank's settlement file into a staging table and joins it on that reference. It flags three cases: in our ledger but not in the bank file, in the bank file but not in our ledger, and amount mismatches. Those go to a finance queue to resolve, and any fix is a new adjusting entry, never an edit. We'd alert if the unmatched total crosses a threshold.
```

**When to stop:** after 3 follow-ups (or when nothing is left to ask) the engine moves to question 2. For the meeting, **A + B is enough**. Then switch to the review window.

---

## 3. Question 2: Webhook endpoint (optional, or for the backup run)

> *Our payment provider calls our API with a webhook every time a payment's status changes…*

**Main answer: strong.** Expected result: **extend**, which shows that a strong answer gets a harder question instead of a probe.

```text
First I verify the HMAC signature header against our shared secret and reject anything that fails with 401. Each event has an id, so I insert it into a processed_events table with a unique constraint; a duplicate delivery hits the constraint and I return 200 without doing anything. I return 200 quickly and push the real work, updating the order, the email and the inventory call, onto a queue worker. Events can arrive out of order, so the order has a status state machine and I ignore a transition to an earlier state, using the provider's event timestamp.
```

**Alternative main answer: weak.** Use this instead to show a red flag on question 2.

```text
The endpoint reads the payment status from the JSON body, finds the order and marks it as paid or failed, then returns 200. It's a simple POST handler.
```

### Follow-ups for question 2

| If the follow-up mentions… | Paste |
| --- | --- |
| **down for an hour**, **replays**, **monitor** (extend question) | H |
| **anyone on the internet**, **really came from the provider**, **fake 'payment succeeded'** | I |
| **same event arrives twice**, **duplicate check stored** | J |
| **email**, **inventory service**, **slow**, **20 seconds** | K |
| **older 'payment pending'**, **which status update wins** | L |

**H: Replay after outage (extend)**

```text
The replay is safe because every event goes through the same dedupe table, so events we already processed are skipped, and the state machine ignores older statuses. The real risk is load: thousands of events at once. The endpoint only verifies, dedupes and enqueues, so it stays fast, and the queue absorbs the spike while workers drain it at a steady rate. I'd monitor queue depth and age of the oldest message, the webhook error rate, signature failures, and the count of orders stuck in pending for over 30 minutes. A reconciliation job would call the provider's API for those.
```

**I: Authenticity**

```text
The provider signs every request with HMAC-SHA256 using a shared secret. I recompute the signature over the raw request body, compare it with a constant-time compare, and also check the timestamp header is within five minutes to block replays. If it fails I return 401 and log it, and I never touch the order. For high-value orders I also re-fetch the payment status from the provider's API before marking it paid.
```

**J: Duplicates**

```text
I store the provider's event id in a processed_events table with a unique constraint, in the same transaction as the order update. If two copies arrive at once, only one insert succeeds; the other gets a conflict, and I return 200 without doing anything, so the provider stops retrying.
```

**K: Slow handler**

```text
If the handler waits on email and inventory, it can take 20 seconds. The provider then times out and retries, which creates more duplicates and load. So the endpoint only verifies, dedupes and puts a job on a queue, then returns 200 in a few milliseconds. A worker does the order update, email and inventory call with its own retries and a dead-letter queue.
```

**L: Out of order**

```text
The order has a state machine: pending, then succeeded or failed, then refunded. Each event carries the provider's timestamp, and I store the timestamp of the last applied event. An event that is older, or that would move the order backwards, like pending after succeeded, is recorded but ignored.
```

---

## 4. Question 3: Resume probe (optional, or for the backup run)

The probe asks about **"Reduced p99 latency of the balance API from 900 ms to 120 ms."** The wording changes on each run. Sometimes it wrongly mentions "streaming", which is a known issue; ignore it.

**Main answer: strong** (covers the bottleneck, measurement, personal role and trade-off). Expected result: **extend**.

```text
The balance API computed the balance by summing all ledger entries for the account on every request, so accounts with a long history were slow, up to 900 ms at p99. I found it with Datadog traces and pg_stat_statements: that SUM query was about 80% of the request time. I designed a balance snapshot table that is updated in the same transaction as each ledger write, so a read became a single-row lookup. We measured p99 in Datadog for two weeks before and after, and ran a k6 load test at the same request rate; nothing else shipped to that service in that window. I designed the snapshot schema and wrote the migration and backfill myself; a teammate ran the load tests. The trade-off is that every write now also updates the snapshot row, which adds lock contention on hot accounts, and the snapshot could drift if some code path skipped it. So I added a nightly job that compares the snapshot with the sum of entries and alerts on any difference.
```

### Follow-ups for question 3

| If the follow-up mentions… | Paste |
| --- | --- |
| **ten times better**, **what would you change next** (extend question) | M |
| **before your change**, **bottleneck**, **how did you find** | N |
| **measure**, **before and after**, **something else that changed** | O |
| **personally**, **your decision**, **alternative** | P |
| **worse or riskier**, **same trade-off** | Q |

**M: 10× better (extend)**

```text
Next I'd serve balance reads from a read replica, but read the account owner's own balance from the primary right after they make a transfer, so they never see an old value. I'd also partition the ledger table by month and archive old entries, which keeps the nightly check and backfills fast. The target would be under 20 ms p99, mostly network time.
```

**N: Baseline**

```text
Before, every request ran a SUM over all of the account's ledger entries. For a merchant with a few hundred thousand entries, that was most of the 900 ms. I didn't guess: Datadog traces showed the time was in one query, and pg_stat_statements confirmed that SUM was our top query by total time.
```

**O: Measurement**

```text
p99 latency in Datadog for the balance endpoint, two weeks before and two weeks after, at similar traffic. To isolate the change, we also ran a k6 load test at the same request rate against the old and new versions in staging, and checked that no other deploy touched that service in that window.
```

**P: Personal role**

```text
The snapshot design was my call. The alternative my lead suggested was caching the sum in Redis. I rejected it because a stale balance is a money bug, and the snapshot is updated in the same transaction, so it can never disagree with the ledger. I wrote the migration and the backfill and ran the rollout behind a flag.
```

**Q: Trade-off**

```text
Writes got slightly slower and hot merchant accounts now have lock contention on the snapshot row. There's also a drift risk if any code path writes entries without updating the snapshot. We handled that with a nightly check against the sum of entries, and only one write function is allowed to touch the ledger. Yes, I'd make the same trade-off: reads outnumber writes about 50 to 1.
```

---

## 5. Bank draft (in `/docs`)

Open `POST /api/v2/bank/drafts` → **Try it out** → paste → **Execute** (about 15 s):

```json
{ "competency": "system_design_tradeoffs", "domain": "UPI refunds", "difficulty": 3 }
```

**Other briefs**, if you want to run a second one:

```json
{ "competency": "backend_engineering", "domain": "card tokenisation", "difficulty": 3 }
```

```json
{ "competency": "ownership_impact", "domain": "fintech payments", "difficulty": 3 }
```

**Point at:** `"status": "draft"`, the `checks` list, and `automated_checks_passed`.

---

## 6. If they ask "what's the job description?"

The JD isn't typed in. It is part of the **Senior Backend Engineer, Payments** job profile in the question bank. Summary to read out:

```text
Senior Backend Engineer, Payments (synthetic). Fintech processing several million wallet and UPI payments a day. Owns the payments ledger: Python/FastAPI on PostgreSQL, correct money movement under retries and concurrency, payment provider webhooks, on-call and postmortems. Needs 5+ years backend, strong SQL/transactions, Kafka/SQS, Redis, Docker, and a record of measurable reliability or latency wins.
```
