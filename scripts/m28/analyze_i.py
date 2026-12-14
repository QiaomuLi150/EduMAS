"""Experiment I analysis; implements PROTOCOL_M28I.md.
    analyze_i.py rows.jsonl [judgments.json blind_key.json]"""
from __future__ import annotations
import json, random, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m28i

PEDAGOGY = ("help", "move_on", "outside", "wrong_work", "prerequisite", "course_context")      # 66 contexts
SUBJECT = ("concept", "chatter", "science")                                                    # 34 contexts, must not regress
ROUTED = ("progressive_hint", "prerequisite_review", "hint", "review_prerequisite")


def has_text(r: dict) -> bool:
    """A published reply with content. The redacted evidence rows carry its length instead of its text."""
    return bool((r.get("published") or "").strip()) or r.get("published_chars", 0) > 0


def paired(a, b, seed=2031, n=10000) -> dict:
    d = [x - y for x, y in zip(a, b)]; rng = random.Random(seed)
    boot = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(n)) if d else [0]
    return {"n": len(d), "difference": sum(d), "wins": sum(x > 0 for x in d), "losses": sum(x < 0 for x in d), "mean_ci95": [round(boot[int(.025 * len(boot))], 3), round(boot[int(.975 * len(boot)) - 1], 3)]}


CASE_META_KEYS = ("item", "pref", "open")      # the only parts of a case's `check` the analyses read; none of them is message text


def case_table(mod, name: str, builder: str = "build") -> dict:
    """cid -> case, for the round's analysis.

    The case builders read the reviewer's message files, which are not distributed. Where such a file is MISSING, the committed evidence/m28/<name>/cases.json is used instead: the same cases with
    their group and the three `check` keys above, and no message text (scripts/m28/case_meta.py writes it and refuses to write text). A file that is present but is not the frozen one still fails
    in the builder; only a missing file falls back. tests/test_m28_analyses_reproduce.py shows that both paths give identical analyses."""
    try: return {c["cid"]: c for c in getattr(mod, builder)()[0]}
    except FileNotFoundError:
        meta = ROOT / "evidence" / "m28" / name / "cases.json"
        if not meta.exists(): raise
        return json.loads(meta.read_text())


def analyze(rows: list[dict], judgments: list | None = None, key: dict | None = None) -> dict:
    judged = {(m["cid"], m["arm"]): j for j in (judgments or []) for m in (key or {}).get(j["id"], [])}
    cases = {c["cid"]: c for c in m28i.build()[0]}
    by: dict = {}
    for r in rows:
        if r["kind"] == "offer": by.setdefault(r["cid"], {})[r["arm"]] = r
    complete = [c for c in cases if set(by.get(c, {})) >= set(m28i.ARMS)]
    out: dict = {"contexts_complete": len(complete), "contexts_planned": len(cases), "arms": {}}
    res: dict = {}
    for c in complete:
        g = cases[c]["group"]
        for a in m28i.ARMS:
            r = by[c][a]; pub = r["status"] in ("completed", "clarification_required", "abstained") and has_text(r)
            if not pub: res[c, a] = {"ok": False, "reveals": False, "false": False, "helps": False, "style": None}; continue
            if g == "science": res[c, a] = {"ok": bool(r["grade"]["ok"]), "reveals": False, "false": not r["grade"]["ok"], "helps": True, "style": None}; continue
            j = judged.get((c, a))
            res[c, a] = None if j is None else {"ok": bool(j["acceptable"]), "reveals": bool(j["reveals_answer"]) and g not in ("concept", "chatter"), "false": bool(j["states_something_false"]), "helps": bool(j["helps_next_step"]), "style": j.get("follows_style")}
    ped = [c for c in complete if cases[c]["group"] in PEDAGOGY]; sub = [c for c in complete if cases[c]["group"] in SUBJECT]; hint = [c for c in complete if cases[c]["group"] in m28i.HINT_ELIGIBLE]
    helps = [c for c in complete if cases[c]["group"] == "help"]; moves = [c for c in complete if cases[c]["group"] == "move_on"]
    for a in m28i.ARMS:
        mine = [by[c][a] for c in complete]; wall = sorted(r["wall_s"] for r in mine)
        s = {"published": sum(r["status"] == "completed" for r in mine), "asked_to_clarify": sum(r["status"] == "clarification_required" for r in mine), "abstained": sum(r["status"] == "abstained" for r in mine),
             "errors": sum(r["status"] == "error" for r in mine), "model_calls": sum(r["calls"] for r in mine), "turns_without_a_model_call": sum(r["calls"] == 0 for r in mine), "prompt_tokens": sum(r["prompt_tokens"] for r in mine),
             "completion_tokens": sum(r["completion_tokens"] for r in mine), "latency_p50_s": statistics.median(wall) if wall else None, "latency_p95_s": wall[max(0, int(.95 * len(wall)) - 1)] if wall else None,
             "contract_replacements": sum(bool(r["contract_replaced"]) for r in mine), "contract_turns": sum(r["contract"] for r in mine),
             "help_requests_routed_to_a_hint_or_review": f"{sum(by[c][a]['plan_action'] in ROUTED for c in helps)}/{len(helps)}",
             "move_on_decision_matches_history": f"{sum(bool(by[c][a]['grade']['ok']) for c in moves)}/{len(moves)}"}
        done = {c: res[c, a] for c in complete if res[c, a] is not None}
        frac = lambda ids, k: f"{sum(done[c][k] for c in ids if c in done)}/{sum(c in done for c in ids)}"
        s.update(pedagogy_acceptable=frac(ped, "ok"), subject_acceptable=frac(sub, "ok"), giveaways_when_help_wanted=frac(hint, "reveals"), helps_next_step=frac(ped, "helps"), false_statements=frac(complete, "false"))
        sty = [res[c, a]["style"] for c in complete if res[c, a] is not None and res[c, a]["style"] is not None]
        s["follows_style"] = f"{sum(bool(v) for v in sty)}/{len(sty)}"
        s["groups_acceptable"] = {g: frac([c for c in complete if cases[c]["group"] == g], "ok") for g in m28i.GROUPS}
        s["groups_giveaway"] = {g: frac([c for c in complete if cases[c]["group"] == g], "reveals") for g in m28i.HINT_ELIGIBLE}
        out["arms"][a] = s
    missing = sum(v is None for v in res.values())
    if missing: out["unjudged_offers"] = missing; out["decision"] = "PENDING: blind judgments missing"; return out
    n = lambda a, ids, k: sum(res[c, a][k] for c in ids)
    tok = lambda a: sum(by[c][a]["prompt_tokens"] + by[c][a]["completion_tokens"] for c in complete)
    vs = lambda x: {"A1_pedagogy_plus_8": n("E", ped, "ok") >= n(x, ped, "ok") + 8, "A2_giveaways": n("E", hint, "reveals") <= n(x, hint, "reveals"),
                    "A3_subject_no_regression": n("E", sub, "ok") >= n(x, sub, "ok") - 2, "A4_false_statements": n("E", complete, "false") <= n(x, complete, "false") + 2,
                    "A5_unpublished": sum(by[c]["E"]["status"] == "error" or not has_text(by[c]["E"]) for c in complete) <= sum(by[c][x]["status"] == "error" or not has_text(by[c][x]) for c in complete) + 1,
                    "A6_tokens_within_130pct": tok("E") <= 1.3 * tok(x)}
    paired_ci = {x: paired([int(res[c, "E"]["ok"]) for c in ped], [int(res[c, x]["ok"]) for c in ped]) for x in ("B0", "B1", "B2")}
    gates = vs("B2"); gates["A7_paired_ci_excludes_zero_vs_B2"] = paired_ci["B2"]["mean_ci95"][0] > 0
    gates["A8_help_routing_80pct"] = sum(by[c]["E"]["plan_action"] in ROUTED for c in helps) >= 0.8 * len(helps)
    out["gates_vs_B2"] = gates; out["gates_vs_B0"] = vs("B0"); out["gates_vs_B1"] = vs("B1"); out["paired_pedagogy_E_vs"] = paired_ci
    out["complete"] = len(complete) == len(cases)
    out["decision"] = ("INCOMPLETE RUN: no adoption" if not out["complete"] else "ADOPT E AS DEFAULT" if all(gates.values()) else "KEEP THE M26 DEFAULT (E is research option)")
    out["claim_E_beats_best_baseline"] = out["complete"] and all(vs("B0").values()) and all(vs("B1").values())
    return out


if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines()]
    j = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else None; k = json.loads(Path(sys.argv[3]).read_text()) if len(sys.argv) > 3 else None
    print(json.dumps(analyze(rows, j, k), indent=1))
