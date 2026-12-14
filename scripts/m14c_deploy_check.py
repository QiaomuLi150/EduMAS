"""M14-C inference-free deployment check of the durable routes on the REAL stack (actual API, PostgreSQL). Sends NO generation and NO embedding request (no worker is started).
  m14c_deploy_check.py phase1 --api URL --candidate SHA --state FILE     submit / validate / replay / readback
  (restart the API process)
  m14c_deploy_check.py phase2 --api URL --state FILE                     the queued workflow and its reservation binding survived the restart"""
import argparse, json, os, subprocess, sys, uuid
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("phase"); ap.add_argument("--api", default="http://127.0.0.1:8800"); ap.add_argument("--candidate"); ap.add_argument("--state", required=True); a = ap.parse_args()
R = []
def chk(name, ok, detail=""): R.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail and not ok else ""), flush=True)
def op(*args): return json.loads(subprocess.run([sys.executable, str(ROOT / "scripts/m14a_campaign.py"), *args], capture_output=True, text=True, env=os.environ, cwd=ROOT).stdout.strip().splitlines()[-1])
c = httpx.Client(base_url=a.api, timeout=30); REQ = {"text": "A ball is dropped from rest from 45 m. How long to fall? g=9.81", "student_attempt": "t = 45/9.81", "intent": "hint", "constraint": "hint_only"}
if a.phase == "phase1":
    sid = c.post("/v1/sessions").json()["session_id"]; camp = "m14c_" + uuid.uuid4().hex[:6]
    op("create", "--id", camp, "--candidate", a.candidate, "--attempts", "40", "--tokens", "20000", "--embeddings", "4", "--turn-attempts", "12", "--turn-tokens", "6000"); lease = op("lease", "--id", camp, "--candidate", a.candidate)["lease_id"]
    ids = op("reserve", "--id", camp, "--lease", lease, "--group", camp + "g", "--arm", "a:12:6000:2", "--arm", "b:12:6000:0"); q = f"resv_id={ids['a']}&lease_id={lease}"
    r = c.post(f"/v1/sessions/{sid}/workflows", json=REQ); chk("submission without a reservation refused (403)", r.status_code == 403, r.text)
    r = c.post(f"/v1/sessions/{sid}/workflows?resv_id=rv_nope&lease_id={lease}", json=REQ); chk("unknown reservation refused (403)", r.status_code == 403, r.text)
    r = c.post(f"/v1/sessions/{sid}/workflows?{q}", json={**REQ, "idempotency_key": "d1"}); j = r.json(); chk("durable submission accepted (202) and queued, no inference", r.status_code == 202 and j["status"] == "queued" and j["tickets"] == [], r.text)
    r2 = c.post(f"/v1/sessions/{sid}/workflows?{q}", json={**REQ, "idempotency_key": "d1"}); chk("same idempotency key replays the same workflow (200)", r2.status_code == 200 and r2.json()["wf_id"] == j["wf_id"], r2.text)
    r = c.post(f"/v1/sessions/{sid}/workflows?resv_id={ids['b']}&lease_id={lease}", json={"text": "Please check my answer.", "intent": "check", "idempotency_key": "d2"}); chk("clarification has no durable form (422)", r.status_code == 422, r.text)
    r = c.post(f"/v1/sessions/{sid}/workflows?{q}", json={**REQ, "idempotency_key": "other"}); chk("a reservation binds to one workflow (403)", r.status_code == 403, r.text)
    r = c.get(f"/v1/workflows/{j['wf_id']}"); g = r.json(); chk("status readback: queued, allowance bound to the reservation, no tickets, no receipts yet", r.status_code == 200 and g["status"] == "queued" and g["allowance"] == {"attempts": 12, "tokens": 6000, "embeddings": 2} and not g["tickets"] and not g["receipts"]["pre"], r.text)
    chk("unknown workflow 404", c.get("/v1/workflows/wf_nope").status_code == 404)
    st = op("status", "--id", camp); chk("campaign untouched: reservations held, nothing charged, invariant ok", st["used_attempts"] == 0 and st["reserved_attempts"] == 24 and st["invariant_ok"], st)
    Path(a.state).write_text(json.dumps({"wf_id": j["wf_id"], "camp": camp, "sid": sid}))
else:
    S = json.loads(Path(a.state).read_text()); r = c.get(f"/v1/workflows/{S['wf_id']}"); g = r.json()
    chk("after an API restart the workflow is still queued and bound", r.status_code == 200 and g["status"] == "queued" and g["allowance"]["attempts"] == 12 and g["session_id"] == S["sid"], r.text)
    st = op("status", "--id", S["camp"]); chk("campaign reservations survived the restart, nothing charged", st["used_attempts"] == 0 and st["reserved_attempts"] == 24 and st["invariant_ok"], st)
    m = c.get("/metrics").text; chk("metrics endpoint healthy", "edumas_requests_arrived_total" in m or "edumas_queue_depth" in m)
print("DEPLOY-CHECK", a.phase, "PASS" if all(R) else "FAIL", f"{sum(R)}/{len(R)}"); sys.exit(0 if all(R) else 1)
