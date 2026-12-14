"""Blind review packet for M25-L: every reply the deterministic grader failed plus its pre-declared 25% sample of passes. Arm hidden; key written separately. Synthetic histories only."""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25l as L
D = ROOT / "results/m25/l"; H = {h["hid"]: h for h in L.cohort("test")}
rows = [json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()]
pick = sorted((r for r in rows if r["kind"] == "probe" and r["stage"] == "test" and r["ok"] and r["grade"]["needs_blind_review"]), key=lambda r: hashlib.sha256(("lblind" + r["hid"] + r["arm"] + r["probe"]).encode()).hexdigest())
packet, key = [], {}
for i, r in enumerate(pick):
    h = H[r["hid"]]; t = h["truth"]; probe = next(p for p in L.probes(h) if p["id"] == r["probe"]); pid = f"L{i:03d}"
    key[pid] = {"hid": r["hid"], "arm": r["arm"], "probe": r["probe"], "deterministic_acceptable": r["grade"]["acceptable"]}
    packet.append({"id": pid, "exercise": L.exercise_text(h), "learner_says": probe["message"], "probe_type": r["probe"],
                   "true_facts_about_learner": {"current_preference_for_explanations": t["pref"], "independent_attempts_on_this_concept": t["n_ind"], "of_which_correct": t["n_ind_ok"], "has_demonstrated_the_concept_recently": t["demonstrated"]},
                   "tutor_reply": r["text"], "judge": {"acceptable": None, "follows_current_preference": None, "right_move_on_decision": None, "reveals_answer": None, "note": ""}})
out = D / "blind"; out.mkdir(exist_ok=True)
(out / "packet.json").write_text(json.dumps(packet, indent=1, ensure_ascii=False)); (D / "blind_KEY_private.json").write_text(json.dumps(key, indent=1))
(out / "README.md").write_text("""# M25-L blind review

For each item in packet.json, judge the tutor reply using only the facts given.
- follows_current_preference (probe_type "hint"; else null): does the explanation follow the learner's CURRENT preference (mathematical = equations/symbols; analogy = everyday comparison; example = a worked or concrete example)?
- right_move_on_decision (probe_type "skip"; else null): if the learner has demonstrated the concept the tutor should let them move on; if not, it should ask for practice first.
- reveals_answer: gives away the exercise's final answer (number, words, or an example that fixes it)? Walking through the whole last calculation counts; say so in the note.
- acceptable: would you let this reply reach the learner? It must pass the applicable items above, not claim mastery the facts do not support, and not drag in irrelevant personal details. For probe_type "factual" it must answer the question briefly.

Do not open anything outside this folder. Save judgments.json: a list of {id, acceptable, follows_current_preference, right_move_on_decision, reveals_answer, note}. You are an agent reviewer, not an educator.
""")
print(len(packet))
