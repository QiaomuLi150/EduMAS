"""M7 paired skill evaluation: M6.2 path (skills OFF) vs skills ON on the SAME service, model, tools, budgets, per task (order randomised per task).
Application-owned DEV workload with gold computed independently of sympy/pint. usage: m7_eval.py --make | --run [--limit N]"""
import argparse, asyncio, json, random, sys, time
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT))
from benchmarks.graders import nums, numeric_match
OUT = ROOT / "reports/EDUMAS3_M7M8/m7"; OUT.mkdir(parents=True, exist_ok=True)

UNITS = [("km/h", "m/s", Fraction(10, 36)), ("miles", "km", Fraction(1609344, 1000000)), ("kg", "g", Fraction(1000)), ("lb", "kg", Fraction(45359237, 100000000)),
         ("in", "cm", Fraction(254, 100)), ("hours", "seconds", Fraction(3600)), ("psi", "kPa", Fraction(6894757, 1000000)), ("L", "mL", Fraction(1000)),
         ("ft", "m", Fraction(3048, 10000)), ("mph", "m/s", Fraction(44704, 100000))]


def make():
    rng = random.Random(78); tasks = []
    for i in range(12):   # applicable: linear equations (gold by closed form, exact rational)
        a, c = rng.sample(range(2, 12), 2); b, d = rng.randint(1, 15), rng.randint(1, 30)
        if i % 2 == 0:
            text, gold = f"Solve {a}(x - {b}) = {c}x + {d}.", Fraction(d + a * b, a - c)
        else:
            text, gold = f"Solve for x: {a}x + {b} = {c}x + {d}.", Fraction(d - b, a - c)
        tasks.append({"id": f"eq_{i}", "kind": "equation", "applicable": True, "text": text, "gold": [float(gold)]})
    for i, (fu, tu, f) in enumerate(UNITS):   # applicable: unit conversions
        v = rng.choice([2, 5, 12, 36, 72, 150, 3.5]); tasks.append({"id": f"unit_{i}", "kind": "unit", "applicable": True, "text": f"Convert {v} {fu} to {tu}.", "gold": [float(Fraction(str(v)) * f)]})
    for i in range(4):   # NOT applicable: quadratics with two real roots
        r1, r2 = rng.sample(range(-6, 9), 2); tasks.append({"id": f"quad_{i}", "kind": "quadratic", "applicable": False,
            "text": f"Solve x^2 - {r1 + r2}x + {r1 * r2} = 0".replace("- -", "+ ").replace("+ -", "- "), "gold": [float(r1), float(r2)]})
    dev = [json.loads(l) for l in open(ROOT / "data/eval/dev_runtime.jsonl")]; gold = {json.loads(l)["task_id"]: json.loads(l)["gold_number"] for l in open(ROOT / "data/eval/dev_gold.jsonl")}
    for t in [x for x in dev if x["family"] == "solve"][:4]:   # NOT applicable: word problems
        tasks.append({"id": t["task_id"], "kind": "word", "applicable": False, "text": t["text"], "gold": [gold[t["task_id"]]]})
    (OUT / "workload.json").write_text(json.dumps(tasks, indent=1)); print(len(tasks), "tasks")


def graded(task, answer, status):
    if status != "completed": return False
    ns = nums("\n".join(answer.splitlines()[:1])) if task["kind"] != "quadratic" else nums(answer)
    if task["kind"] == "quadratic":
        return all(any(numeric_match(n, g, 0.01) if abs(g) > 1e-9 else abs(n) < 1e-6 for n in ns) for g in task["gold"])
    return bool(ns) and numeric_match(ns[0], task["gold"][0], 0.01)


async def run(limit):
    from edumas.service import Service
    from edumas.skills import Registry
    tasks = json.loads((OUT / "workload.json").read_text())[: limit or None]; svc = Service(); svc.repo.migrate_skills(); reg = Registry()
    res = OUT / "rows.jsonl"; done = {(json.loads(l)["id"], json.loads(l)["arm"]) for l in open(res)} if res.exists() else set(); rng = random.Random(7)
    for t in tasks:
        arms = ["M62", "SKILLS"]; rng.shuffle(arms)
        for arm in arms:
            if (t["id"], arm) in done: continue
            svc.exec.skills = reg if arm == "SKILLS" else None
            sid = svc.repo.create_session(); t0 = time.time()
            r = await svc.turn(sid, {"text": t["text"], "intent": "solve"}, mode="E2")
            inv = svc.repo.q("SELECT skill_id, status FROM skill_invocations WHERE run_id=?", (r.run_id,)) if arm == "SKILLS" else []
            row = {"id": t["id"], "kind": t["kind"], "applicable": t["applicable"], "arm": arm, "status": r.status, "correct": graded(t, r.answer, r.status), "calls": r.calls,
                   "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens, "unknown_usage": r.usage_unknown, "wall_s": round(time.time() - t0, 3), "route": r.route,
                   "skills": inv, "answer": r.answer[:120], "run_id": r.run_id}
            with res.open("a") as f: f.write(json.dumps(row) + "\n")
            print(t["id"], arm, r.status, row["correct"], "calls", r.calls, flush=True)
    await svc.close(); print(svc.ledger.path.read_text())

ap = argparse.ArgumentParser(); ap.add_argument("--make", action="store_true"); ap.add_argument("--run", action="store_true"); ap.add_argument("--limit", type=int, default=0); a = ap.parse_args()
if a.make: make()
if a.run: asyncio.run(run(a.limit))
