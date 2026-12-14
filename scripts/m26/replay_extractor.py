"""Offline re-measurement of the PRODUCTION hybrid extractor (edu/live_extract.py) on M25-E's 96 live cases, replaying the model replies recorded by that run. No model call.
Caveat: the recorded replies were generated from E's prompt context; production sends the exercise text. This measures the decision logic around the model, not the production prompt."""
import asyncio, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.bench import m25e as E
from edumas.edu import extract_hybrid as H, live_extract as LE

rows = [json.loads(l) for l in (ROOT / "results/m25/e/rows.jsonl").read_text().splitlines()]
replies = {r["case"]: r["reply"] for r in rows if r["arm"] == "X1" and r["ok"]}
cases = E.live_sample(E.load("test"))


class Recorded:
    def __init__(self, text): self.text = text
    async def chat(self, *a, **k): return {"text": self.text, "usage": None}


async def run(check_echo=True):
    out = []; real = LE._check_model_value
    if not check_echo: LE._check_model_value = lambda item, span, value: None
    try:
        for c in cases:
            cur = H._curriculum_with_external_exercise(c["context"])
            r = await LE.extract_attempt(Recorded(replies[c["id"]]), cur, c["message"], {"item_id": "EXT", "concept": "alg.linear_eq", "hints_used": 0, "solution_shown": False}, None)
            pred = {**H.empty(), "attempts": [a["answer"] for a in r["attempts"]]}
            out.append((c, r, E.score_one(pred, c["label"])))
    finally: LE._check_model_value = real
    return out


def summarise(res):
    m = E.aggregate([s for _, _, s in res])
    # the product grades ONE answer per turn: did the message with a labelled answer yield a correct one?
    has = [(c, r) for c, r, _ in res if c["label"]["attempt"]]
    got = sum(any(abs(a["answer"] - g) < 1e-3 * max(1, abs(g)) for a in r["attempts"] for g in c["label"]["attempt"]) for c, r in has)
    wrong = sum(1 for c, r, s in res if s["fp"])
    return {**m, "answer_messages_correctly_captured": f"{got}/{len(has)}", "messages_with_a_false_answer": f"{wrong}/{len(res)}",
            "false_on_controls": sum(s["fp"] for c, _, s in res if c["stratum"] == "control"), "model_calls": sum(r["model_called"] for _, r, _ in res)}


if __name__ == "__main__":
    prod = summarise(asyncio.run(run(True))); no_echo = summarise(asyncio.run(run(False)))
    rules = []
    for c in cases:
        cur = H._curriculum_with_external_exercise(c["context"]); a, _ = LE._from_rules(cur, c["message"], {"item_id": "EXT", "concept": "alg.linear_eq", "hints_used": 0, "solution_shown": False}, [])
        r = {"attempts": a, "model_called": False}; rules.append((c, r, E.score_one({**H.empty(), "attempts": [x["answer"] for x in a]}, c["label"])))
    base = []
    from edumas.edu import natural
    for c in cases:
        cur = H._curriculum_with_external_exercise(c["context"]); ex = natural.extract(cur, c["message"], {"item_id": "EXT", "concept": "alg.linear_eq", "hints_used": 0, "solution_shown": False})
        r = {"attempts": ex.attempts[:1], "model_called": False}; base.append((c, r, E.score_one({**H.empty(), "attempts": [x["answer"] for x in r["attempts"]]}, c["label"])))
    out = {"cases": len(cases), "current_default_rules_first_answer": summarise(base), "new_rules_only": summarise(rules), "production_hybrid": prod, "production_hybrid_without_echo_check": no_echo}
    d = ROOT / "evidence/m26"; d.mkdir(parents=True, exist_ok=True); (d / "extractor_replay.json").write_text(json.dumps(out, indent=1) + "\n"); print(json.dumps(out, indent=1))
