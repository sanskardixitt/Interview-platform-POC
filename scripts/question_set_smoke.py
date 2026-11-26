"""Live end-to-end run of the JD question-set flow against the configured LLM.

    docker compose exec app python scripts/question_set_smoke.py

JD -> ~50 suggestions -> select 20 across sections -> signals -> match the sample
resume -> create an interview. Prints timings, drops and the ranking.
"""

import itertools
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000/api/v2"
ROOT = Path(__file__).resolve().parents[1]


def wait(c: httpx.Client, sid: str, until: set[str], limit_s: int = 900) -> dict:
    start, last = time.time(), ""
    while time.time() - start < limit_s:
        qs = c.get(f"{BASE}/question-sets/{sid}").json()
        msg = f"{qs['status']}: {qs['progress'].get('message')} ({qs['progress'].get('done')}/{qs['progress'].get('total')})"
        if msg != last:
            print(f"  [{time.time() - start:5.0f}s] {msg}", flush=True)
            last = msg
        if qs["status"] in until:
            return qs
        time.sleep(3)
    sys.exit("timed out")


def main() -> None:
    c = httpx.Client(timeout=120)
    jd = (ROOT / "sample_data/jd_senior_backend_fintech.md").read_text(encoding="utf-8")
    resume = (ROOT / "sample_data/resume_aman.md").read_text(encoding="utf-8")

    t0 = time.time()
    sid = c.post(f"{BASE}/question-sets", json={"jd_text": jd}).json()["id"]
    print("set", sid)
    qs = wait(c, sid, {"review", "failed"})
    print(f"\nGenerated in {time.time() - t0:.0f}s: {qs['title']} ({qs['level']}), {len(qs['suggestions'])} questions")
    print("usage:", qs["llm_usage"])
    for s in qs["sections"]:
        print(f"\n## {s['label']} [{s['competency']}] weight {s['weight']} -> {s['total']}/{s['target']}"
              f" | JD quote verified: {s['jd_quote_verified']}")
        for q in [x for x in qs["suggestions"] if x["section_id"] == s["id"]][:3]:
            print(f"  - (d{q['difficulty']}, {q['kind']}, {q['minutes']}m) {q['text']}")
    flagged = [q for q in qs["suggestions"] if q["warnings"]]
    print(f"\nflagged: {len(flagged)}", [q["warnings"] for q in flagged][:5])
    for e in qs["llm_log"]:
        print(" log:", e["purpose"], e["status"], e["latency_ms"], "ms", "|", " ".join(e["notes"])[:160])
    if qs["status"] != "review":
        sys.exit(f"failed: {qs['error']}")

    # Select 20: round-robin across sections so every section is covered.
    by_section = [[q for q in qs["suggestions"] if q["section_id"] == s["id"]] for s in qs["sections"]]
    picks = [q for q in itertools.chain.from_iterable(itertools.zip_longest(*by_section)) if q][:20]
    for q in picks:
        c.patch(f"{BASE}/question-sets/{sid}/suggestions/{q['id']}", json={"selected": True}).raise_for_status()
    r = c.post(f"{BASE}/question-sets/{sid}/approve")
    print("\napprove:", r.status_code)
    t1 = time.time()
    qs = wait(c, sid, {"ready", "failed"})
    print(f"Signals in {time.time() - t1:.0f}s; ready for interview: {qs['selection']['ready_for_interview']}; error: {qs['error']}")
    sample = next(q for q in qs["suggestions"] if q["selected"] and q["signals"])
    print("example signals for:", sample["text"])
    for s in sample["signals"]:
        print(f"   {s['kind']:10} {s['id']}: probe={s['probe']!r}")

    t2 = time.time()
    m = c.post(f"{BASE}/question-sets/{sid}/match", json={"resume_text": resume, "question_count": 5}).json()
    print(f"\nMatch ({m['method']}) in {time.time() - t2:.1f}s")
    for i, r in enumerate(m["results"][:10], 1):
        mark = "*" if r["suggestion_id"] in m["recommended"] else " "
        print(f" {mark}{i:2}. {r['score']}/3 [{r['section_label']}] {r['text'][:90]}")
        if r["resume_quote"]:
            print(f"       resume: \"{r['resume_quote'][:100]}\"")
    capped = [r for r in m["results"] if "capped" in r["reason"]]
    print("capped (unverified quotes):", len(capped))

    s = c.post(f"{BASE}/question-sets/{sid}/interviews", json={
        "candidate_id": f"qs-smoke-{int(time.time())}", "suggestion_ids": m["recommended"], "match_id": m["match_id"]})
    print("\ninterview:", s.status_code, s.json().get("session_id"))
    for item in s.json().get("items", []):
        print("  -", item["competency_label"], "|", item["question"][:90])
    print(f"\nTotal {time.time() - t0:.0f}s; set usage {c.get(f'{BASE}/question-sets/{sid}').json()['llm_usage']}")


if __name__ == "__main__":
    main()
