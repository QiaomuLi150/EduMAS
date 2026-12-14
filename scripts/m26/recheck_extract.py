"""M26 live re-check of the extractor after the rule fix, on the M25-E test messages never sent to a model before. Same pass rules as extract_check.py.
usage: recheck_extract.py OUT.json [--plan]"""
import asyncio, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts/m26")]
import extract_check as X
from edumas.bench import m25e as E
from edumas.edu import extract_hybrid as H, live_extract as LE, numwords
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget

test = E.load("test")
used = {c["id"] for c in E.live_sample(test)} | {json.loads(l)["case"] for l in (ROOT / "results/m26/extract_check/rows.jsonl").read_text().splitlines()}
cases = [c for c in test if c["id"] not in used]
need = sum(not LE._from_rules(H._curriculum_with_external_exercise(c["context"]), c["message"], X.pend, [])[0] and bool(numwords.values(c["message"])) for c in cases)
if "--plan" in sys.argv: print({"messages": len(cases), "requests_needed": need, "controls": sum(c["stratum"] == "control" for c in cases)}); sys.exit()
out = Path(sys.argv[1]); assert not out.exists(), "single-use"


async def run():
    llm = LLM(Config.load(), Ledger(out.with_suffix(".ledger.json"), need, 10 ** 7)); rows = []
    for c in cases:
        r = await LE.extract_attempt(llm, H._curriculum_with_external_exercise(c["context"]), c["message"], X.pend, RequestBudget(max_calls=1, deadline_s=60))
        rows.append({"case": c["id"], "answers": [a["answer"] for a in r["attempts"]], "source": r["source"], "model_called": r["model_called"], "error": r["error"]})
    await llm.aclose(); return rows

rows = asyncio.run(run()); by = {r["case"]: r for r in rows}
score = lambda pred, c: E.score_one({**H.empty(), "attempts": pred}, c["label"])
prod = [score(by[c["id"]]["answers"], c) for c in cases]; base = [score(X.default_answer(c), c) for c in cases]


def summ(ss):
    has = [i for i, c in enumerate(cases) if c["label"]["attempt"]]
    return {**E.aggregate(ss), "answer_messages_captured": f"{sum(ss[i]['tp'] > 0 for i in has)}/{len(has)}", "messages_with_a_false_answer": sum(bool(s["fp"]) for s in ss),
            "false_on_controls": sum(s["fp"] for s, c in zip(ss, cases) if c["stratum"] == "control")}


p, b = summ(prod), summ(base); diff = E.paired_f1_bootstrap(prod, base)
ok = {"f1_gain_at_least_0.20": (p["f1"] or 0) - (b["f1"] or 0) >= 0.20, "interval_above_0": diff[1] > 0, "precision_at_least_0.80": (p["precision"] or 0) >= 0.80, "no_false_answer_on_controls": p["false_on_controls"] == 0}
res = {"messages": len(cases), "controls": sum(c["stratum"] == "control" for c in cases), "requests": sum(r["model_called"] for r in rows), "errors": sum(bool(r["error"]) for r in rows),
       "rules_only_default": b, "hybrid_after_fix": p, "wrong_by_source": {s: sum(bool(sc["fp"]) for sc, c in zip(prod, cases) if by[c["id"]]["source"] == s) for s in ("rules", "model")},
       "f1_difference_mean_lo_hi": list(diff), "pass_rules": ok, "passed": all(ok.values())}
out.write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
