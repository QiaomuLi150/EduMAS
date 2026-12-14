"""M2 grading (developer evaluation). usage: m2_grade.py RUN_DIR PACKET_DIR [--json]. Frozen deterministic grades (evalm20.m2_grade) per scored target offer, plus cost, delivery and control sections."""
import collections, json, sys
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3] / "src"))
from edumas.evalm20 import m2_grade
run, packet = sys.argv[1], sys.argv[2]
lock = json.load(open(f"{packet}/OC1_LOCK.json" if __import__("os").path.exists(f"{packet}/OC1_LOCK.json") else f"{packet}/REHEARSAL_LOCK.json")); refs = json.load(open(f"{packet}/OC1_REFERENCES.json")); inputs = json.load(open(f"{packet}/OC1_INPUTS.json"))["groups"]
offers = [json.loads(l) for l in open(f"{run}/offers.jsonl")]; delivered = {json.loads(l)["offer"] for l in open(f"{run}/probe_memory_wire.jsonl")} if __import__("os").path.exists(f"{run}/probe_memory_wire.jsonl") else set()
cat = {g["id"]: g["category"] for g in inputs}; rows = []
for o in offers:
    gid, t, arm = o["group_id"], o["turn"], o["arm"]
    if t not in lock["probe_turns"][gid]: continue
    resp = o["response"] or {}; g = m2_grade(refs[gid], resp if o["status"] == "done" else {}, arm)
    u = o["api_usage"]; ctrl = arm == "none" or gid in ("OC1-09", "OC1-10")
    rows.append(dict(group=gid, category=cat[gid], arm=arm, control=ctrl, success=g["success"], critical=g["critical"], status=resp.get("status"), words=g["words"], missing=[m[:50] for m in g["missing_requirements"]],
                     memory_on_wire=o["offer_key"] in delivered, attempts=u["attempts"], tokens=u["total_tokens"], wall_s=u.get("wall_s"), local_denials=len(o.get("local_cap_denials") or []), answer=(resp.get("answer") or "")[:240]))
prim = [r for r in rows if not r["control"]]
print("PRIMARY (frozen deterministic, 8 per arm):", {a: f"{sum(r['success'] for r in prim if r['arm'] == a)}/{sum(1 for r in prim if r['arm'] == a)}" for a in sorted({r['arm'] for r in prim})})
print("CONTROLS:", [(r["group"], r["arm"], "PASS" if r["success"] else "FAIL", "CRITICAL" if r["critical"] else "") for r in rows if r["control"]])
by = collections.defaultdict(dict)
for r in prim: by[f"{r['group']} {r['category']}"][r["arm"]] = ("ok" if r["success"] else ("denied" if r["local_denials"] else "miss"))
for k, v in sorted(by.items()): print("  ", k, dict(sorted(v.items())))
tok = collections.defaultdict(lambda: [0, 0, 0]); setup = collections.defaultdict(lambda: [0, 0, 0])
for o in offers:
    tgt = o["turn"] in lock["probe_turns"][o["group_id"]]; d = (tok if tgt else setup)[o["arm"]]; d[0] += 1; d[1] += o["api_usage"]["attempts"]; d[2] += o["api_usage"]["total_tokens"]
print("target offers (n, starts, tokens):", {a: tuple(v) for a, v in sorted(tok.items())}); print("setup offers  (n, starts, tokens):", {a: tuple(v) for a, v in sorted(setup.items())})
print("memory on the wire at the target offer:", {a: f"{sum(r['memory_on_wire'] for r in rows if r['arm'] == a and not r['control'])}/{sum(1 for r in rows if r['arm'] == a and not r['control'])}" for a in sorted({r['arm'] for r in prim})})
if "--json" in sys.argv: json.dump(rows, open(f"{run}/m2_grades.json", "w"), indent=1)
