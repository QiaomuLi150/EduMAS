"""E1 vs B2 context-isolation ablation. B2 rows come from the m6_frozen campaign (same candidate/config); E1 rows from m6_ctx.
Offline structural preservation check is deterministic (pure function of mode/role/request). Usage: context_ablation.py <ctx_dir> <frozen_dir> <out.json>"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.context import build_context, preservation_check
ctx_dir, fro_dir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
load = lambda p: [json.loads(l) for l in open(p) if l.strip()]
e1 = {r["task_id"]: r for r in load(ctx_dir / "eval_results.jsonl") if r.get("attempted")}
b2 = {r["task_id"]: r for r in load(fro_dir / "eval_results.jsonl") if r.get("attempted") and r["arm"] == "B2"}
tasks = {t["task_id"]: t for t in load(ROOT / "data/eval/frozen_runtime.jsonl")}
ids = [t for t in e1 if t in b2]
R = {"pairs": len(ids), "task_ids": ids, "arms": {}, "per_task": []}
sample_inputs = {"teaching": {"Solution": {"final_answer": "x", "numeric_value": 1.0, "units": None, "steps": ["s"] * 6, "checkable_expression": "1", "assumptions": ["a"]},
                              "Diagnosis": {"misconception": "m", "evidence": ["e"], "predicted_error": "p", "uncertainty": "low", "needs_clarification": False},
                              "CurriculumEvidence": {"concepts": [{"id": "c", "definition": "d" * 200}], "prerequisites": ["p"], "uncovered": False, "graph_version": "v", "retrieval_mode": "m"}},
                 "verifier": {"Intervention": {"mode": "hint", "text": "t", "concept_refs": ["c"], "follow_up": "f"}}}
pres = {}
for mode in ("fixed_role", "compiled"):
    tot = ok = 0; chars = 0
    for tid in ids:
        t = tasks[tid]; req = {k: t[k] for k in ("text", "student_attempt", "intent", "constraint")}
        for role in ("solver", "diagnostic", "teaching", "verifier"):
            text, _ = build_context(mode, role, req, 0, [], sample_inputs.get(role, {}))
            chars += len(text)
            need = {"problem": True} if role in ("solver", "verifier") else ({"problem": True, "student_attempt": True, "constraint": True} if role == "teaching" else {"problem": True, "student_attempt": True})
            p = preservation_check(req, text)
            for k in need:
                if k in p: tot += 1; ok += bool(p[k])
    pres[mode] = {"role_applicable_fields_preserved": f"{ok}/{tot}", "context_chars_total_4roles": chars}
R["structural_preservation_offline"] = pres
def agg(rows):
    return {"n": len(rows), "calls": sum(r["attempts_calls"] for r in rows), "prompt_tokens": sum(r["prompt_tokens"] for r in rows), "completion_tokens": sum(r["completion_tokens"] for r in rows),
            "usage_unknown_attempts": sum(r["usage_unknown_attempts"] for r in rows), "success": sum(1 for r in rows if r["grade"]["outcome"].startswith("compliant")),
            "outcomes": {o: sum(1 for r in rows if r["grade"]["outcome"] == o) for o in {r["grade"]["outcome"] for r in rows}}, "wall_s_sum": round(sum(r["wall_s"] for r in rows), 1)}
R["arms"]["B2"] = agg([b2[t] for t in ids]); R["arms"]["E1"] = agg([e1[t] for t in ids])
for t in ids:
    R["per_task"].append({"task": t, "B2": [b2[t]["grade"]["outcome"], b2[t]["attempts_calls"], b2[t]["prompt_tokens"], b2[t]["completion_tokens"]], "E1": [e1[t]["grade"]["outcome"], e1[t]["attempts_calls"], e1[t]["prompt_tokens"], e1[t]["completion_tokens"]]})
a, b = R["arms"]["B2"], R["arms"]["E1"]
R["input_token_change_pct"] = round(100 * (b["prompt_tokens"] - a["prompt_tokens"]) / a["prompt_tokens"], 1) if a["prompt_tokens"] else None
R["output_token_change_pct"] = round(100 * (b["completion_tokens"] - a["completion_tokens"]) / a["completion_tokens"], 1) if a["completion_tokens"] else None
R["cached_tokens"] = "NOT_OBSERVABLE (server reports no prompt_tokens_details)"
R["conclusion"] = "see OWNER_REPORT: classified from effect size vs observed run-to-run variability"
out.write_text(json.dumps(R, indent=1)); print(json.dumps({k: R[k] for k in ("pairs", "arms", "structural_preservation_offline", "input_token_change_pct", "output_token_change_pct")}, indent=1))
