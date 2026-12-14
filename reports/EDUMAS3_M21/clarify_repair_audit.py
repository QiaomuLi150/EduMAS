"""Audit of the M21 clarify-without-question repair on a completed live run (developer analysis, read-only).

usage: clarify_repair_audit.py RUN_DIR REFERENCES_JSON GRADES_JSON LABEL [--out FILE]

For every turn where the repair fired it reports: the offer, the first clarification (quoted back to the model in the repair request on the
provider wire), what the repair produced, the frozen grade, the repair call's own usage, and the exact no-repair counterfactual: without the rule
the turn ends at the recorded first `clarify` action with status `clarification_required`, so the counterfactual grade is "pass" only when the
frozen reference accepts that status and the recorded answer was itself a clarification.
Alignment: repair requests on the wire and repair reconciles in the budget journal are matched in order (the runs had peak concurrency 1); the
script refuses to run if the counts differ or a reconcile's run id has no repair event in the traces.
"""
import hashlib, json, sys

run, refs_path, grades_path, label = sys.argv[1:5]
out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
MARK, END = "CONTAINED NO QUESTION: ", "\nIf the task can be answered"


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


traces = [json.loads(l) for l in open(f"{run}/traces.jsonl")]
by_run = {}
for t in traces:
    ev = [e for e in t["events"] if e["kind"] == "clarify_repair"]
    if ev: by_run[t["run_id"]] = (t["offer_key"], ev[0]["data"]["repaired_to"])
recs = [r for r in map(json.loads, open(f"{run}/stack/b.jsonl")) if r.get("ev") == "reconcile" and "clarify_repair" in (r.get("tag") or "")]
first = []
for l in open(f"{run}/stack/provider_requests_raw.jsonl"):
    if MARK not in l: continue
    body = json.loads(l)["body"]; body = json.loads(body) if isinstance(body, str) else body
    txt = next(m["content"] for m in body["messages"] if isinstance(m.get("content"), str) and MARK in m["content"])
    first.append(txt.split(MARK, 1)[1].split(END, 1)[0])
if not (len(recs) == len(first) == len(by_run)): sys.exit(f"alignment failure: reconciles {len(recs)}, wire repairs {len(first)}, trace repairs {len(by_run)}")
offers = {o["offer_key"] if "offer_key" in o else o.get("key"): o for o in map(json.loads, open(f"{run}/offers.jsonl"))}
refs = json.load(open(refs_path)); grades = json.load(open(grades_path))
gidx = {(g.get("group") or g.get("g"), g["arm"]): bool(g["success"] if "success" in g else g.get("ok")) for g in grades}
rows = []
for rec, reason in zip(recs, first):
    rid = rec["tag"].split(":")[0]
    if rid not in by_run: sys.exit(f"alignment failure: {rid} has no clarify_repair event")
    key, repaired_to = by_run[rid]; _, gid, arm, turn = key.split(":")
    ref = refs[gid]; ref = ref["none_override"] if arm == "none" and ref.get("none_override") else ref
    resp = (offers.get(key) or {}).get("response") or {}
    graded = gidx.get((gid, arm))
    counterfactual = ("clarification_required" in ref["statuses"]) and (graded if repaired_to == "clarify" else True)
    if repaired_to == "complete" and "clarification_required" not in ref["statuses"]: counterfactual = False
    if repaired_to == "clarify": effect = "unchanged (clarified again)"
    elif graded and not counterfactual: effect = "rescued (clarification_required -> correct completed answer)"
    elif not graded: effect = "completed without the answer (status says completed, text says the information is missing)"
    else: effect = "completed"
    u = rec.get("usage") or {}
    rows.append(dict(offer=key, group=gid, arm=arm, turn=turn, first_clarification=reason[:300], first_has_question_mark="?" in reason,
                     repaired_to=repaired_to, final_status=resp.get("status"), final_answer=(resp.get("answer") or "")[:200], graded_success=graded,
                     accepted_statuses=ref["statuses"], no_repair_counterfactual_success=counterfactual, effect=effect,
                     repair_call=dict(prompt_tokens=u.get("prompt_tokens"), completion_tokens=u.get("completion_tokens"), total_tokens=u.get("total_tokens"), latency_s=round(rec.get("latency") or 0, 2))))
all_tok = sum((r.get("usage") or {}).get("total_tokens") or 0 for r in map(json.loads, open(f"{run}/stack/b.jsonl")) if r.get("ev") == "reconcile")
summary = dict(label=label, repairs=len(rows), effects={e: sum(1 for r in rows if r["effect"] == e) for e in sorted({r["effect"] for r in rows})},
               repair_tokens=sum(r["repair_call"]["total_tokens"] or 0 for r in rows), run_provider_tokens=all_tok,
               repair_latency_s=round(sum(r["repair_call"]["latency_s"] for r in rows), 1),
               sources={f: sha(f"{run}/{f}") for f in ("traces.jsonl", "offers.jsonl", "stack/b.jsonl", "stack/provider_requests_raw.jsonl")})
res = dict(summary=summary, rows=rows)
print(json.dumps(summary, indent=1))
for r in rows: print(f"  {r['offer']:<28} {r['repaired_to']:<8} graded={r['graded_success']!s:<5} no_repair={r['no_repair_counterfactual_success']!s:<5} {r['effect']}")
if out: json.dump(res, open(out, "w"), indent=1)
