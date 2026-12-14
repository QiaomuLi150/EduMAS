"""E-M7.1: three routing configurations on the fresh 48-case set, end to end through Service (policy skill_first): R1 strict | R2 strict+normalized | R3 cascade (+typed LLM args).
Same model, tools, budgets, cases; each case is run under each configuration (specialist-agent fallback is a REAL agent run in every configuration, so fallback cost is not shared or hidden).
  m83_routing_eval.py [--arms R1,R2,R3] [--limit N]    (needs configs/config_M83.env)"""
import argparse, asyncio, json, math, os, re, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
OUT = ROOT / "reports/EDUMAS3_M83/routing"; OUT.mkdir(parents=True, exist_ok=True)
NUM = r"-?\d+(?:\.\d+)?"


def first_line(ans: str) -> str: return next((l.strip() for l in ans.splitlines() if l.strip()), "")


def grade(case, ans: str, status: str, path: str) -> dict:
    fmt, gold = case["fmt"], case["gold"]; fl = first_line(ans); nums = [float(x) for x in re.findall(NUM, fl.replace(",", ""))]; det = path != "fallback"
    num_ok = None if gold is None else bool(nums and abs(nums[0] - gold) <= 0.01 * max(abs(gold), 1e-9) + 1e-9)
    fmt_ok = True; why = []
    if "decimals" in fmt and not re.search(rf"\d\.\d{{{fmt['decimals']}}}\b", fl): fmt_ok = False; why.append("decimals")
    if fmt.get("number_only") and not re.fullmatch(NUM, fl): fmt_ok = False; why.append("number_only")
    if fmt.get("one_line") and len([l for l in ans.splitlines() if l.strip()]) != 1: fmt_ok = False; why.append("one_line")
    if fmt.get("form") and not re.match(rf"^{re.escape(fmt['form'][0])}\s*=", fl): fmt_ok = False; why.append("form")
    if fmt.get("explanation") and len([l for l in ans.splitlines() if l.strip()]) < 2: fmt_ok = False; why.append("explanation_missing")
    if status != "completed": num_ok = False if gold is not None else None
    success = (num_ok is True and fmt_ok) if gold is not None else (not det)          # no gold: success = did not publish a deterministic answer (agent answer needs independent review)
    incorrect_det = det and (not (num_ok is True and fmt_ok) if gold is not None else True)
    return {"num_ok": num_ok, "fmt_ok": fmt_ok, "fmt_fail": why, "success": success, "incorrect_deterministic": incorrect_det, "deterministic": det}


def wilson(k, n, z=1.96):
    if not n: return [None, None]
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def pct(v, p):
    v = sorted(v); return round(v[min(len(v) - 1, int(round(p * (len(v) - 1))))], 2) if v else None


async def main(arms, limit):
    if os.environ.get("M81_LIVE_AUTHORIZED") != "1" or "m83" not in os.environ.get("EDUMAS_LEDGER_PATH", ""): sys.exit("REFUSED: needs configs/config_M83.env")
    os.environ.update(EDUMAS_RETRIEVAL="local_alias", EDUMAS_SKILLS="0", EDUMAS_MEMORY="0")
    from edumas.routing import Router
    from edumas.service import Service
    cases = [json.loads(l) for l in open(ROOT / "data/eval/skill_routing_dev2.jsonl")][: limit or None]; svc = Service(); reg = svc._skill_policy_cfg[0]; res = OUT / "rows.jsonl"
    done = {(json.loads(l)["arm"], json.loads(l)["id"]) for l in open(res)} if res.exists() else set(); lock = asyncio.Lock(); sem = asyncio.Semaphore(2)
    mode_of = {"R1": "strict", "R2": "normalized", "R3": "cascade"}
    for arm in arms:
        svc._skill_policy_cfg = (reg, Router(reg, mode_of[arm]))
        async def one(c):
            if (arm, c["id"]) in done or (OUT.parent / "PAUSE").exists(): return
            async with sem:
                sid = svc.repo.create_session(); t0 = time.time()
                r = await svc.turn(sid, {"text": c["text"], "intent": "solve"}, mode="skill_first"); wall = time.time() - t0
            inv = svc.repo.q("SELECT skill_id, status, tried_json FROM skill_invocations WHERE run_id=? AND node='solver'", (r.run_id,)); path, over, reason = "fallback", {"llm_attempts": 0, "prompt_tokens": 0, "completion_tokens": 0, "latency_s": 0.0}, ""
            if inv:
                tried = json.loads(inv[0][2] or "[]"); rt = next((t for t in tried if "route_path" in t), None)
                if rt: path, over, reason = rt["route_path"], rt["overhead"], rt.get("route_reason", "")
                elif inv[0][1] == "applied": path = "strict"
            g = grade(c, r.answer, r.status, path)
            row = {"arm": arm, "id": c["id"], "category": c["category"], "expected_applicable": c["applicable_expected"], "path": path, "route_reason": reason, "status": r.status, "attempts": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                   "unknown_usage": r.usage_unknown, "wall_s": round(wall, 3), "routing_overhead": over, "answer": r.answer[:240], "run_id": r.run_id, **g}
            async with lock:
                with res.open("a") as f: f.write(json.dumps(row) + "\n")
        await asyncio.gather(*[one(c) for c in cases]); print("arm", arm, "done", flush=True)
    print(svc.ledger.path.read_text()); await svc.close()


def report():
    rows = [json.loads(l) for l in open(OUT / "rows.jsonl")]; out = {}
    for arm in sorted({r["arm"] for r in rows}):
        R = [r for r in rows if r["arm"] == arm]; n = len(R); pos = [r for r in R if r["expected_applicable"] is True]; det = [r for r in R if r["deterministic"]]; tp = [r for r in det if r["expected_applicable"] is True]
        out[arm] = {"n": n, "applicability_precision": [f"{len(tp)}/{len(det)}", round(len(tp) / len(det), 3) if det else None, wilson(len(tp), len(det))], "applicability_recall": [f"{len(tp)}/{len(pos)}", round(len(tp) / len(pos), 3), wilson(len(tp), len(pos))],
                    "inclusive_success": [f"{sum(r['success'] for r in R)}/{n}", wilson(sum(r["success"] for r in R), n)], "incorrect_deterministic_publications": [sum(r["incorrect_deterministic"] for r in R), [r["id"] for r in R if r["incorrect_deterministic"]]],
                    "paths": {p: sum(r["path"] == p for r in R) for p in ("strict", "normalized", "llm_args", "fallback")}, "attempts": sum(r["attempts"] for r in R), "tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in R), "unknown_usage": sum(r["unknown_usage"] for r in R),
                    "routing_overhead": {"llm_attempts": sum(r["routing_overhead"]["llm_attempts"] for r in R), "tokens": sum(r["routing_overhead"]["prompt_tokens"] + r["routing_overhead"]["completion_tokens"] for r in R), "latency_s_total": round(sum(r["routing_overhead"]["latency_s"] for r in R), 2)},
                    "wall_s": {"p50": pct([r["wall_s"] for r in R], .5), "p95": pct([r["wall_s"] for r in R], .95), "deterministic_p50": pct([r["wall_s"] for r in det], .5)},
                    "by_category": {c: {"success": f"{sum(r['success'] for r in R if r['category'] == c)}/{len([r for r in R if r['category'] == c])}", "deterministic": sum(r["deterministic"] for r in R if r["category"] == c)} for c in sorted({r['category'] for r in R})}}
    (OUT.parent / "routing_metrics.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1)[:3500])


ap = argparse.ArgumentParser(); ap.add_argument("--arms", default="R1,R2,R3"); ap.add_argument("--limit", type=int, default=0); ap.add_argument("--report", action="store_true"); a = ap.parse_args()
report() if a.report else asyncio.run(main(a.arms.split(","), a.limit))
