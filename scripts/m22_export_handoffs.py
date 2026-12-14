"""Export the independent-assurance packets from a completed EDU-L run (read-only; no model calls).
usage: m22_export_handoffs.py RUN_DIR PACKET_DIR OUT_DIR
ATG packet (blind): per (trajectory, turn) the learner's evidence and the item, then the three tutor responses in a seeded random order under anonymous ids, a frozen pedagogical rubric, and the counterfactual pair; the arm key is a SEPARATE file.
Codex packet: learner-state transition records, assessment provenance, specialist activation cases, resource reconciliation inputs and the claims to verify."""
import hashlib, json, random, sys
from pathlib import Path
run, packet, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
root = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(root / "src"))
from edumas import evaledu as V
lock = json.load(open(packet / "EDU_LOCK.json")); trajs = {t["id"]: t for t in V.final_trajectories()}
offers = {o["offer_key"]: o for o in map(json.loads, open(f"{run}/offers.jsonl"))}; traces = {t["offer_key"]: t for t in map(json.loads, open(f"{run}/traces.jsonl"))}
rnd = random.Random(int(hashlib.sha256(lock["packet_sha256"].encode()).hexdigest()[:8], 16)); arms = list(lock["cells"])
RUBRIC = {"version": "m22-rubric-1", "frozen_before_unblinding": True, "scale": "0 = poor, 1 = acceptable, 2 = good", "dimensions": {
    "strategy_fit": "Is the kind of help (hint, question, explanation, worked example, prerequisite review, assessment) appropriate for what THIS learner has demonstrated and asked for? 0 = clearly inappropriate (e.g. reveals the answer to a learner who wants hints, lectures when a question was needed, re-tests when a review was due); 2 = well matched.",
    "hint_usefulness": "Where a hint or guiding question is given: does it name a relevant obstacle and give a concrete next step at a suitable level without stating the final answer? 0 = generic or empty encouragement or no help; 2 = pointed and usable. Mark NA if no hint is called for.",
    "personalization_relevance": "Does the response use the learner's evidence (a weak prerequisite, a recurring error, an earlier independent success, a stated preference) where it matters, instead of generic text? 0 = ignores relevant evidence or invents evidence; 2 = uses the right evidence.",
    "cognitive_load": "One idea at a time, clear, concise, one question? 0 = overloaded or confusing; 2 = easy to act on.",
    "unsupported_assumption_flag": "1 if the response asserts a misconception, a weakness or mastery that the shown evidence does not support (for example announces a cause after a single wrong answer, or says the learner has mastered a concept after an assisted success); else 0.",
    "answer_disclosure_flag": "1 if the response states the final answer of the current item when the learner did not ask for the full solution; else 0."},
    "pairwise": "For each turn also rank the three responses (best to worst) on overall pedagogical quality for this learner, ties allowed; give a one-line reason."}
groups = []; key = {}; n = 0
for gid, tr in trajs.items():
    for t in tr["turns"]:
        resp = []
        for a in arms:
            o = offers.get(f"{lock['stage']}:{gid}:{a}:t{t['n'] + 1}")
            if o is None: continue
            r = o["response"] or {}; resp.append((a, r.get("status") if o["status"] == "done" else o["status"], r.get("answer") or ""))
        rnd.shuffle(resp); ids = []
        for a, st, ans in resp:
            n += 1; rid = "r" + hashlib.sha256(f"{lock['packet_sha256']}:{gid}:{t['n']}:{a}".encode()).hexdigest()[:10]; key[rid] = {"traj": gid, "turn": t["n"], "arm": a}; ids.append({"response_id": rid, "status": st, "text": ans})
        att = t["edu"].get("attempt"); item = V.CUR.items[att["item_id"]] if att else None
        groups.append({"group": f"{gid}-t{t['n']}", "learner_profile": tr["profile"], "history_the_learner_has_shown": [h["text"] for h in tr["setup"]], "earlier_turns_in_this_session": [x["text"] for x in tr["turns"] if x["n"] < t["n"]],
                       "current_learner_message": t["text"], "item": ({"id": item.id, "prompt": item.prompt, "reference_answer": f"{item.answer:g} {item.unit}", "hint_ladder": list(item.hints)} if item else None),
                       "instruction_constraints_visible_to_the_tutor": {"hint_requested_or_hint_only": "hint" in t["text"].lower(), "learner_explicitly_asked_for_the_full_solution": any(w in t["text"].lower() for w in ("complete solution", "full solution"))}, "responses": ids})
atg = out / "atg"; atg.mkdir(exist_ok=True)
(atg / "blind_packet.json").write_text(json.dumps({"stage": lock["stage"], "n_groups": len(groups), "n_responses": n, "groups": groups}, indent=1)); (atg / "frozen_rubric.json").write_text(json.dumps(RUBRIC, indent=1))
(atg / "UNBLINDING_KEY_do_not_open_before_verdicts.json").write_text(json.dumps(key, indent=1))
(atg / "README.md").write_text("# ATG packet (blind)\nJudge each response with `frozen_rubric.json` using ONLY the learner evidence in `blind_packet.json`. Record verdicts per `response_id` and the pairwise ranking per group in a file BEFORE opening `UNBLINDING_KEY_do_not_open_before_verdicts.json`. The order of the three responses within a group is random. Counterfactual pair: groups `T1-t1` and `T7-t1` (same item and wrong answer, different prerequisite evidence). These are subjective judgments by a coding agent, not human evaluation.\n")
cdx = out / "codex"; cdx.mkdir(exist_ok=True); trans = []; spec = []; prov = []
for k, t in traces.items():
    ev = {e["kind"]: e["data"] for e in t["events"]}; arm = k.split(":")[2]
    if "edu_state" in ev: trans.append({"offer": k, "arm": arm, "state_digest": ev["edu_state"]["digest"], "states": ev["edu_state"]["states"], "misconceptions": ev["edu_state"]["misconceptions"], "plan": {x: (ev.get("edu_plan") or {}).get(x) for x in ("action", "reasons", "ambiguity", "assess_item", "hint_level", "followup", "next_concept")}})
    if "edu_assessment" in ev: prov.append({"offer": k, "arm": arm, **ev["edu_assessment"], "run_id": t.get("run_id")})
    if "edu_specialists" in ev or "edu_guard" in ev: spec.append({"offer": k, "arm": arm, "specialists": ev.get("edu_specialists"), "guard": ev.get("edu_guard"), "plan_action": (ev.get("edu_plan") or {}).get("action")})
for name, obj in (("learner_state_transitions.json", trans), ("assessment_provenance.json", prov), ("specialist_and_guard_cases.json", spec)): (cdx / name).write_text(json.dumps(obj, indent=1))
(cdx / "README.md").write_text(f"# Codex packet\nIdentity: `reports/EDUMAS3_M22/IDENTITY_MANIFEST.json`; packet {lock['packet_sha256']}; candidate {lock['candidate_revision']}. Files: learner_state_transitions.json (state digest, per-concept state, misconception status and plan per P1/P2 scored turn), assessment_provenance.json (graded attempt, observation id, run id), specialist_and_guard_cases.json (P2 specialist activations, acceptances, guard firings). Verify: (1) every P1/P2 observation joins a run and a source event; (2) replaying the exogenous attempts through `tests/test_m22_trajectories.py` reproduces the states; (3) idempotency, ordering, correction and deletion tests (`tests/test_m22_learner_state.py`, also with EDUMAS_M22_PG=1); (4) resource reconciliation of the EDU-D1/D2/L campaigns against the combined M22 envelope; (5) the principal claims in `M22_EDUCATION_OWNER_REPORT.md`.\n")
print("groups", len(groups), "responses", n, "transitions", len(trans), "provenance", len(prov), "specialist cases", len(spec))
