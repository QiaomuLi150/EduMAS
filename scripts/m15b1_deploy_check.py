"""M15-B.1 inference-free deployment check of the arm adapter on the REAL stack (actual API, native PostgreSQL, Qdrant reachable). Sends NO generation and NO embedding request: only deterministic
zero-allowance turns (skill, clarification). Run after `scripts/m14a_stack.sh start PORT` with EDUMAS_ARMS=1.
  m15b1_deploy_check.py --api URL --candidate SHA"""
import argparse, json, os, subprocess, sys, uuid
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
ap = argparse.ArgumentParser(); ap.add_argument("--api", required=True); ap.add_argument("--candidate", required=True); a = ap.parse_args(); R = []
def chk(name, ok, detail=""): R.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail and not ok else ""), flush=True)
def op(*args): return json.loads(subprocess.run([sys.executable, str(ROOT / "scripts/m14a_campaign.py"), *args], capture_output=True, text=True, env=os.environ, cwd=ROOT).stdout.strip().splitlines()[-1])
c = httpx.Client(base_url=a.api, timeout=30); camp = "m15b1_" + uuid.uuid4().hex[:6]
op("create", "--id", camp, "--candidate", a.candidate, "--attempts", "0", "--tokens", "0", "--embeddings", "0", "--turn-attempts", "4", "--turn-tokens", "6000"); lease = op("lease", "--id", camp, "--candidate", a.candidate)["lease_id"]
ids = op("reserve", "--id", camp, "--lease", lease, "--group", camp + "g", "--arm", "a:0:0:0", "--arm", "b:0:0:0", "--arm", "c:0:0:0", "--arm", "d:0:0:0")
sid = c.post("/v1/sessions").json()["session_id"]; body = {"text": "Please check my answer.", "intent": "check"}      # ambiguous: deterministic clarification, zero dispatch
def go(arm, key, rv, b=body, ctl=None):
    q = f"?arm={arm}&resv_id={rv}&lease_id={lease}" + (f"&controls={json.dumps(ctl)}" if ctl else ""); return c.post(f"/v1/sessions/{sid}/turns{q}", json={**b, "idempotency_key": key})
r1 = go("A0", "dep-1", ids["a"]); chk("arm offer A0 accepted (clarification, zero dispatch)", r1.status_code == 200 and r1.json()["status"] == "clarification_required" and r1.json()["usage"]["attempts"] == 0, r1.text)
r2 = go("A0", "dep-1", ids["b"]); chk("identical replay returns the original run", r2.status_code == 200 and r2.json()["run_id"] == r1.json()["run_id"], r2.text)
r3 = go("A4", "dep-1", ids["c"]); chk("same key, other arm refused (409), no result", r3.status_code == 409 and "run_id" not in r3.json(), r3.text)
r4 = go("A0", "dep-1", ids["d"], ctl={"personalization": False}); chk("same key, changed controls refused (409)", r4.status_code == 409, r4.text)
chk("no arm offer without idempotency key (400)", c.post(f"/v1/sessions/{sid}/turns?arm=A0&resv_id={ids['d']}&lease_id={lease}", json=body).status_code == 400)
chk("unknown arm refused (400)", c.post(f"/v1/sessions/{sid}/turns?arm=A9", json={**body, "idempotency_key": "x"}).status_code == 400)
from edumas.admission import Governor
from edumas.config import Config
from edumas.storage import Repo
from edumas import offers
cfg = Config.load(); repo = Repo(cfg.backend, cfg.sqlite_path, cfg.postgres_dsn); gov = Governor(repo, running_candidate=a.candidate); j = offers.export_join(repo, gov, "dep-1")
chk("offer ledger: new, replay, 2 mismatches; join verifies one-to-one", [o["outcome"] for o in j["offers"]] == ["new", "replay", "rejected_mismatch", "rejected_mismatch"] and offers.verify_join(j) == [], offers.verify_join(j))
st = op("status", "--id", camp); chk("campaign untouched: nothing charged, invariant ok, gate PASS", st["used_attempts"] == 0 and st["used_embeddings"] == 0 and st["invariant_ok"] and st["admission_gate"] == "PASS", st)
print("M15B1-DEPLOY-CHECK", "PASS" if all(R) else "FAIL", f"{sum(R)}/{len(R)}"); sys.exit(0 if all(R) else 1)
