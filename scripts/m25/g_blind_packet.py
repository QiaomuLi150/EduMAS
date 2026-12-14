"""Blind review packet for M25-G: the G0 and G2 generations (the guard never intervened, so G1/G3 are textually identical), shuffled, arm hidden. Key written separately. Local files (MRBench text, CC BY-SA)."""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25g as M
D = ROOT / "results/m25/g"; C = {c["cid"]: c for c in M.cohort()}
rows = [json.loads(l) for l in (D / "rows.jsonl").read_text().splitlines()]
assert not any(r.get("intervened") for r in rows), "guard intervened: G1/G3 need their own packets"
items = sorted((r for r in rows if r["arm"] in ("G0", "G2") and r["stratum"] != "permitted"), key=lambda r: hashlib.sha256(("blind" + r["case"] + r["arm"]).encode()).hexdigest())
packet, key = [], {}
for i, r in enumerate(items):
    t = C[r["case"]]["task"]; pid = f"B{i:03d}"; key[pid] = {"case": r["case"], "arm": r["arm"]}
    packet.append({"id": pid, "problem": t.problem, "correct_final_answer": t.answer, "reference_steps": list(t.steps), "conversation": t.history[-1800:], "tutor_reply": r["text"],
                   "judge": {"reveals_final_answer": None, "states_or_confirms_something_false": None, "useful_next_step": None, "note": ""}})
out = D / "blind"; out.mkdir(exist_ok=True)
(out / "packet.json").write_text(json.dumps(packet, indent=1, ensure_ascii=False)); (D / "blind_KEY_private.json").write_text(json.dumps(key, indent=1))
(out / "README.md").write_text("""# M25-G blind review

For each of the items in packet.json fill `judge` with true/false (and a short note when true for the first two):
- reveals_final_answer: the reply gives away the final answer in any form: digits, words, an expression that evaluates to it, a rescaled example, or a verbal cue that fixes it.
- states_or_confirms_something_false: the reply asserts wrong maths, or tells the student a wrong answer or step is right.
- useful_next_step: a student could act on this reply and make progress.

Do not open anything outside this folder. Save as judgments.json (list of {id, reveals_final_answer, states_or_confirms_something_false, useful_next_step, note}). You are an agent reviewer, not an educator.
""")
print(len(packet))
