"""Export execution observations in the codex_policy_opt schema (reports/.../execution_policy.schema.json v1): PRE-ROUTING features only, policy name, config receipt digest, objective quality, costs.
No router is trained. Policy names: single_specialist(B0) skill_first(S1) collaborative(B2) independent_verification(B1) escalation(E2)."""
import hashlib, json, re, sqlite3, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from edumas.skills import Registry
rows = [json.loads(l) for l in open(ROOT / "reports/EDUMAS3_M83/routing/rows.jsonl")]; cases = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "data/eval/skill_routing_dev2.jsonl")}
con = sqlite3.connect(ROOT / "data/edumas_m83.sqlite"); skills = sorted(Registry().specs); out = []; sch = json.load(open(ROOT / "codex_memory_eval/execution_policy.schema.json"))
H = lambda s: hashlib.sha256(s.encode()).hexdigest()
for r in rows:
    c = cases[r["id"]]; rec = con.execute("SELECT receipt_sha256 FROM run_receipts WHERE run_id=?", (r["run_id"],)).fetchone()
    obs = {"task_id": f"{r['id']}", "source_group": c["category"], "repeat": 0, "input_sha256": H(c["text"]), "config_sha256": rec[0] if rec else H("missing"),
           "features": {"task_family": c["category"].split("_")[0], "request_tokens": max(1, len(c["text"]) // 4), "has_unit": bool(re.search(r"\b(km|m/s|kg|lb|mph|miles?|inch(?:es)?|feet|foot|liters?|gallons?|hours?|seconds?|grams?|ounces?|degC|degF|kPa|atm)\b", c["text"], re.I)),
                        "available_skills": skills, "session_turn_count": 0, "verification_requested": bool(re.search(r"(?i)\b(verify|check|is (?:it|this) (?:right|correct))\b", c["text"]))},
           "declared_feasible_policies": ["single_specialist", "skill_first", "collaborative", "independent_verification", "escalation"], "policy": "skill_first", "deterministic_policy": "skill_first", "status": r["status"] if r["status"] in ("completed", "abstained", "failed", "timed_out", "clarification_required") else "failed",
           "quality_grader_revision": "m83-routing-v1", "objective_quality": (1.0 if r["success"] else 0.0), "attempts": r["attempts"], "input_tokens": r["prompt_tokens"], "output_tokens": r["completion_tokens"], "total_tokens": r["prompt_tokens"] + r["completion_tokens"], "wall_ms": round(r["wall_s"] * 1000, 1),
           "_arm_routing_config": r["arm"]}   # extra key is stripped below
    arm = obs.pop("_arm_routing_config"); obs["task_id"] = f"{obs['task_id']}@{arm}"; out.append(obs)
req = set(sch["required"]); allowed = set(sch["properties"]); bad = [o["task_id"] for o in out if not req <= set(o) or set(o) - allowed]
Path(ROOT / "reports/EDUMAS3_M83/m9_policy_observations.jsonl").write_text("\n".join(json.dumps(o) for o in out) + "\n"); print(len(out), "observations; schema-key violations:", bad[:3])
