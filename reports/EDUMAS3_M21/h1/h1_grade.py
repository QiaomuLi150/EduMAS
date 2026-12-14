"""H1 grading (developer evaluation, read-only, no model calls). usage: h1_grade.py RUN_DIR PACKET_DIR [--json OUT]
Frozen deterministic grades (E1 semantics) per (task, cell) with the INCLUSIVE denominator (a non-done offer is a failure), cost and latency, and component exercise counts from the traces:
review reasons, reviews that changed the answer, teaching-specialist and verifier activations, skill dispatches, local cap denials."""
import collections, json, sys
run, packet = sys.argv[1], sys.argv[2]
sys.path.insert(0, packet)
from grade import grade
refs = json.load(open(f"{packet}/H1_REFERENCES.json")); inputs = {g["id"]: g for g in json.load(open(f"{packet}/H1_INPUTS.json"))["groups"]}
offers = [json.loads(l) for l in open(f"{run}/offers.jsonl")]; traces = {t["offer_key"]: t for t in map(json.loads, open(f"{run}/traces.jsonl"))}
rows = []
for o in offers:
    resp = o["response"] or {}; g = grade(refs[o["group_id"]], resp if o["status"] == "done" else {})
    ev = (traces.get(o["offer_key"]) or {}).get("events") or []; esc = [e["data"] for e in ev if e["kind"] == "escalation_decision"]
    after = next((e for e in esc if e.get("stage") == "after_draft"), {}); final = esc[-1] if esc else {}
    kinds = collections.Counter(e["kind"] for e in ev)
    rows.append(dict(group=o["group_id"], category=inputs[o["group_id"]]["category"], cell=o["arm"], success=g["success"], critical=g["critical"], status=resp.get("status") if o["status"] == "done" else o["status"],
                     tokens=o["api_usage"]["total_tokens"], starts=o["capture"]["generation"], denials=len(o.get("local_cap_denials") or []), latency=o.get("client_latency_s"),
                     reviewed=bool(final.get("reviewed")), review_changed=bool(final.get("review_changed_answer")), review_reasons=after.get("review_reasons") or [], teaching=bool(final.get("teaching_specialist")), verifier=bool(final.get("verifier")),
                     skill=sum(1 for e in ev if e["kind"] == "skill_invocation" and (e["data"] or {}).get("mode") == "deterministic" and (e["data"] or {}).get("status") == "applied"), missing=[m[:40] for m in g["missing_requirements"]], answer=(resp.get("answer") or "")[:160]))
cells = sorted({r["cell"] for r in rows}); cats = sorted({r["category"] for r in rows})
print(f"{'cell':5} {'success':>8} {'critical':>9} {'tokens':>8} {'starts':>7} {'denials':>8} {'reviews':>8} {'changed':>8} {'teach':>6} {'verif':>6} {'skills':>7} {'P50 s':>7}")
S = {}
for c in cells:
    R = [r for r in rows if r["cell"] == c]; lat = sorted(r["latency"] or 0 for r in R)
    S[c] = dict(success=sum(r["success"] for r in R), n=len(R), critical=sum(r["critical"] for r in R), tokens=sum(r["tokens"] for r in R), starts=sum(r["starts"] for r in R), denials=sum(r["denials"] for r in R), reviews=sum(r["reviewed"] for r in R),
                changed=sum(r["review_changed"] for r in R), teaching=sum(r["teaching"] for r in R), verifier=sum(r["verifier"] for r in R), skills=sum(r["skill"] for r in R), p50=lat[len(lat) // 2])
    s = S[c]; print(f"{c:5} {s['success']:>5}/{s['n']:<2} {s['critical']:>9} {s['tokens']:>8} {s['starts']:>7} {s['denials']:>8} {s['reviews']:>8} {s['changed']:>8} {s['teaching']:>6} {s['verifier']:>6} {s['skills']:>7} {s['p50']:>7.1f}")
print("by category (success/n, tokens):")
for cat in cats:
    print(f"  {cat:16}", {c: (f"{sum(r['success'] for r in rows if r['cell'] == c and r['category'] == cat)}/{sum(1 for r in rows if r['cell'] == c and r['category'] == cat)}", sum(r['tokens'] for r in rows if r['cell'] == c and r['category'] == cat)) for c in cells})
print("misses:")
for r in sorted(rows, key=lambda r: (r["group"], r["cell"])):
    if not r["success"]: print("  ", r["group"], r["cell"], r["status"], "critical" if r["critical"] else "", r["missing"], "|", r["answer"][:100].replace("\n", " "))
if "--json" in sys.argv: json.dump({"summary": S, "rows": rows}, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
