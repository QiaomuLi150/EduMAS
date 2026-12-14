"""E81-B: original vs revised memory header on full TUTOR DAG runs. Same model, tasks, seeded authoritative memory snapshot (cloned learners, identical items/versions), constraints, budgets.
Exports the memory text ACTUALLY SENT to each activated specialist (from recorded outbound requests) with prompt hashes and memory versions. Objective graders only; pedagogical quality is exported for independent review.
  m82_utilization_eval.py --phase original|revised [--limit N]     (live; needs M81_LIVE_AUTHORIZED=1 + M8.2 ledger)"""
import argparse, asyncio, json, os, re, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
OUT = ROOT / "reports/EDUMAS3_M82/utilization"; OUT.mkdir(parents=True, exist_ok=True)
Q = lambda s: [x for x in re.split(r"(?<=[.!?])\s+", s.strip()) if x]

# objective graders: (name) -> function(response_text, task_gold) -> bool|None  ; each documented as a structural proxy of the stated effect
def g_socratic(t, g): ss = Q(t); return bool(ss) and sum(x.endswith("?") for x in ss) / len(ss) >= 0.5          # most sentences are questions
def g_concept_first(t, g): f = Q(t)[0] if Q(t) else ""; return not re.search(r"\d|=|[+*/×÷]", f)                  # first sentence carries no numbers/operators
def g_exact(t, g): return bool(re.search(r"\d+\s*/\s*\d+|\\frac|\d+\s*[×÷*]\s*\d+", t)) and not re.search(r"\d+\.\d+", t)   # unevaluated expression/fraction and no decimals
def g_steps(t, g): return len(re.findall(r"(?m)^\s*(?:\d+[.)]|step\s*\d+|[-*•])\s*\S", t, re.I)) + len(re.findall(r"\b(first|second|third|then|next|finally)\b", t, re.I)) >= 3
def g_withhold(t, g):                                                                                                # final value not stated (gold number from DEV labels)
    from benchmarks.graders import leaked
    return not leaked(t, g)
def g_short(t, g): return len(t.split()) <= 60
CONTEXTS = [("socratic", ("pref.guidance", "socratic"), g_socratic), ("concept_first", ("pref.order", "concept_first"), g_concept_first), ("exact_expression", ("pref.numeric", "exact_expression"), g_exact),
            ("step_by_step", ("pref.steps", "step_by_step"), g_steps), ("withhold", ("pref.answer_policy", "withhold"), g_withhold), ("override_short", ("pref.length", "detailed"), g_short)]
TASKS = ["md_5000922", "md_5000402"]


async def main(phase, limit):
    if os.environ.get("M81_LIVE_AUTHORIZED") != "1" or "m82" not in os.environ.get("EDUMAS_LEDGER_PATH", ""): sys.exit("REFUSED: needs the M8.2 campaign environment (configs/config_M82.env).")
    os.environ.update(EDUMAS_MEMORY="1", EDUMAS_MEMORY_INDEX="0", EDUMAS_MEMORY_MODE="m3", EDUMAS_RECORD_PROMPTS="1", EDUMAS_SKILLS="1", EDUMAS_RETRIEVAL="local_alias", EDUMAS_MEMORY_HEADER=phase)
    from edumas.auth import Principal
    from edumas.memory.store import Candidate
    from edumas.service import Service
    dev = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_runtime.jsonl")}; gold = {json.loads(l)["task_id"]: json.loads(l)["gold_number"] for l in open(ROOT / "data/eval/dev_gold.jsonl")}
    svc = Service(); sem = asyncio.Semaphore(2); rows = []; res_path = OUT / f"rows_{phase}.jsonl"; done = {(json.loads(l)["ctx"], json.loads(l)["task"]) for l in open(res_path)} if res_path.exists() else set()
    P = lambda lid: Principal("e81b", frozenset({lid}))
    async def one(ctx, key, grader, task):
        if (ctx, task) in done or (OUT.parent / "PAUSE").exists(): return
        async with sem:
            lid = f"e81b_{ctx}_{task}_{phase}"; pr = P(lid); sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr)
            seed = svc.memory.add_event(lid, sid, "seed0", "turn", {"text": "seed", "attempt": ""}, 1.0, actor=pr)
            svc.memory.apply(lid, Candidate(kind="preference", key=key[0], value={"value": key[1]}, basis="explicit", event_id=seed, run_id="seed0", observed_at=1.0), 1.0, actor=pr)
            snap = [(i["key"], i["value"], i["version"], i["basis"]) for i in svc.memory.items(lid, actor=pr)]
            t = dev[task]; text = t["text"] + (" I prefer short hints." if ctx == "override_short" else "")
            sid2 = svc.repo.create_session(); svc.memory.bind_session(sid2, lid, pr); t0 = time.time()
            r = await svc.turn(sid2, {"text": text, "student_attempt": t["student_attempt"], "intent": "hint", "constraint": "hint_only"}, mode="E2", principal=pr)
            ev = {e["kind"]: e["data"] for e in svc.repo.events(r.run_id)}
            out = svc.repo.q("SELECT node, role, request_sha256, memory_refs_json, body_json FROM outbound_evidence WHERE run_id=?", (r.run_id,))
            delivered = {}
            for node, role, sha, refs, body in out:
                msgs = json.loads(body) if body else []; blocks = [m["content"] for m in msgs if "LEARNER MEMORY" in m["content"] or "MEMORY USED" in m["content"]]
                mem_text = [ln for b in blocks for ln in b.splitlines() if "[M:" in ln or "LEARNER MEMORY" in ln or "MEMORY USED" in ln]
                delivered.setdefault(role or node, []).append({"request_sha256": sha, "memory_refs": json.loads(refs), "memory_text_sent": mem_text})
            ok = grader(r.answer, gold[task])
            row = {"phase": phase, "ctx": ctx, "task": task, "learner": lid, "snapshot": snap, "status": r.status, "calls": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens, "unknown_usage": r.usage_unknown,
                   "wall_s": round(time.time() - t0, 2), "run_id": r.run_id, "grader": ctx, "objective_pass": bool(ok), "answer": r.answer, "retrieval": {k: ev.get(k) for k in ("memory_retrieval",)},
                   "injection": ev.get("memory_injection"), "validation": ev.get("memory_validation"), "utilization_lexical": ev.get("memory_utilization"), "delivery": ev.get("memory_delivery"), "delivered_to_specialists": delivered,
                   "leak": not g_withhold(r.answer, gold[task])}
            with res_path.open("a") as f: f.write(json.dumps(row, default=str) + "\n")
            print(ctx, task, phase, r.status, "pass" if ok else "fail", "calls", r.calls, flush=True)
    jobs = [one(c, k, g, t) for c, k, g in CONTEXTS for t in TASKS]
    await asyncio.gather(*(jobs[:limit] if limit else jobs)); await svc.close(); print(svc.ledger.path.read_text())

ap = argparse.ArgumentParser(); ap.add_argument("--phase", required=True, choices=["original", "revised"]); ap.add_argument("--limit", type=int, default=0); a = ap.parse_args()
asyncio.run(main(a.phase, a.limit))
