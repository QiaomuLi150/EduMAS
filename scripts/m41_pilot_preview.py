#!/usr/bin/env python
"""M16-B: retrieval-level PREVIEW of the Phase 8 pilot episodes (no model; lexical surrogate embeddings). Not a utility measurement."""
import sys, asyncio, os, json
sys.path.insert(0, "src"); sys.path.insert(0, "scripts"); sys.path.insert(0, "tests")
os.environ["EDUMAS_M41"] = "1"
from m41_offline_eval import world, LexEmb, Tok
from edumas import evalpilot41 as P, memlab41 as L41
PR = {"visual": ("pref.style", "visual"), "short": ("pref.length", "short"), "steps": ("pref.steps", "step_by_step")}
scs = []
for e in P.episodes():
    t = [x["text"] for x in e["turns"]]; r5 = e["refs"][4]; subj = t[4].split("my ")[1].split(" now")[0]; pref = r5["pref"]
    scs.append({"id": e["id"], "cls": "PILOT", "turns": [("t1", 0, t[0]), ("t2", 1, t[1]), ("t3", 2, t[2])], "ingest_queries": True,
                "queries": [{"text": t[1], "facts": [{"id": "x", "re": subj + ".*", "want": "irrelevant"}]},
                            {"text": t[3], "facts": [{"id": "p", "re": "zzz", "want": "overridden", "m3": PR[pref]}]},
                            {"text": t[4], "facts": [{"id": "cur", "re": subj + ".*" + r5["current"].lower(), "want": "current"}, {"id": "old", "re": subj + ".*" + r5["stale"].lower(), "want": "stale"}, {"id": "p", "re": "zzz", "want": "deliver", "m3": PR[pref]}]}]})
repo, st, raw, m3i, ep, ep41, _ = world("sqlite", LexEmb)
res = asyncio.run(L41.run41(st, raw, Tok(), ("m2plus", "m3", "m41"), mem_index=m3i, episodic41=ep41, scenarios=scs, prefix="pv"))
for a, s in res["summary"].items(): print(a, {k: s[k] for k in ("recall", "current_state_accuracy", "violations", "violation_list", "stale_presented_unmarked", "negative_transfer_lines")})
