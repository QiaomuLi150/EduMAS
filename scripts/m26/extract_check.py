"""M26 live check of the PRODUCTION hybrid extractor. Owner authorisation (2026-12-10): at most 100 requests to the local model. Single-use.

Part 1: production function edu/live_extract.extract_attempt, real model, on a deterministic sample of the M25-E test messages that were NEVER sent to a model, sized to need at most 80 requests.
Part 2: up to 2 real application turns with EDUMAS_HYBRID_EXTRACT=1 on a throwaway database, to confirm the wiring with the real model (shares the same 100-request ledger).

PASS (fixed before the run; M25-E's adoption rules): F1 gain over the current default >= 0.20 with the 95% paired interval above 0; precision >= 0.80; no false answer on the control messages.
Passing supports turning the flag on by default; that remains the owner's decision.

  python scripts/m26/extract_check.py --plan     # no model call: show the sample
  python scripts/m26/extract_check.py            # the one live run"""
from __future__ import annotations
import asyncio, fcntl, hashlib, json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
for k, v in {"EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_MEMORY_MODE": "m3"}.items(): os.environ[k] = v
from edumas.bench import m25e as E
from edumas.edu import extract_hybrid as H, live_extract as LE, natural, numwords

CAP, EXTRACT_CAP = 100, 80
OUT = ROOT / "results/m26/extract_check"; EVID = ROOT / "evidence/m26/extract_check.json"
pend = {"item_id": "EXT", "concept": "alg.linear_eq", "hints_used": 0, "solution_shown": False}


def sample():
    test = E.load("test"); used = {c["id"] for c in E.live_sample(test)}
    fresh = sorted((c for c in test if c["id"] not in used), key=lambda c: hashlib.sha256(("m26check" + c["id"]).encode()).hexdigest())
    out, calls = [], 0
    for c in fresh:
        cur = H._curriculum_with_external_exercise(c["context"]); got, _ = LE._from_rules(cur, c["message"], pend, [])
        need = int(not got and bool(numwords.values(c["message"])))
        if calls + need > EXTRACT_CAP: break
        out.append(c); calls += need
    return out, calls, len(fresh)


def default_answer(c):
    cur = H._curriculum_with_external_exercise(c["context"])
    return [a["answer"] for a in natural.extract(cur, c["message"], pend).attempts[:1]]


def pct(xs, q):
    s = sorted(xs); return round(s[max(0, min(len(s) - 1, int(round(q * len(s) + 0.5)) - 1))], 2) if s else None


async def run_live(cases):
    import httpx
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, RequestBudget
    cfg = Config.load(); ids = [m["id"] for m in httpx.get(cfg.llm_base_url.rstrip("/") + "/models", timeout=10).json()["data"]]
    assert cfg.llm_model in ids, ("model not served", ids)
    ledger = Ledger(OUT / "ledger.json", CAP, 10 ** 7); llm = LLM(cfg, ledger)      # the ledger refuses request 101
    rows = []
    for c in cases:
        cur = H._curriculum_with_external_exercise(c["context"]); t0 = time.time()
        r = await LE.extract_attempt(llm, cur, c["message"], pend, RequestBudget(max_calls=1, deadline_s=60))
        rows.append({"case": c["id"], "stratum": c["stratum"], "answers": [a["answer"] for a in r["attempts"]], "source": r["source"], "model_called": r["model_called"], "error": r["error"],
                     "rejected": r["rejected"], "ambiguous_kinds": [a["kind"] for a in r["ambiguous"]], "usage": r["usage"], "latency_s": round(time.time() - t0, 2)})
        with open(OUT / "rows.jsonl", "a") as f: f.write(json.dumps(rows[-1]) + "\n")

    # part 2: the real application turn
    from edumas.auth import Principal
    from edumas.service import Service
    from edumas.storage import Repo
    tmp = Path(tempfile.mkdtemp(prefix="m26app_")); repo = Repo("sqlite", str(tmp / "a.sqlite"))
    svc = Service(cfg=cfg, repo=repo, ledger_path=tmp / "l.json"); svc.llm = llm; svc.exec.llm = llm
    os.environ["EDUMAS_HYBRID_EXTRACT"] = "1"; app = []
    for text, expect in (("landed on 4 after dividing", [("I-N2", "correct")]), ("my friend landed on 4 after dividing", [])):
        learner = "m26_" + hashlib.sha256(text.encode()).hexdigest()[:6]; pr = Principal("p" + learner, frozenset({learner})); sid = repo.create_session(); svc.memory.bind_session(sid, learner, pr)
        try:
            res = await svc.turn(sid, {"text": text, "edu": {"item_id": "I-N2"}}, "E2", principal=pr, arm="A5", controls={"memory": "m3", "escalation": "selective_nr", "pedagogy": "p1p", "semantic_index": False})
            obs = repo.q("SELECT item_id, outcome FROM edu_observations WHERE learner_id=?", (learner,))
            ev = [e["data"] for e in repo.events(res.run_id) if e["kind"] == "edu_hybrid_extraction"]
            app.append({"text": text, "status": res.status, "recorded": [list(o) for o in obs], "expected": [list(o) for o in expect], "as_expected": [tuple(o) for o in obs] == expect, "extraction": ev[:1], "reply_chars": len(res.answer or "")})
        except Exception as e:
            app.append({"text": text, "error": f"{type(e).__name__}: {str(e)[:160]}", "as_expected": False})
    await llm.aclose()
    return rows, app, cfg.llm_model, json.loads((OUT / "ledger.json").read_text())


def analyse(cases, rows, app, model, led):
    by = {r["case"]: r for r in rows}
    score = lambda pred, c: E.score_one({**H.empty(), "attempts": pred}, c["label"])
    prod = [score(by[c["id"]]["answers"], c) for c in cases]; base = [score(default_answer(c), c) for c in cases]
    rules = []
    for c in cases:
        got, _ = LE._from_rules(H._curriculum_with_external_exercise(c["context"]), c["message"], pend, []); rules.append(score([a["answer"] for a in got], c))
    def summ(ss, answers):
        has = [i for i, c in enumerate(cases) if c["label"]["attempt"]]
        got = sum(ss[i]["tp"] > 0 for i in has)
        return {**E.aggregate(ss), "answer_messages_captured": f"{got}/{len(has)}", "messages_with_a_false_answer": sum(1 for s in ss if s["fp"]),
                "false_on_controls": sum(s["fp"] for s, c in zip(ss, cases) if c["stratum"] == "control")}
    p, b = summ(prod, None), summ(base, None)
    diff = E.paired_f1_bootstrap(prod, base)
    rules_ok = {"f1_gain_at_least_0.20": (p["f1"] or 0) - (b["f1"] or 0) >= 0.20, "interval_above_0": diff[1] > 0, "precision_at_least_0.80": (p["precision"] or 0) >= 0.80, "no_false_answer_on_controls": p["false_on_controls"] == 0}
    called = [r for r in rows if r["model_called"]]
    return {"model": model, "messages": len(cases), "controls": sum(c["stratum"] == "control" for c in cases),
            "requests_total": led["attempts"], "request_cap": CAP, "extraction_requests": len(called), "extraction_errors": sum(bool(r["error"]) for r in rows), "tokens_total": led["tokens"],
            "extraction_latency_p50_s": pct([r["latency_s"] for r in called], .5), "extraction_latency_p95_s": pct([r["latency_s"] for r in called], .95),
            "current_default": b, "rules_only": summ(rules, None), "production_hybrid": p, "f1_difference_vs_default_mean_lo_hi": list(diff),
            "echo_check_asked_instead_of_graded": sum("echoes_exercise_data" in r["ambiguous_kinds"] for r in rows),
            "pass_rules": rules_ok, "passed": all(rules_ok.values()), "application_turns": app}


def main():
    cases, calls, n_fresh = sample()
    if "--plan" in sys.argv:
        from collections import Counter
        print({"fresh_available": n_fresh, "sampled": len(cases), "extraction_requests_needed": calls, "by_stratum": dict(Counter(c["stratum"] for c in cases))}); return
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    assert not subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "tracked tree is dirty"
    assert not (OUT / "rows.jsonl").exists(), "single-use: this check has already run"
    OUT.mkdir(parents=True, exist_ok=True)
    slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try: rows, app, model, led = asyncio.run(run_live(cases))
    finally: fcntl.flock(slot, fcntl.LOCK_UN)
    res = {"commit": head, "authorisation": "owner, 2026-12-10: at most 100 requests to the local model", **analyse(cases, rows, app, model, led)}
    EVID.parent.mkdir(parents=True, exist_ok=True); EVID.write_text(json.dumps(res, indent=1) + "\n"); (OUT / "result.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
