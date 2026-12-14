#!/usr/bin/env python
"""M15-C.1 end-to-end offline rehearsals through REAL processes (provider <- independent relay <- API, native PostgreSQL + isolated Qdrant prefix), driven by the operator CLI (scripts/m15c_run.py).
  m15c1_campaign_e2e.py --scenario full|restart|restart_kill|runner_kill|unknown --out DIR
Zero live inference: the provider is scripted."""
import argparse, hashlib, json, os, signal, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests")]
import httpx
import m15c_dryrun as D
from m15c1_stack import Stack, PY
from edumas import offers as O
from edumas.evalharness import FileCapture, reconcile, stage_ceilings, ARMS, STARTUP_ENCODER_PROBES_Q

SMALL = ["P001", "P046"]


def revision(): return os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip()


def namespaces(ids): return [f"Q-{g}-{a}" for g in ids for a in ARMS]


def prepare(out: Path, ids):
    out.mkdir(parents=True, exist_ok=True); inputs = D.dev_inputs(); (out / "inputs.json").write_text(json.dumps(inputs)); return out / "inputs.json"


def cli(stack, out, inputs, groups=None, extra=(), timeout=900, wait=True):
    cmd = [PY, "-B", str(ROOT / "scripts/m15c_run.py"), "--stage", "Q", "--api", stack.api, "--inputs", str(inputs), "--out", str(out / "run"), "--capture", str(stack.capture), "--key", stack.key, *(["--groups", *groups] if groups else []), *extra]
    env = {**os.environ, **stack.api_env()}; p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=open(out / "runner.log", "ab"), stderr=subprocess.STDOUT)
    if not wait: return p
    p.wait(timeout=timeout); return p


def operator_repo(stack):
    stack.operator_env(); from edumas.admission import Governor
    from edumas.config import Config
    from edumas.storage import Repo
    cfg = Config.load(); repo = Repo("postgres", dsn=cfg.postgres_dsn); return repo, Governor(repo, running_candidate=stack.revision)


def records(out): 
    p = out / "run" / "offers.jsonl"; return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def campaign_id(out):
    import sqlite3; return json.loads(sqlite3.connect(out / "run" / "state.sqlite").execute("SELECT v FROM meta WHERE k='campaign'").fetchone()[0])


def snapshot(stack, repo, gov, keys):
    return {k: {"join": {x: (lambda j: j[x])(O.export_join(repo, gov, k)) for x in ("journal_sha256",)}, "run_id": (O.export_join(repo, gov, k).get("run") or {}).get("run_id"), "resp_sha": hashlib.sha256(json.dumps((O.export_join(repo, gov, k).get("run") or {}).get("response"), sort_keys=True).encode()).hexdigest(),
                "receipts": [(O.export_join(repo, gov, k).get("pre_receipt") or {}).get("sha256"), (O.export_join(repo, gov, k).get("terminal_receipt") or {}).get("sha256")]} for k in keys}


def scenario(name, out: Path, ids=SMALL):
    if name == "full": ids = json.load(open(D.M15A2 / "OPERATIONAL_BATCH.json"))["stage_Q_group_ids"]
    out.mkdir(parents=True, exist_ok=True); inputs = prepare(out, ids); stack = Stack(out / "stack", revision(), namespaces(ids)); rep = {"scenario": name, "groups": ids, "revision": revision()}
    try:
        stack.start(); repo, gov = operator_repo(stack); cap = FileCapture(stack.capture)
        if name in ("restart", "restart_kill"):
            p = cli(stack, out, inputs, ids); recs = records(out); keys = [r["offer_key"] for r in recs]; before = snapshot(stack, repo, gov, keys); ps0, cap0 = stack.provider_stats(), cap.mark()
            rep["first_run"] = {"exit": p.returncode, "offers": len(recs), "statuses": sorted({r["status"] for r in recs})}; rep["api_stop_return_code"] = stack.restart_api(kill=(name == "restart_kill")); rep["new_api_pid"] = stack.procs["api"].pid
            import sqlite3; lease = json.loads(sqlite3.connect(out / "run" / "state.sqlite").execute("SELECT v FROM meta WHERE k='lease'").fetchone()[0])
            c = httpx.Client(base_url=stack.api, timeout=60); H = {"Authorization": "Bearer " + stack.key}; results = []
            for r in recs:      # ORDINARY arm replay on a brand-new API process: same session, same key, same body, same reservation
                body = {k: v for k, v in r["request"].items() if k in ("text", "intent", "constraint", "student_attempt", "output_format")}; resv = r["reservation"]["resv_id"]
                a = c.post(f"/v1/sessions/{r['session_id']}/turns?arm={r['arm']}&resv_id={resv}&lease_id={lease}", json={**body, "idempotency_key": r["offer_key"]}, headers=H)
                other_arm = "A0" if r["arm"] != "A0" else "A4"; b = c.post(f"/v1/sessions/{r['session_id']}/turns?arm={other_arm}&resv_id={resv}&lease_id={lease}", json={**body, "idempotency_key": r["offer_key"]}, headers=H)
                results.append({"key": r["offer_key"], "replay_status": a.status_code, "same_run": a.status_code == 200 and a.json().get("run_id") == r["run_id"], "same_answer": a.status_code == 200 and a.json().get("answer") == r["response"]["answer"],
                                "cross_arm_status": b.status_code, "cross_arm_leaks_result": "run_id" in b.json() or "answer" in b.json()})
            after = snapshot(stack, repo, gov, keys); ps1, cap1 = stack.provider_stats(), cap.mark()
            rep["replay"] = {"offers": len(results), "all_200_same_run_same_answer": all(x["replay_status"] == 200 and x["same_run"] and x["same_answer"] for x in results), "all_cross_arm_409_no_result": all(x["cross_arm_status"] == 409 and not x["cross_arm_leaks_result"] for x in results),
                             "extra_provider_requests": (ps1["gen"] - ps0["gen"], ps1["enc"] - ps0["enc"]), "extra_capture_lines": cap1 - cap0, "journal_receipts_unchanged": before == after, "ledger_outcomes_sample": [o["outcome"] for o in O.export_join(repo, gov, keys[0])["offers"]]}
        elif name == "full":
            p = cli(stack, out, inputs, None, timeout=3000); rep["exit"] = p.returncode; recs = records(out); summ = json.loads((out / "run" / "summary.json").read_text())
            gov_status = summ["campaign"]; rec = reconcile(recs, gov_status, cap.since(0), json.loads((out / "run" / "config_lock.json").read_text())["ceilings"]); rep["reconciliation"] = rec; rep["summary"] = {k: summ[k] for k in ("stop_reason", "offer_status_counts", "close_out")}
            rep["offers"] = len(recs); rep["unique"] = len({r["offer_key"] for r in recs}) == len(recs); rep["join_problems"] = [r["offer_key"] for r in recs if r["join_problems"]]
        elif name == "runner_kill":
            ttl = 25; p = cli(stack, out, inputs, ids, extra=["--ttl-s", str(ttl), "--no-release-on-stop"], wait=False); t = time.time()
            while len(records(out)) < 7 and time.time() - t < 300: time.sleep(0.3)
            p.send_signal(signal.SIGKILL); p.wait(); n1 = len(records(out)); cid = campaign_id(out); st1 = gov.status(cid); rep["killed_after_offers"] = n1; rep["reserved_after_kill"] = {"attempts": st1["reserved_attempts"], "embeddings": st1["reserved_embeddings"]}
            time.sleep(ttl + 3); reaped = gov.reap(); st2 = gov.status(cid); rep["after_expiry"] = {"reaped": reaped, "reserved_attempts": st2["reserved_attempts"], "reserved_embeddings": st2["reserved_embeddings"], "invariant_ok": st2["invariant_ok"], "admission_gate": st2["admission_gate"]}
            p2 = cli(stack, out, inputs, ids, extra=["--ttl-s", "3600"]); recs = records(out); rep["resume_exit"] = p2.returncode; rep["offers_total"] = len(recs); rep["unique"] = len({r["offer_key"] for r in recs}) == len(recs); rep["statuses"] = sorted({r["status"] for r in recs}); st3 = gov.status(cid); rep["final"] = {"reserved_attempts": st3["reserved_attempts"], "used_attempts": st3["used_attempts"], "invariant_ok": st3["invariant_ok"]}
        elif name == "unknown":
            stack.ctl(block_gen_at=6); p = cli(stack, out, inputs, ids, extra=["--offer-deadline-s", "6"], timeout=600); recs = records(out); bad = [r for r in recs if r["status"] != "done"]
            rep["non_done"] = [{"key": r["offer_key"], "status": r["status"], "capture": r["capture"], "reservation": r["reservation"]["status"], "join_problems": r["join_problems"]} for r in bad]; stack.ctl(release=True); time.sleep(1)
            summ = json.loads((out / "run" / "summary.json").read_text()); rep["offers"] = len(recs); rep["stop_reason"] = summ["stop_reason"]; rep["capture_unknown_starts_total_after_release"] = None
            lines = [json.loads(l) for l in stack.capture.read_text().splitlines()]; starts = {c["id"] for c in lines if c.get("phase") == "start"}; ends = {c["id"] for c in lines if c.get("phase") == "end"}; rep["relay_unmatched_starts_after_release"] = len(starts - ends); rep["relay_error_ends"] = sum(1 for c in lines if c.get("phase") == "end" and c.get("status", 200) != 200)
        rep["relay_capture_lines"] = cap.mark(); rep["provider_stats"] = stack.provider_stats()
    finally:
        (out / "report.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str)); stack.cleanup()
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--scenario", required=True); ap.add_argument("--out", required=True); ap.add_argument("--ids", nargs="*"); a = ap.parse_args()
    r = scenario(a.scenario, Path(a.out) / a.scenario, a.ids or SMALL); print(json.dumps(r, indent=1, sort_keys=True, default=str)[:3500])
