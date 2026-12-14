"""Validate the five execution policies against the ACTUAL code: topology per request type (scripted model; structure only), tools, verification, budgets, applicability."""
import asyncio, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "tests"))
tmp = Path(tempfile.mkdtemp())
os.environ.update(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "i.sqlite"), EDUMAS_LEDGER_PATH=str(tmp / "l.json"), EDUMAS_BUDGET_LOG=str(tmp / "b.jsonl"), EDUMAS_RETRIEVAL="local_alias", EDUMAS_SKILLS="0", EDUMAS_MEMORY="0")
from conftest import FakeLLM
from edumas.service import Service, MODES, POLICY_ALIASES
from edumas.tools import PERMISSIONS
s = Service(); s.exec.llm = FakeLLM(s.cfg); s.llm = s.exec.llm; s.exec.node_timeout = 5.0
REQS = {"equation": {"text": "Hey, can you work out what x is when 9x - 5 = 31?", "intent": "solve"}, "word_problem": {"text": "A ball is dropped from rest from 45 m. How long to fall?", "intent": "solve"},
        "tutor_hint_only": {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81", "intent": "hint", "constraint": "hint_only"}, "check_without_attempt": {"text": "Check my answer.", "intent": "check"}}
inv = {"limits": {"max_calls_per_request": s.cfg.limits.max_calls_per_request, "request_deadline_s": s.cfg.limits.request_deadline_s, "node_timeout_s": s.exec.node_timeout, "max_concurrent_gen": s.cfg.limits.max_concurrent_gen}, "tool_permissions": {k: sorted(v) for k, v in PERMISSIONS.items()}, "policies": {}}
for name, mode in POLICY_ALIASES.items():
    m = MODES[mode]; rec = {"mode": mode, "kind": m["kind"], "settings": {k: v for k, v in m.items()}, "topology_by_request": {}}
    for rk, req in REQS.items():
        try:
            r = asyncio.run(s.turn(s.repo.create_session(), req, mode=mode)); rec["topology_by_request"][rk] = {"status": r.status, "route": r.route, "nodes": [e["node"] for e in r.node_executions] or ["(single agent call)"], "calls": r.calls, "recoveries": len(r.recoveries), "detail": (r.detail or "")[:90]}
        except Exception as e: rec["topology_by_request"][rk] = {"error": f"{type(e).__name__}: {str(e)[:100]}"}
    inv["policies"][name] = rec
json.dump(inv, open(ROOT / "reports/EDUMAS3_M9B/policy_inventory.json", "w"), indent=1); print(json.dumps({k: {r: (v.get("nodes"), v.get("calls"), v.get("status")) for r, v in d["topology_by_request"].items()} for k, d in inv["policies"].items()}, indent=0))
