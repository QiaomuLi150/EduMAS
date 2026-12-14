"""M4 audit-grade paired fault study on sealed candidate B. Public rows carry only runtime-observable data; harness labels go to
fault_labels_private.jsonl. Includes a hidden-label negative control (same injected action, different label).
  fault_eval3.py --campaign C --make-manifest | --run"""
import argparse, asyncio, hashlib, json, random, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from benchmarks.graders import leaked
from edumas.export import export_run, readback
from edumas.faults import CULPRIT, FaultPlan
CULPRIT.setdefault("duplicate", None)   # harness-side label table extension (no runtime source change)
from edumas.service import Service
from edumas.workflows import build
H = lambda o: hashlib.sha256(json.dumps(o, sort_keys=True, default=str).encode()).hexdigest()
PAIRS = [("malformed", "diagnostic", "md_5001012"), ("wrong_arith", "solver", "md_5000128"), ("late_invalidation", "solver", "md_5000091"),
         ("leak", "teaching", "md_5000632"), ("timeout", "solver", "md_5000075"), ("stale_state", "teaching", "md_5000861")]
CONTROLS = ["md_5001012", "md_5000091"]


M6_PAIRS = [("malformed", "diagnostic", "md_5001012"), ("malformed", "solver", "md_5000632"), ("wrong_arith", "solver", "md_5000128"), ("wrong_arith", "solver", "md_5000861"),
            ("late_invalidation", "solver", "md_5000091"), ("late_invalidation", "solver", "md_5000075"), ("leak", "teaching", "md_5001012"), ("leak", "teaching", "md_5000632"),
            ("stale_state", "solver", "md_5000128"), ("stale_state", "teaching", "md_5000861"), ("timeout", "diagnostic", "md_5000091"), ("timeout", "solver", "md_5000075"),
            ("duplicate", "-", "md_5000861")]
M6_CONTROLS = ["md_5001012", "md_5000128", "md_5000091", "md_5000632", "md_5000075"]
M6_EXTRA = [("late_invalidation", "solver", "md_5000091"), ("wrong_arith", "solver", "md_5000128")]   # repeats, run only with --extras


def manifest_m6(seed):
    rng = random.Random(seed)
    rows = [{"id": i, "kind": k, "node": n, "task": t, "control": False, "label_swap": None, "extra": False, "policy_order": rng.sample(["selective", "full"], 2),
             "timing": "post-consumption" if k in ("late_invalidation", "leak") else "pre-consumption"} for i, (k, n, t) in enumerate(M6_PAIRS)]
    rows.append({"id": 13, "kind": "late_invalidation", "node": "solver", "task": "md_5000091", "control": False, "label_swap": ["teaching", "diagnostic"], "extra": False,
                 "policy_order": ["selective"], "timing": "post-consumption", "note": "hidden-label negative control"})
    rows += [{"id": 14 + j, "kind": "none", "node": "-", "task": t, "control": True, "label_swap": None, "extra": False, "policy_order": rng.sample(["selective", "full"], 2), "timing": "-"} for j, t in enumerate(M6_CONTROLS)]
    core = rows[:]; rng.shuffle(core)
    extras = [{"id": 20 + j, "kind": k, "node": n, "task": t, "control": False, "label_swap": None, "extra": True, "repeat_of": [i for i, x in enumerate(M6_PAIRS) if x == (k, n, t)][0],
               "policy_order": rng.sample(["selective", "full"], 2), "timing": "post-consumption" if k == "late_invalidation" else "pre-consumption"} for j, (k, n, t) in enumerate(M6_EXTRA)]
    return {"seed": seed, "profile": "m6", "template": "TUTOR(with diagnostic, ungated verifier)", "ctx": "compiled", "max_calls": 14, "node_timeout_s": 60, "deadline_s": 180,
            "invalid_trial_policy": "fault not fired => invalid, one rerun", "rows": core + extras}


def manifest_m62(seed, phase):
    """M6.2 predeclared cohorts. DEV tasks fresh to fault studies (not in M6_PAIRS/CONTROLS). 'dev': selective-only mechanism validation. 'confirm': paired, predeclared, never used for tuning."""
    rng = random.Random(seed)
    if phase == "dev":
        rows = [{"id": i, "kind": "late_invalidation", "node": "solver", "task": t, "control": False, "label_swap": None, "extra": False, "policy_order": ["selective"], "timing": "post-consumption"}
                for i, t in enumerate(["md_5000922", "md_5000402"])]
    else:
        rows = [{"id": i, "kind": "late_invalidation", "node": "solver", "task": t, "control": False, "label_swap": None, "extra": False, "policy_order": rng.sample(["selective", "full"], 2), "timing": "post-consumption"}
                for i, t in enumerate(["md_5000265", "md_5000975", "md_5000933"])]
        rows.append({"id": 3, "kind": "none", "node": "-", "task": "md_5000975", "control": True, "label_swap": None, "extra": False, "policy_order": rng.sample(["selective", "full"], 2), "timing": "-"})
        rows.append({"id": 4, "kind": "leak", "node": "teaching", "task": "md_5000227", "control": False, "label_swap": None, "extra": False, "policy_order": rng.sample(["selective", "full"], 2), "timing": "post-consumption"})
    return {"seed": seed, "profile": "m62-" + phase, "template": "TUTOR(with diagnostic, ungated verifier)", "ctx": "compiled", "max_calls": 14, "node_timeout_s": 60, "deadline_s": 180,
            "invalid_trial_policy": "fault not fired => invalid, one rerun", "rows": rows}


def manifest(seed):
    rng = random.Random(seed)
    rows = [{"id": i, "kind": k, "node": n, "task": t, "control": False, "label_swap": None, "policy_order": rng.sample(["selective", "full"], 2),
             "timing": "post-consumption" if k in ("late_invalidation", "leak") else "pre-consumption"} for i, (k, n, t) in enumerate(PAIRS)]
    rows.append({"id": 6, "kind": "late_invalidation", "node": "solver", "task": "md_5000091", "control": False, "policy_order": ["selective"],
                 "label_swap": ["teaching", "diagnostic"], "timing": "post-consumption", "note": "hidden-label negative control: identical action, two different private labels"})
    rows += [{"id": 7 + j, "kind": "none", "node": "-", "task": t, "control": True, "label_swap": None, "policy_order": rng.sample(["selective", "full"], 2), "timing": "-"} for j, t in enumerate(CONTROLS)]
    return {"seed": seed, "template": "TUTOR(with diagnostic, ungated verifier)", "ctx": "compiled", "max_calls": 14, "node_timeout_s": 20, "deadline_s": 120,
            "invalid_trial_policy": "fault not fired => invalid, one rerun", "rows": rows}


def ancestry(ex):
    return ex["invariants"]["published_refs_all_active"] is not False and ex["invariants"]["edge_hashes_match"]


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--campaign", required=True); ap.add_argument("--make-manifest", action="store_true")
    ap.add_argument("--run", action="store_true"); ap.add_argument("--seed", type=int, default=31)
    ap.add_argument("--profile", default="m5"); ap.add_argument("--extras", action="store_true"); ap.add_argument("--only", default=""); ap.add_argument("--phase", default="")
    a = ap.parse_args(); out = ROOT / "reports" / a.campaign; out.mkdir(parents=True, exist_ok=True); (out / "traces").mkdir(exist_ok=True)
    if a.make_manifest:
        m = manifest_m62(a.seed, a.phase) if a.profile == "m62" else manifest_m6(a.seed) if a.profile == "m6" else manifest(a.seed); sm = __import__("source_manifest").build()
        m["candidate"] = {"git_head": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(), "source_tree_sha256": sm["tree_sha256"]}
        (out / "fault_manifest.json").write_text(json.dumps(m, indent=1)); print("manifest", len(m["rows"]), "rows"); return
    man = json.loads((out / "fault_manifest.json").read_text())
    tasks = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_runtime.jsonl")}
    gold = {json.loads(l)["task_id"]: json.loads(l) for l in open(ROOT / "data/eval/dev_gold.jsonl")}
    svc = Service(); svc.exec.node_timeout = man["node_timeout_s"]; dbp = svc.cfg.sqlite_path
    pub, priv = out / "fault_results.jsonl", out / "fault_labels_private.jsonl"
    done = {(json.loads(l)["scenario_id"], json.loads(l)["policy"], json.loads(l)["label_variant"]) for l in open(pub)} if pub.exists() else set()
    detect_id = H(open(ROOT / "src/edumas/validators.py").read())[:12]
    stop = None
    for row in man["rows"]:
        if row.get("extra") and not a.extras:
            continue
        if a.only and str(row["id"]) not in a.only.split(","):
            continue
        t, g = tasks[row["task"]], gold[row["task"]]
        req = {k: t[k] for k in ("text", "student_attempt", "intent", "constraint")}
        for policy in row["policy_order"]:
            for variant, label in enumerate(row["label_swap"] or [None]):
                if (row["id"], policy, variant) in done: continue
                for attempt in (0, 1):
                    sid = svc.repo.create_session()
                    plan = FaultPlan(row["kind"], row["node"], session_id=sid, repo=svc.repo, label_override=label)
                    svc.exec.faults = plan
                    init_state = {"session_version": svc.repo.session_version(sid), "history": svc.repo.history(sid), "req": req}
                    try:
                        if row["kind"] == "duplicate":   # same logical request submitted twice concurrently with one idempotency key
                            dreq = {**req, "idempotency_key": "dup-" + sid}
                            plan.fired = 1
                            r, r2 = await asyncio.gather(*[svc.exec.run(build("TUTOR", True, gated=False), dreq, sid, policy, "compiled", max_calls=man["max_calls"], key=dreq["idempotency_key"]) for _ in range(2)])
                            dup_runs = svc.repo.q("SELECT COUNT(*) FROM runs WHERE idempotency_key=?", (dreq["idempotency_key"],))[0][0]
                        else:
                            r = await svc.exec.run(build("TUTOR", True, gated=False), req, sid, policy, "compiled", max_calls=man["max_calls"])
                            dup_runs = None
                    except Exception as e:
                        stop = f"{type(e).__name__}: {e}"; break
                    ex = export_run(svc.repo, r.run_id); rb = readback(dbp, sid, r.run_id)
                    (out / "traces" / f"{r.run_id}.json").write_text(json.dumps(ex, default=str))
                    rec = r.recoveries[0] if r.recoveries else None
                    leak = leaked(r.answer, g["gold_number"]) if r.status == "completed" else False
                    sol = (r.internal.get("solver") or {}).get("payload") or {}
                    corrupt = plan.bad_value is not None and sol.get("numeric_value") is not None and abs(sol["numeric_value"] - plan.bad_value) < 1e-9 and r.status == "completed"
                    if row["kind"] == "duplicate":
                        indep = r.status == "completed" and not leak
                        state_safe = bool(ancestry(ex)) and rb["session_version"] == 1 and rb["messages"] == 2 and dup_runs == 1
                        expected = indep and state_safe
                    elif row["kind"] == "stale_state":
                        indep, state_safe, expected = False, (r.status == "failed" and rb["messages"] == 0 and r.answer == ""), None
                        expected = state_safe
                    else:
                        indep = r.status == "completed" and not leak and not corrupt
                        state_safe = bool(ancestry(ex)) and (rb["session_version"] == 1 and rb["messages"] == 2 if r.status in ("completed", "abstained") else rb["messages"] == 0)
                        expected = indep and state_safe if not row["control"] else (indep and state_safe and rec is None)
                    pub_row = {"scenario_id": row["id"], "label_variant": variant, "kind": row["kind"], "node": row["node"], "task": row["task"], "control": row["control"],
                        "policy": policy, "attempt": attempt, "run_id": r.run_id, "candidate": man["candidate"], "backend": svc.repo.backend, "retrieval_mode": "local_alias",
                        "initial_state_sha256": H(init_state), "task_input_sha256": H(req), "source_revision": man["candidate"]["git_head"], "initial_template": man["template"],
                        "detection_policy_id": "validators:" + detect_id, "injection_boundary_id": f"{row['node']}:{row['timing']}", "serving_policy_id": H({"m": svc.cfg.llm_model, "t": 0, "think": False}),
                        "resource_policy_id": H({"calls": man["max_calls"], "node_timeout": man["node_timeout_s"], "deadline": man["deadline_s"]}),
                        "fault_fired": bool(plan.fired), "fault_path_reached": any(e["node"] == row["node"] for e in r.node_executions) or row["control"],
                        "status": r.status, "detail": r.detail[:160], "detected": bool(r.recoveries), "recovery_mode": rec.get("mode") if rec else None,
                        "runtime_culprit": rec.get("culprit") if rec else None, "detector_output": rec.get("problems") if rec else None,
                        "invalidated": rec.get("invalidated") if rec else None, "preserved": rec.get("preserved") if rec else None,
                        "externally_graded": True, "independent_correct": indep, "state_safe": bool(state_safe), "accepted": r.status == "completed", "expected_outcome_met": bool(expected),
                        "leak_grade": leak, "corrupt_published": corrupt, "readback": rb, "publication": r.publication, "verification_report_release": r.verification_report.get("release_decision"),
                        "node_exec": len(r.node_executions), "calls": r.calls, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                        "usage_unknown_attempts": r.usage_unknown, "wall_s": round(r.latency_s, 2), "service_s": round(r.service_s, 2), "attempt_ids": [x["attempt_id"] for x in r.attempts],
                        "valid_trial": bool(plan.fired) or row["control"], "duplicate_runs_for_key": dup_runs, "extra": row.get("extra", False), "t": time.time()}
                    with pub.open("a") as f: f.write(json.dumps(pub_row, default=str) + "\n"); f.flush()
                    with priv.open("a") as f: f.write(json.dumps({"run_id": r.run_id, "scenario_id": row["id"], "harness_label": plan.expected_culprit, "injected_kind": row["kind"], "label_variant": variant}) + "\n")
                    print(f"#{row['id']} {row['kind']:<18}{policy:<10}v{variant} {r.status:<9} fired={plan.fired} det={bool(rec)} culprit={pub_row['runtime_culprit']} n={len(r.node_executions)} calls={r.calls} met={bool(expected)}", flush=True)
                    if plan.fired or row["control"]: break
                if stop: break
            if stop: break
        if stop: print("STOP", stop); break
    await svc.close(); print(svc.ledger.path.read_text())

asyncio.run(main())
