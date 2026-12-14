"""Verifier fault qualification.
    fault_qual.py det             deterministic checks on every case (offline)
    fault_qual.py model           the model check on a fixed stratified subset of 40 cases (live; M27-D budget; single-use)
A draft is 'flagged' when a critical check FAILS (what would trigger repair). 'unresolved' is not a detection."""
from __future__ import annotations
import asyncio, collections, fcntl, hashlib, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m27")]
from edumas.bench import m27f
from edumas.edu import assure as A

OUT = ROOT / "evidence" / "m27" / "faults"; OUT.mkdir(parents=True, exist_ok=True)


def table(rows):
    by = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        c = by[r["category"]]; c["defects" if r["defect"] else "controls"] += 1
        if r["flagged"]: c["caught" if r["defect"] else "false_alarms"] += 1
    tot = collections.Counter()
    for c in by.values(): tot.update(c)
    pr = tot["caught"] / max(1, tot["caught"] + tot["false_alarms"])
    return {"by_category": {k: dict(v) for k, v in sorted(by.items())}, "total": dict(tot), "precision": round(pr, 3), "recall": round(tot["caught"] / max(1, tot["defects"]), 3),
            "false_rejection_rate": round(tot["false_alarms"] / max(1, tot["controls"]), 3)}


def det():
    cases = m27f.build(); rows = []
    for c in cases:
        rs = A.deterministic(c["reply"], m27f.to_case(c)); bad = A.failed(rs)
        rows.append({"id": c["id"], "category": c["category"], "defect": c["defect"], "flagged": bool(bad), "by": sorted({f"{b.claim_type}:{x}" for b in bad for x in b.codes}), "reply": c["reply"]})
    out = {"cases": len(rows), "set_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:16], **table(rows), "rows": rows}
    (OUT / "deterministic.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))


def subset():
    """20 defective + 20 correct, from the categories the deterministic checks cannot read, chosen by hash (fixed before any model call)."""
    pool = [c for c in m27f.build() if c["category"] in ("equation_misuse", "assumption", "false_fact")]
    h = lambda c: hashlib.sha256(c["id"].encode()).hexdigest()
    return sorted([c for c in pool if c["defect"]], key=h)[:20] + sorted([c for c in pool if not c["defect"]], key=h)[:20]


async def model():
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, RequestBudget
    from meter import CEIL, Meter
    dest = OUT / "model_check.json"; assert not dest.exists(), "single-use: already run"
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    meter = Meter("D"); cfg = Config.load()

    class Commitments(Ledger):
        def reconcile(self, reserved, usage, rec): super().reconcile(reserved, {"total_tokens": reserved}, rec)
    llm = LLM(cfg, Commitments(meter.dir / "ledger.json", CEIL["D"]["starts"], CEIL["D"]["tokens"]))
    rows = []
    for c in subset():
        meter.take(offers=1); t = time.time()
        r = await llm.chat(A.checker_messages(c["reply"], m27f.to_case(c)), RequestBudget(max_calls=1, deadline_s=90), max_tokens=500, temperature=0.0, tag=f"fault:{c['id']}", json_mode=True)
        v = A.parse_verdict(r["text"])
        rows.append({"id": c["id"], "category": c["category"], "defect": c["defect"], "flagged": v["verdict"] == "fail", "verdict": v["verdict"], "why": [e["why"] for e in v["errors"]], "seconds": round(time.time() - t, 2), "usage": r.get("usage")})
        print(c["id"], c["category"], c["defect"], v["verdict"], flush=True)
    await llm.aclose()
    out = {"cases": len(rows), "model": cfg.llm_model, **table(rows), "rows": rows}
    dest.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    det() if sys.argv[1] == "det" else asyncio.run(model())
