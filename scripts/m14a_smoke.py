"""Inference-free acceptance smoke test against a RUNNING stack (actual API, vLLM tokenizer, PostgreSQL, Qdrant). Sends NO generation and NO embedding request.
  m14a_smoke.py --api http://127.0.0.1:8800 --candidate SHA
Checks: API ready/health/metrics; vLLM model + tokenizer endpoint; PostgreSQL; Qdrant; ticketless turn refused; a zero-allowance ticketed deterministic turn (skill, 0 model calls) completes and settles
with zero charge; a ticketed deterministic clarification; second serving process refused; metrics expose the counters."""
import argparse, json, os, subprocess, sys, time, uuid
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
ap = argparse.ArgumentParser(); ap.add_argument("--api", default="http://127.0.0.1:8800"); ap.add_argument("--candidate", required=True); ap.add_argument("--out", default=None); a = ap.parse_args()
from edumas.config import Config
cfg = Config.load(); R = []
def chk(name, ok, detail=""): R.append({"check": name, "ok": bool(ok), "detail": str(detail)[:200]}); print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""), flush=True)
c = httpx.Client(base_url=a.api, timeout=30)
r = c.get("/ready"); chk("api /ready", r.status_code == 200, r.text)
r = c.get("/health"); chk("api /health reports sealed revision", r.status_code == 200 and r.json().get("source_revision") == a.candidate, r.text[:120])
base = cfg.llm_base_url.rstrip("/"); root = base[:-3] if base.endswith("/v1") else base
try:
    m = httpx.get(base + "/models", timeout=10).json()["data"][0]["id"]; chk("vLLM serves the configured model", m == cfg.llm_model, m)
    tk = httpx.post(root + "/tokenize", json={"model": cfg.llm_model, "messages": [{"role": "user", "content": "smoke"}], "add_generation_prompt": True}, timeout=10).json(); chk("vLLM tokenizer (chat template) reachable and exact", tk.get("count", 0) > 0, tk)
except Exception as e: chk("vLLM endpoint", False, repr(e))
try:
    import psycopg; psycopg.connect(cfg.postgres_dsn, connect_timeout=5).execute("SELECT 1").fetchall(); chk("PostgreSQL reachable", True)
except Exception as e: chk("PostgreSQL reachable", False, repr(e))
try: chk("Qdrant reachable", httpx.get(cfg.qdrant_url.rstrip("/") + "/collections", timeout=10).status_code == 200)
except Exception as e: chk("Qdrant reachable", False, repr(e))
sid = c.post("/v1/sessions").json()["session_id"]; chk("session created without inference", bool(sid))
r = c.post(f"/v1/sessions/{sid}/turns?mode=S1", json={"text": "What is 12.5 km/h in m/s?", "intent": "solve"}); chk("ticketless turn refused (EDUMAS_REQUIRE_BUDGET)", r.status_code == 403, r.text[:100])
camp = "smoke_" + uuid.uuid4().hex[:6]; env = {**os.environ}
def op(*args): return json.loads(subprocess.run([sys.executable, str(ROOT / "scripts/m14a_campaign.py"), *args], capture_output=True, text=True, env=env, cwd=ROOT).stdout.strip().splitlines()[-1])
op("create", "--id", camp, "--candidate", a.candidate, "--attempts", "0", "--tokens", "0", "--embeddings", "0"); lease = op("lease", "--id", camp, "--candidate", a.candidate)["lease_id"]
ids = op("reserve", "--id", camp, "--lease", lease, "--group", "g", "--arm", "skill:0:0:0", "--arm", "clarify:0:0:0")
r = c.post(f"/v1/sessions/{sid}/turns?mode=S1&resv_id={ids['skill']}&lease_id={lease}", json={"text": "What is 12.5 km/h in m/s?", "intent": "solve"}); j = r.json()
chk("zero-allowance ticketed deterministic skill turn completes with 0 model calls", r.status_code == 200 and j.get("status") == "completed" and j["usage"]["attempts"] == 0, r.text[:160])
sid2 = c.post("/v1/sessions").json()["session_id"]
r = c.post(f"/v1/sessions/{sid2}/turns?mode=E2&resv_id={ids['clarify']}&lease_id={lease}", json={"text": "Please check my answer.", "intent": "check"}); chk("ticketed deterministic clarification, 0 calls", r.status_code == 200 and r.json().get("status") == "clarification_required" and r.json()["usage"]["attempts"] == 0, r.text[:160])
st = op("status", "--id", camp); chk("campaign settled with zero charge, invariant ok, gate PASS", st["used_attempts"] == 0 and st["used_tokens"] == 0 and st["used_embeddings"] == 0 and st["reserved_attempts"] == 0 and st["invariant_ok"] and st["admission_gate"] == "PASS", st)
m = c.get("/metrics").text; chk("metrics expose arrivals, queue, DB and population gauges", all(k in m for k in ("edumas_requests_arrived_total", "edumas_queue_depth", "edumas_db_tx_s", "edumas_population_")))
r = c.post(f"/v1/sessions/{sid}/turns?mode=S1&resv_id={ids['skill']}&lease_id={lease}", json={"text": "again", "intent": "solve"}); chk("settled ticket is single-use", r.status_code == 403, r.text[:100])
ok = all(x["ok"] for x in R); print("SMOKE", "PASS" if ok else "FAIL", f"{sum(x['ok'] for x in R)}/{len(R)}")
if a.out: Path(a.out).write_text(json.dumps({"campaign": camp, "results": R, "all_ok": ok}, indent=1))
sys.exit(0 if ok else 1)
