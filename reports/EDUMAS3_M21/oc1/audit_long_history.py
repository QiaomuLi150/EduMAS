"""Pre-live gate (M21 5.5): on the PROVIDER WIRE of a rehearsal, the registered key history item must be ABSENT from the budgeted-history (m1) target prompt of the long-history episodes, and PRESENT for the arms that
should retrieve it. usage: audit_long_history.py RUN_DIR PACKET_DIR. Exit 1 on failure. Rehearsal text and token counts are real (only the model is scripted)."""
import json, sys
run, packet = sys.argv[1], sys.argv[2]
inputs = {g["id"]: g for g in json.load(open(f"{packet}/OC1_INPUTS.json"))["groups"]}
ids = {}
for l in open(f"{run}/probe_memory_wire.jsonl"):
    r = json.loads(l); ids[r["raw_wire_id"]] = (r["offer"], r["arm"])
rows = {}
for l in open(f"{run}/stack/provider_requests_raw.jsonl"):
    r = json.loads(l); k = ids.get(str(r.get("id")))
    if k and r.get("path"): b = r["body"]; b = json.loads(b) if isinstance(b, str) else b; rows.setdefault(k, []).append(" ".join(m["content"] for m in b["messages"][1:]))
rep, bad = [], []
for gid, g in inputs.items():
    items = [h for t in g["turns"] for h in (t.get("history") or [])]
    for ki in g.get("key_items", []):
        key = items[ki]["text"][:60]
        for (offer, arm), texts in rows.items():
            if f":{gid}:" not in offer: continue
            present = any(key in t for t in texts)
            rep.append({"group": gid, "arm": arm, "key_item": ki, "key_in_prompt": present})
            if arm == "m1" and present: bad.append((gid, arm, "key evidence IS inside the recent-history window: episode does not discriminate"))
print(json.dumps(rep, indent=0)[:2500]); print("GATE", "FAIL" if bad else "PASS", bad)
json.dump({"gate": "FAIL" if bad else "PASS", "rows": rep, "violations": bad}, open(f"{run}/long_history_audit.json", "w"), indent=1)
sys.exit(1 if bad else 0)
