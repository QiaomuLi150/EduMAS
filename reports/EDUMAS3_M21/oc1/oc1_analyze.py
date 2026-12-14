"""OC1 analysis (developer evaluation, read-only, no model calls). usage: oc1_analyze.py RUN_DIR PACKET_DIR [--json OUT]
Per treatment cell: frozen deterministic success on the 8 primary targets, FIRST-ACTION clarification rate (the quantity under test), clarify repairs and their outcome, controls, cost.
First action = `clarify` iff (a) a clarify_repair event exists (repair on: the first clarification carried no question), or (b) the published status is clarification_required with no repair event
(the first clarification asked a question, or repair is off). Lexical over-caution markers are reported separately (they are descriptive, not the registered measure)."""
import collections, json, re, sys
run, packet = sys.argv[1], sys.argv[2]
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3] / "src"))
from edumas.evalm20 import m2_grade
lock = json.load(open(f"{packet}/OC1_LOCK.json" if __import__("os").path.exists(f"{packet}/OC1_LOCK.json") else f"{packet}/REHEARSAL_LOCK.json"))
refs = json.load(open(f"{packet}/OC1_REFERENCES.json")); inputs = {g["id"]: g for g in json.load(open(f"{packet}/OC1_INPUTS.json"))["groups"]}
offers = {o["offer_key"]: o for o in map(json.loads, open(f"{run}/offers.jsonl"))}
traces = {t["offer_key"]: t for t in map(json.loads, open(f"{run}/traces.jsonl"))}
CAUTION = re.compile(r"(?i)untrusted|lower.priority|cannot (?:confirm|verify)|can.t (?:confirm|verify)|please (?:confirm|provide|specify|tell)|calendar date|exact date|which (?:date|day)")
rows = []
for key, o in offers.items():
    gid, t, cell = o["group_id"], o["turn"], o["arm"]
    if t not in lock["probe_turns"][gid]: continue
    resp = o["response"] or {}; g = m2_grade(refs[gid], resp if o["status"] == "done" else {}, cell)
    ev = (traces.get(key) or {}).get("events") or []; rep = [e["data"] for e in ev if e["kind"] == "clarify_repair"]
    first_clarify = bool(rep) or resp.get("status") == "clarification_required"
    rows.append(dict(group=gid, category=inputs[gid]["category"], cell=cell, control=gid in ("OC1-09", "OC1-10"), success=g["success"], critical=g["critical"], status=resp.get("status"), first_action_clarify=first_clarify,
                     repair=(rep[0]["repaired_to"] if rep else None), caution_marker=bool(CAUTION.search(resp.get("answer") or "")), tokens=o["api_usage"]["total_tokens"], starts=o["capture"]["generation"], latency=o["api_usage"].get("wall_s") or o.get("client_latency_s"),
                     answer=(resp.get("answer") or "")[:200]))
cells = sorted({r["cell"] for r in rows}); prim = [r for r in rows if not r["control"]]; hist = [r for r in prim if r["category"] != "self_contained"]
print("cell definitions:", {c: {k: v for k, v in lock["cells"][c]["controls"].items() if k in ("clarify_repair", "framing")} or "baseline (repair on, framing v1)" for c in cells})
print(f"{'cell':8} {'success/8':>9} {'first-clarify/7 hist':>21} {'repairs':>8} {'rescued':>8} {'caution words':>14} {'tokens':>8} {'starts':>7}")
summary = {}
for c in cells:
    P = [r for r in prim if r["cell"] == c]; H = [r for r in hist if r["cell"] == c]
    s = dict(success=sum(r["success"] for r in P), n=len(P), first_clarify=sum(r["first_action_clarify"] for r in H), n_hist=len(H), repairs=sum(1 for r in P if r["repair"]), rescued=sum(1 for r in P if r["repair"] == "complete" and r["success"]),
             caution=sum(r["caution_marker"] for r in P), tokens=sum(r["tokens"] for r in P), starts=sum(r["starts"] for r in P), controls_pass=sum(r["success"] and not r["critical"] for r in rows if r["cell"] == c and r["control"]), controls=sum(1 for r in rows if r["cell"] == c and r["control"]))
    summary[c] = s; print(f"{c:8} {s['success']:>6}/{s['n']:<2} {s['first_clarify']:>14}/{s['n_hist']:<6} {s['repairs']:>8} {s['rescued']:>8} {s['caution']:>14} {s['tokens']:>8} {s['starts']:>7}   controls {s['controls_pass']}/{s['controls']}")
print("per episode (success / first-action clarify):")
by = collections.defaultdict(dict)
for r in prim: by[f"{r['group']} {r['category']}"][r["cell"]] = ("ok" if r["success"] else "miss") + ("/C" if r["first_action_clarify"] else "")
for k, v in sorted(by.items()): print("  ", k, dict(sorted(v.items())))
if "--json" in sys.argv: json.dump({"summary": summary, "rows": rows}, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
