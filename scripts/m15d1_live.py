#!/usr/bin/env python
"""M15-D.1 live benchmark execution tool: gate verification -> read-only preflight -> stage execution (FAST24 first, then FACTORIAL under its own authorization) -> integrity gate -> raw paired export.
NOTHING executes unless every gate artifact is present and bound to the exact lock, inputs, candidate and tool identity:
  admission.json          Codex independent admission of the candidate for the stage     (verdict PASS, scope contains the stage, candidate commit)
  custodian_freeze.json   the custodian's freeze receipt (lock/inputs/reference hashes, seed commitment, family-exclusion attestation)
  authorization_<stage>.json   the owner's signed authorization (m15de_ops template) + EDUMAS_M15DE_APPROVED=<request hash>
  fast_integrity.json     (FACTORIAL only) produced by this tool after FAST24: all operational-integrity checks passed, same candidate
Subcommands:  templates | verify | preflight | execute
  m15d1_live.py templates --stage FAST24 --lock L --out DIR
  m15d1_live.py verify    --stage S --lock L --inputs I --gates DIR
  m15d1_live.py preflight --lock L [--llm-base URL]            (read-only: /models, /tokenize, /metrics; sends NO generation and NO embedding request)
  m15d1_live.py execute   --stage S --lock L --inputs I --gates DIR --out DIR [--rehearsal-provider URL]   (--rehearsal-provider swaps ONLY the upstream for a scripted provider)
No configuration, grading rule or prompt is changed after outcomes are observed; failed offers stay in the results."""
import argparse, json, os, signal, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import httpx
import m15de_ops as O
from m15c1_stack import Stack, PY, free_port, wait_http
from edumas import evalexport as X, evalfast as F, evalharness as H

STAGE_SCOPE = {"FAST24": "FAST24", "FACTORIAL": "FACTORIAL"}


def sha_file(p): import hashlib; return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------ gates
def templates(stage, lock, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); ident = O.identity()
    (out / "admission.json").write_text(json.dumps({"candidate_commit": lock["candidate_revision"], "source_tag": lock["source_tag"], "verdict": "", "scope": [stage], "signed_by": "", "signed_at": "", "evidence_sha256": [], "note": "Codex independent admission: fill verdict (PASS) and cite the evidence hashes"}, indent=1))
    (out / "custodian_freeze.json").write_text(json.dumps({"stage": stage, "lock_sha256": F.sha(lock), "inputs_sha256": lock["inputs_sha256"], "reference_sha256": lock["reference_sha256"], "seed_commitment_sha256": lock["seed_commitment_sha256"], "family_exclusion_attested": False, "custodian": "", "signed_at": ""}, indent=1))
    (out / "reviewer_staffing.json").write_text(json.dumps({"stage": stage, f"available_for_all_{len(lock['case_ids']) * len(lock['cells'])}_primary_grades": False, "available_for_second_review_grades_and_all_disputes_or_critical_cases": False, "grading_analysis_sha256": lock.get("grading_analysis_sha256"),
                                                         "primary_blinded_reviewer": "", "second_blinded_reviewer_or_adjudicator": "", "matched_group_stop_review_owner": "", "signed_by": "", "signed_at": ""}, indent=1))
    (out / "preflight_pinned.json.README").write_text("Run `m15d1_live.py preflight --lock LOCK --out preflight_pinned.json` FROM THE EXECUTION HOST; the owner binds its sha256 as required_live_preflight_sha256. `execute` re-runs the preflight and refuses on any difference in identity_pin.")
    O_args = type("A", (), {"lock": None, "out": str(out / f"authorization_{stage}.json")})(); Path(out / "_lock.json").write_text(json.dumps(lock)); O_args.lock = str(out / "_lock.json"); O.cmd_template(O_args); (out / "_lock.json").unlink()


def bind(stage, lock, gates):
    """After the custodian receipt, staffing record and pinned preflight are in the gates directory, compute the three hashes the owner's authorization must bind (the owner then fills approved_by / approved_at). Never signs anything."""
    g = Path(gates); f = g / f"authorization_{stage}.json"; a = json.loads(f.read_text()); fh = lambda n: F.sha((g / n).read_text()) if (g / n).exists() else ""
    a.update(custody_sha256=fh("custodian_freeze.json"), staffing_sha256=fh("reviewer_staffing.json"), required_live_preflight_sha256=fh("preflight_pinned.json"), operator_manifest_sha256=O.operator_manifest(), registered_seed=lock.get("order_seed"), request_hash=O.request_hash(lock), lock_sha256=F.sha(lock)); f.write_text(json.dumps(a, indent=1, sort_keys=True)); return a


def verify(stage, lock, inputs_bytes, gates):
    """Returns (ok, {gate: (ok, detail)}). Every gate must pass; nothing is contacted."""
    g = Path(gates); res = {}; rd = lambda n: json.loads((g / n).read_text()) if (g / n).exists() else None
    adm = rd("admission.json"); res["admission"] = (bool(adm and adm.get("verdict") == "PASS" and stage in adm.get("scope", []) and adm.get("signed_by") and adm.get("signed_at") and adm.get("candidate_commit") == lock["candidate_revision"]), "Codex PASS for this stage and candidate")
    cf = rd("custodian_freeze.json"); res["custodian_freeze"] = (bool(cf and cf.get("stage") == stage and cf.get("lock_sha256") == F.sha(lock) and cf.get("inputs_sha256") == lock["inputs_sha256"] and cf.get("reference_sha256") == lock["reference_sha256"] and cf.get("seed_commitment_sha256") == lock["seed_commitment_sha256"]
                                                      and cf.get("family_exclusion_attested") is True and cf.get("custodian") and cf.get("signed_at")), "custodian receipt binds lock/inputs/reference/seed commitment and attests family exclusion")
    ok_o, h = O.gate(lock, inputs_bytes, str(g / f"authorization_{stage}.json"), g); res["owner_authorization"] = (bool(ok_o), f"signed authorization + EDUMAS_M15DE_APPROVED == request hash {h[:12]}")
    pp = rd("preflight_pinned.json"); res["pinned_preflight"] = (bool(pp and pp.get("all_pass") is True and pp.get("identity_pin") and pp["identity_pin"].get("lock_sha256") == F.sha(lock) and pp["identity_pin"].get("operator_manifest_sha256") == O.operator_manifest() and pp["identity_pin"].get("configured_model")), "pinned read-only preflight from the execution host (all checks pass, bound to this lock and operator)")
    rs = rd("reviewer_staffing.json"); av = [v for k, v in (rs or {}).items() if k.startswith("available_for_")]; res["reviewer_staffing"] = (bool(rs and av and all(av) and rs.get("primary_blinded_reviewer") and rs.get("second_blinded_reviewer_or_adjudicator") and rs.get("matched_group_stop_review_owner") and rs.get("signed_by") and rs.get("signed_at")
                                                                                                                      and rs.get("grading_analysis_sha256") == lock.get("grading_analysis_sha256")), "blinded primary + second reviewers and the matched-group stop reviewer are named and signed")
    res["stage_matches_lock"] = (lock["stage"] in (stage, "FAST") if stage == "FAST24" else lock["stage"] == stage, f"lock stage {lock['stage']}")
    if stage == "FACTORIAL":
        fi = rd("fast_integrity.json"); res["fast_operational_integrity"] = (bool(fi and fi.get("stage") == "FAST24" and fi.get("all_pass") is True and fi.get("candidate_commit") == lock["candidate_revision"]), "FAST24 operational integrity established on the same candidate")
    return all(v[0] for v in res.values()), res


# ------------------------------------------------------------------------------------------------ stack
class StatelessStack(Stack):
    """provider-or-vLLM <- independent relay (with request/response bodies) <- API (isolated PostgreSQL schema, memory/skills/encoder structurally off). `upstream` is the real vLLM root (live) or a scripted provider (rehearsal)."""
    def __init__(self, work, revision, upstream=None, llm_base=None, llm_model=None, **kw):
        super().__init__(work, revision, [], **kw); self.upstream = upstream; self.llm_base = llm_base; self.llm_model = llm_model; self.bodies = self.work / "provider_requests_raw.jsonl"
    def start_relay(self):
        self._spawn("relay", [PY, "-B", str(ROOT / "scripts/m15c1_relay.py"), "--port", str(self.ports["relay"]), "--upstream", self.upstream, "--capture", str(self.capture), "--bodies", str(self.bodies)]); wait_http(f"http://127.0.0.1:{self.ports['relay']}/v1/models")
    def api_env(self):
        e = super().api_env(); r = f"http://127.0.0.1:{self.ports['relay']}/v1"
        e.update({"EDUMAS_MEMORY": "0", "EDUMAS_SKILLS": "0", "EDUMAS_SKILL_ROUTING": "normalized", "EDUMAS_REQUIRE_EXACT_TOKENS": "1", "EDUMAS_ENCODER_INPUT_CAP": "2048", "EDUMAS_RETRIEVAL": "local_alias", "EDUMAS_LLM_BASE_URL": r,
                  "EDUMAS_EMBED_BASE_URL": "http://127.0.0.1:9/v1", "EDUMAS_QDRANT_URL": "", "QDRANT_URL": ""})      # embedding and vector services are structurally unreachable
        if self.llm_model: e["EDUMAS_LLM_MODEL"] = self.llm_model
        return e
    def start(self):
        if "mock" in (self.upstream or "") or getattr(self, "rehearsal", False): pass
        self.start_relay(); self.start_api(); self.write_identity(); return self


def queue_len(upstream) -> float:
    root = upstream.rstrip("/"); root = root[:-3] if root.endswith("/v1") else root
    try: txt = httpx.get(f"{root}/metrics", timeout=10).text
    except Exception: return float("inf")
    return sum(float(l.split()[-1]) for l in txt.splitlines() if l.startswith(("vllm:num_requests_running", "vllm:num_requests_waiting")) and not l.startswith("#"))


# ------------------------------------------------------------------------------------------------ preflight (read-only)
def preflight(lock, llm_base=None, model=None, timeout=15) -> dict:
    from edumas.config import Config
    cfg = Config.load(); base = (llm_base or cfg.llm_base_url).rstrip("/"); root = base[:-3] if base.endswith("/v1") else base; model = model or cfg.llm_model; out = {"checks": {}, "contacted": ["GET /v1/models", "POST /tokenize (non-generative, fixed probe strings)", "GET /metrics"], "generation_requests_sent": 0, "embedding_requests_sent": 0}
    head = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip(); tags = os.popen(f"git -C {ROOT} tag --points-at HEAD").read().split()
    out["candidate"] = {"git_head": head, "tags_at_head": tags, "lock_candidate": lock["candidate_revision"]}; out["checks"]["candidate_identity"] = head == lock["candidate_revision"] or lock["candidate_revision"] in os.popen(f"git -C {ROOT} rev-list -n1 {lock['source_tag']}").read()
    try:
        m = httpx.get(f"{base}/models", timeout=timeout).json()["data"]; ids = [x["id"] for x in m]; out["served"] = {"ids": ids, "max_model_len": [x.get("max_model_len") for x in m], "root": [x.get("root") for x in m]}; out["checks"]["configured_model_served"] = model in ids
    except Exception as e: out["served"] = {"error": type(e).__name__}; out["checks"]["configured_model_served"] = False
    probes = {"plain": {"model": model, "prompt": "preflight identity probe"}, "chat": {"model": model, "messages": [{"role": "user", "content": "preflight identity probe"}], "add_generation_prompt": True}}; out["tokenizer"] = {}
    for k, body in probes.items():
        try: r = httpx.post(f"{root}/tokenize", json=body, timeout=timeout).json(); out["tokenizer"][k] = {"count": int(r["count"]), "max_model_len": r.get("max_model_len")}
        except Exception as e: out["tokenizer"][k] = {"error": type(e).__name__}
    out["checks"]["exact_tokenizer_answers"] = all("count" in v for v in out["tokenizer"].values())
    try:
        txt = httpx.get(f"{root}/metrics", timeout=timeout).text; q = sum(float(l.split()[-1]) for l in txt.splitlines() if l.startswith(("vllm:num_requests_running", "vllm:num_requests_waiting")) and not l.startswith("#")); out["vllm_queue"] = q; out["checks"]["generation_queue_idle"] = q == 0
    except Exception as e: out["vllm_queue"] = {"error": type(e).__name__}; out["checks"]["generation_queue_idle"] = False
    out["required_environment"] = lock["required_environment"]; out["checks"]["cells_pinned"] = bool(lock["cell_digests"])
    root_dir = (out.get("served", {}).get("root") or [None])[0]; snap = {}
    if root_dir and Path(root_dir).exists():      # local snapshot metadata digests (config, tokenizer, template, weight index)
        for n in ("config.json", "tokenizer.json", "tokenizer_config.json", "chat_template.jinja", "model.safetensors.index.json"):
            if (Path(root_dir) / n).exists(): snap[n] = sha_file(Path(root_dir) / n)
    out["identity_pin"] = {"endpoint": base, "served_ids": out.get("served", {}).get("ids"), "root": out.get("served", {}).get("root"), "max_model_len": out.get("served", {}).get("max_model_len"), "tokenizer_counts": {k: v.get("count") for k, v in out["tokenizer"].items()}, "snapshot_metadata_sha256": snap,
                           "relay_sha256": sha_file(ROOT / "scripts/m15c1_relay.py"), "launcher_sha256": sha_file(ROOT / "scripts/m15d1_live.py"), "operator_manifest_sha256": O.operator_manifest(), "lock_sha256": F.sha(lock), "configured_model": model}
    out["checks"]["snapshot_metadata_hashed"] = bool(snap); out["all_pass"] = all(out["checks"].values()); return out


# ------------------------------------------------------------------------------------------------ execution
def execute(stage, lock, inputs_path, gates, out, upstream=None, llm_model=None, rehearsal=False, stop_after=None, review_dir=None, preflight_fn=None):
    raw = Path(inputs_path).read_bytes(); ok, res = verify(stage, lock, raw, gates)
    if not ok: return {"executed": False, "refused": True, "gates": {k: v[0] for k, v in res.items()}}
    from edumas.config import Config
    llm_model = llm_model or Config.load().llm_model
    if not rehearsal:      # LIVE: the pinned preflight must be reproduced NOW on the real upstream before a single offer
        pin = json.loads((Path(gates) / "preflight_pinned.json").read_text()); now = (preflight_fn or preflight)(lock, upstream.rstrip("/") + "/v1", llm_model)
        if not now["all_pass"] or now["identity_pin"] != pin["identity_pin"]: return {"executed": False, "refused": True, "reason": "live preflight failed or differs from the pinned preflight", "live_preflight_all_pass": now["all_pass"], "identity_differs": now["identity_pin"] != pin["identity_pin"]}
    if review_dir is None and (Path(gates) / "reviewer_staffing.json").exists(): review_dir = Path(out) / "reviews"      # matched-group semantic stop review is part of the registered operating path
    out = Path(out); out.mkdir(parents=True, exist_ok=True); stack = StatelessStack(out / "stack", lock["candidate_revision"], upstream=upstream, llm_model=llm_model); stack.rehearsal = rehearsal
    try:
        stack.start(); pre = {"api_health": httpx.get(stack.api + "/health", timeout=10).json()}
        if pre["api_health"].get("source_revision") != lock["candidate_revision"]: return {"executed": False, "refused": True, "reason": "API revision differs from the locked candidate", "api_health": pre["api_health"]}
        (out / "preflight_api.json").write_text(json.dumps(pre, indent=1, sort_keys=True)); env = stack.operator_env()
        class A: pass
        a = A(); a.lock, a.inputs, a.authorization, a.api, a.key, a.capture, a.out, a.seed, a.stop_after = str(Path(gates) / "_lock.json"), str(inputs_path), str(Path(gates) / f"authorization_{stage}.json"), stack.api, stack.key, str(stack.capture), str(out / "run"), lock.get("order_seed"), stop_after
        a.gates, a.review_dir = str(gates), str(review_dir) if review_dir else None
        a.idle_probe = None if rehearsal else (lambda: queue_len(upstream))      # LIVE: a matched group starts only when the shared vLLM queue is idle
        (Path(gates) / "_lock.json").write_text(json.dumps(lock)); code = O.cmd_run(a)
        recs = [json.loads(l) for l in (out / "run" / "offers.jsonl").read_text().splitlines()] if (out / "run" / "offers.jsonl").exists() else []
        summ = json.loads((out / "run" / "summary.json").read_text()); cap = H.FileCapture(stack.capture).since(0)
        recon = H.reconcile(recs, summ["campaign"], cap, lock["ceilings"]); traces = [json.loads(l) for l in (out / "run" / "traces.jsonl").read_text().splitlines()] if (out / "run" / "traces.jsonl").exists() else []
        integ = X.integrity(recs, summ, recon, lock, cap); inputs = json.loads(raw); ex = X.paired_export(recs, traces, lock, inputs); hashes = X.write_export(out / "export", ex, recs, cap, stack.bodies)
        (out / "integrity.json").write_text(json.dumps({**integ, "stage": stage, "candidate_commit": lock["candidate_revision"], "lock_sha256": F.sha(lock), "reconciliation": recon, "export_sha256": hashes}, indent=1, sort_keys=True, default=str))
        if stage == "FAST24": (Path(gates) / "fast_integrity.json").write_text(json.dumps({"stage": "FAST24", "all_pass": integ["all_pass"], "candidate_commit": lock["candidate_revision"], "lock_sha256": F.sha(lock), "integrity_sha256": sha_file(out / "integrity.json")}, indent=1))
        return {"executed": True, "exit": code, "integrity": integ, "reconciliation": {k: recon[k] for k in ("capture_equals_journal", "within_ceilings", "invariant_ok")}, "export_sha256": hashes}
    finally: stack.cleanup()


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    t = sp.add_parser("templates"); t.add_argument("--stage", required=True); t.add_argument("--lock", required=True); t.add_argument("--out", required=True)
    v = sp.add_parser("verify"); [v.add_argument(x, required=True) for x in ("--stage", "--lock", "--inputs", "--gates")]
    b = sp.add_parser("bind"); [b.add_argument(x, required=True) for x in ("--stage", "--lock", "--gates")]
    p = sp.add_parser("preflight"); p.add_argument("--lock", required=True); p.add_argument("--llm-base"); p.add_argument("--out")
    e = sp.add_parser("execute"); [e.add_argument(x, required=True) for x in ("--stage", "--lock", "--inputs", "--gates", "--out")]; e.add_argument("--rehearsal-provider"); e.add_argument("--stop-after", type=int); e.add_argument("--review-dir"); e.add_argument("--model")
    a = ap.parse_args(); lock = json.loads(Path(a.lock).read_text())
    if a.cmd == "templates": templates(a.stage, lock, a.out); print("wrote gate templates to", a.out)
    elif a.cmd == "bind": r = bind(a.stage, lock, a.gates); print(json.dumps({k: r[k] for k in ("custody_sha256", "staffing_sha256", "required_live_preflight_sha256", "operator_manifest_sha256", "registered_seed", "request_hash")}, indent=1))
    elif a.cmd == "verify": ok, res = verify(a.stage, lock, Path(a.inputs).read_bytes(), a.gates); print(json.dumps({"all_gates_pass": ok, "gates": {k: v[0] for k, v in res.items()}}, indent=1)); return 0 if ok else 3
    elif a.cmd == "preflight": r = preflight(lock, a.llm_base); print(json.dumps(r, indent=1, sort_keys=True)); (a.out and Path(a.out).write_text(json.dumps(r, indent=1, sort_keys=True))); return 0 if r["all_pass"] else 4
    else:
        from edumas.config import Config
        up = a.rehearsal_provider or (lambda b: b[:-3] if b.endswith("/v1") else b)(Config.load().llm_base_url.rstrip("/"))
        r = execute(a.stage, lock, a.inputs, a.gates, a.out, upstream=up, rehearsal=bool(a.rehearsal_provider), stop_after=a.stop_after, review_dir=a.review_dir, llm_model=a.model or ("scripted" if a.rehearsal_provider else None)); print(json.dumps(r, indent=1, sort_keys=True, default=str)[:3000]); return 0 if r.get("executed") else 3
    return 0


if __name__ == "__main__": sys.exit(main())
