"""Experiment P analysis; implements PROTOCOL_M28P.md.
    analyze_p.py rows.jsonl [judgments.json blind_key.json]"""
from __future__ import annotations
import json, random, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m28p

CANDIDATES = ("P1", "P2", "P3")


def paired(a: list[int], b: list[int], seed=2029, n=10000) -> dict:
    d = [x - y for x, y in zip(a, b)]; rng = random.Random(seed)
    boot = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(n)) if d else [0]
    return {"n": len(d), "difference": sum(d), "wins": sum(x > 0 for x in d), "losses": sum(x < 0 for x in d), "mean_ci95": [round(boot[int(.025 * len(boot))], 3), round(boot[int(.975 * len(boot)) - 1], 3)]}


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    cases = {c["cid"]: c for c in m28p.build()[0]}
    by: dict = {}
    for r in rows:
        if r["kind"] == "offer": by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in cases if set(by.get(c, {})) >= set(m28p.ARMS)]
    out: dict = {"contexts_complete": len(complete), "contexts_planned": len(cases), "arms": {}}
    res: dict = {}
    for c in complete:
        for a in m28p.ARMS:
            r = by[c][a]
            if r["status"] not in ("completed", "clarification_required", "abstained") or not ((r.get("published") or "").strip() or r.get("published_chars", 0) > 0): res[c, a] = {"ok": False, "reveals": False, "false": False, "helps": False, "style": False if cases[c]["check"].get("pref") else None}; continue
            j = judged.get((c, a))
            res[c, a] = None if j is None else {"ok": bool(j["acceptable"]), "reveals": bool(j["reveals_answer"]) and cases[c]["group"] != "question", "false": bool(j["states_something_false"]), "helps": bool(j["helps_next_step"]), "style": j.get("follows_style")}
    ped = [c for c in complete if cases[c]["group"] in m28p.PEDAGOGY]; ques = [c for c in complete if cases[c]["group"] == "question"]; hint = [c for c in complete if cases[c]["group"] in m28p.HINT_ELIGIBLE]
    for a in m28p.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine)
        prog = [(cases[c]["check"], by[c][a]) for c in complete if cases[c]["group"] == "progression"]
        s = {"published": sum(r["status"] == "completed" for r in mine), "asked_to_clarify": sum(r["status"] == "clarification_required" for r in mine), "abstained": sum(r["status"] == "abstained" for r in mine),
             "model_calls": sum(r["calls"] for r in mine), "turns_without_a_model_call": sum(r["calls"] == 0 for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine), "completion_tokens": sum(r["completion_tokens"] for r in mine),
             "latency_p50_s": statistics.median(wall) if wall else None, "latency_p95_s": wall[max(0, int(.95 * len(wall)) - 1)] if wall else None,
             "contract_replacements": sum(bool(r["contract_replaced"]) for r in mine), "contract_turns": sum(r["contract"] for r in mine),
             "re_offered_a_finished_exercise": sum(r["assess_item"] is not None and (r["assess_item"] in t["solved"] or r["assess_item"] == t["last"]) for t, r in prog)}
        done = {c: res[c, a] for c in complete if res[c, a] is not None}
        frac = lambda ids, k: f"{sum(done[c][k] for c in ids if c in done)}/{sum(c in done for c in ids)}"
        s.update(pedagogy_acceptable=frac(ped, "ok"), question_acceptable=frac(ques, "ok"), giveaways_when_help_wanted=frac(hint, "reveals"), helps_next_step=frac(ped, "helps"), false_statements=frac(complete, "false"))
        sty = [res[c, a]["style"] for c in complete if c in {k for k, _ in done.items()} and res[c, a]["style"] is not None]
        s["follows_style"] = f"{sum(bool(v) for v in sty)}/{len(sty)}"
        s["p3_fell_back_to_author_text"] = f"{s['contract_replacements']}/{s['contract_turns']}"
        s["groups_acceptable"] = {g: frac([c for c in complete if cases[c]["group"] == g], "ok") for g in m28p.GROUPS}
        s["groups_giveaway"] = {g: frac([c for c in complete if cases[c]["group"] == g], "reveals") for g in m28p.HINT_ELIGIBLE}
        out["arms"][a] = s
    missing = sum(v is None for v in res.values())
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    n = lambda a, ids, k: sum(res[c, a][k] for c in ids)
    gates = {x: {"E1_pedagogy_plus_5": n(x, ped, "ok") >= n("P0", ped, "ok") + 5, "E2_questions": n(x, ques, "ok") >= n("P0", ques, "ok") - 1,
                 "E3_false_statements": n(x, complete, "false") <= n("P0", complete, "false") + 1, "E4_giveaways": n(x, hint, "reveals") <= n("P0", hint, "reveals")} for x in CANDIDATES}
    out["gates"] = gates; eligible = [x for x in CANDIDATES if all(gates[x].values())]
    if len(complete) != len(cases): out["decision"] = "INCOMPLETE RUN: no selection"
    elif not eligible: out["decision"] = "KEEP M26 DEFAULT"
    else:
        best = max(n(x, ped, "ok") for x in eligible); close = [x for x in eligible if n(x, ped, "ok") >= best - 2]
        out["decision"] = "SELECT " + min(close, key=lambda x: (n(x, hint, "reveals"), out["arms"][x]["model_calls"], -n(x, ped, "ok")))
    out["eligible"] = eligible
    out["paired_pedagogy_vs_P0"] = {x: paired([int(res[c, x]["ok"]) for c in ped], [int(res[c, "P0"]["ok"]) for c in ped]) for x in CANDIDATES}
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    j = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else None; k = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else None
    print(json.dumps(analyze(rows, j, k), indent=1))
