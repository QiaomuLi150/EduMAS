"""M8.2 immutable per-run execution receipts: source, effective configuration, served model, tokenizer, backend. Secrets, DSNs, API keys and learner content are never included
(DSN/host identities are hashed). Stored append-only (database triggers refuse UPDATE/DELETE) and exportable."""
from __future__ import annotations
import hashlib, json, os, subprocess, time
from pathlib import Path

RECEIPT_VERSION = "r1"
ROOT = Path(__file__).resolve().parents[2]
_CACHE: dict = {}


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:16]


SRC_DIGEST_SCHEME = "edumas-src-tree-sha256-v1"   # sha256(json.dumps({relpath: sha256(bytes)}, sort_keys=True)) over every src/**/*.py (no __pycache__); relpaths are relative to the checkout root


def source_digest_v1(root=None) -> tuple[str, int, dict]:
    """THE canonical source-identity digest (scheme `edumas-src-tree-sha256-v1`). Receipts, candidate manifests and independent auditors must all use this exact algorithm."""
    root = root or ROOT
    files = {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted((root / "src").rglob("*.py")) if "__pycache__" not in f.parts}
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(), len(files), files


def source_identity() -> dict:
    if "src" in _CACHE: return _CACHE["src"]
    _d, _n, files = source_digest_v1()
    def git(*a):
        try: return subprocess.run(["git", *a], capture_output=True, text=True, cwd=ROOT, timeout=10).stdout.strip()
        except Exception: return ""
    head = os.environ.get("EDUMAS_SOURCE_REVISION") or git("rev-parse", "HEAD")
    dirty = bool(git("status", "--porcelain", "--", "src"))
    _CACHE["src"] = {"git_head": head, "src_tree_sha256": _d, "src_digest_scheme": SRC_DIGEST_SCHEME, "src_dirty": dirty, "n_files": len(files),
                     "tag": git("describe", "--tags", "--exact-match") or None}
    return _CACHE["src"]


def served_identity(cfg) -> dict:
    """Model and tokenizer identity from the live endpoint (free, non-generative calls), cached per process."""
    if "model" in _CACHE: return _CACHE["model"]
    import httpx
    out = {"configured_model": cfg.llm_model, "endpoint_host": cfg.llm_base_url.split("//")[-1].split("/")[0]}
    try:
        base = cfg.llm_base_url.rstrip("/"); root = base[:-3] if base.endswith("/v1") else base
        m = httpx.get(f"{base}/models", timeout=5).json()["data"][0]
        out.update(served_id=m.get("id"), max_model_len=m.get("max_model_len"), model_root_sha256=_h(str(m.get("root"))))
        probe = "EduMAS tokenizer probe: 12.5 km/h → m/s; x^2 - 5x + 6 = 0; naïve café."
        t = httpx.post(f"{root}/tokenize", json={"model": cfg.llm_model, "prompt": probe}, timeout=5).json()
        out["tokenizer"] = {"probe_token_ids_sha256": hashlib.sha256(json.dumps(t.get("tokens")).encode()).hexdigest()[:16], "probe_count": t.get("count"), "max_model_len": t.get("max_model_len")}
    except Exception as e:
        out["error"] = type(e).__name__
    _CACHE["model"] = out
    return out


def build_receipt(svc, run_id: str, session_id: str, extra: dict | None = None) -> dict:
    cfg = svc.cfg; env = os.environ
    from .agents import PROMPT_VERSION
    from .skills import SKILLS_VERSION
    from .memory.store import MEMORY_VERSION
    dsn = cfg.postgres_dsn or ""
    r = {"receipt_version": RECEIPT_VERSION, "run_id": run_id, "session_sha256": _h(session_id), "created_at": time.time(), "source": source_identity(),
         "config": {"prompt_version": PROMPT_VERSION, "skills_version": SKILLS_VERSION, "memory_version": MEMORY_VERSION, "skills_enabled": svc.exec.skills is not None, "memory_enabled": svc.memory is not None,
                    "memory_mode": getattr(svc, "memory_mode", None), "skill_routing": {"version": __import__("edumas.routing", fromlist=["ROUTING_VERSION"]).ROUTING_VERSION, "mode": getattr(getattr(svc, "_skill_policy_cfg", (None, None))[1], "mode", None), "requested": getattr(svc, "routing_requested", None), "experimental_flag": env.get("EDUMAS_SKILL_ROUTING_EXPERIMENTAL") == "1"}, "extract_mode": env.get("EDUMAS_MEMORY_EXTRACT", "deterministic"), "memory_header": env.get("EDUMAS_MEMORY_HEADER", "revised"),
                    "limits": {"max_calls_per_request": cfg.limits.max_calls_per_request, "request_deadline_s": cfg.limits.request_deadline_s, "node_timeout_s": svc.exec.node_timeout,
                               "max_concurrent_gen": cfg.limits.max_concurrent_gen, "call_max_tokens": cfg.limits.call_max_tokens, "context_cap": cfg.limits.context_cap}, "temperature_default": 0.0, "thinking": False},
         "model": served_identity(cfg),
         "embedding": {"model": cfg.embed_model, "endpoint_host": cfg.embed_base_url.split("//")[-1].split("/")[0]},
         "backend": {"state": svc.repo.backend, "pg_identity_sha256": _h(dsn.split("@")[-1]) if dsn else None, "pg_schema": getattr(svc.repo, "schema", None),
                     "qdrant_host": (cfg.qdrant_url or "").split("//")[-1], "qdrant_prefix": env.get("EDUMAS_QDRANT_PREFIX", ""), "listener": "localhost-only (operator-asserted)"}}
    if extra: r["extra"] = extra
    return r


def seal(receipt: dict) -> tuple[str, str]:
    js = json.dumps(receipt, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(js.encode()).hexdigest(), js


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------
# r2: native execution receipt contract (M9-B). `bindings` carries the exact field set reviewed by independent assurance (receipt_gate.REQUIRED); `identities` carries supporting detail.
# A PRE-execution receipt (before any provider call) and a TERMINAL receipt (after the final response) are separate immutable records linked by `pre_receipt_sha256`.
RECEIPT_V2 = "r2"
PLACEHOLDERS = {"none", "unknown", "missing", "unavailable", "n/a"}
REQUIRED_HASHES = ("source_manifest_sha256", "request_sha256", "response_sha256", "dataset_sha256", "effective_config_sha256", "checkpoint_sha256", "tokenizer_sha256", "prompt_manifest_sha256", "provider_trace_sha256")
REQUIRED_STRINGS = ("run_id", "source_commit", "requested_policy", "effective_policy", "skill_registry_version", "memory_policy_version", "state_backend", "state_namespace", "vector_index_identity", "terminal_status")
REQUIRED_COUNTS = ("context_cap_tokens", "max_calls")


def _sha(o) -> str:
    return hashlib.sha256((o if isinstance(o, bytes) else json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode())).hexdigest()


def project_r2(value: dict) -> dict:
    """Reviewed projection for independent receipt checkers: the native bindings block, nothing else."""
    return dict(value["bindings"]) if value.get("receipt_version") == RECEIPT_V2 else {}


def binding_problems(b: dict, terminal: bool = True) -> list[str]:
    """Same validity predicate the independent checker applies (hex digests, 40-hex commit, non-placeholder strings, integer counts)."""
    import re
    bad = []
    terminal_only = {"response_sha256", "prompt_manifest_sha256", "provider_trace_sha256", "terminal_status"}
    for k in REQUIRED_HASHES:
        if k in terminal_only and not terminal: continue
        v = b.get(k)
        if not (isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)): bad.append(f"hash:{k}")
    for k in REQUIRED_STRINGS:
        if k in terminal_only and not terminal: continue
        v = b.get(k)
        if not isinstance(v, str) or not v.strip() or v != v.strip() or v.casefold() in PLACEHOLDERS: bad.append(f"string:{k}")
    if isinstance(b.get("source_commit"), str) and not re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", b["source_commit"]): bad.append("commit:source_commit")
    for k in REQUIRED_COUNTS:
        v = b.get(k)
        if not (type(v) is int and (v > 0 if k == "context_cap_tokens" else v >= 0)): bad.append(f"count:{k}")
    return bad


def resource_limits(svc, max_calls) -> dict:
    """EFFECTIVE per-turn limits actually in force (ticket caps override configuration): attempts, tokens, encoder requests, and the ticket/campaign identity. Bound into the pre-receipt."""
    from .inference import TURN_ACCOUNT
    acct = TURN_ACCOUNT.get(); cfgc = int(max_calls or svc.cfg.limits.max_calls_per_request)
    eff = min(cfgc, acct.max_calls) if (acct is not None and acct.max_calls is not None) else cfgc
    return {"attempts": eff, "attempts_configured": cfgc, "tokens": acct.max_tokens if acct is not None else None, "encoders": acct.max_embeddings if acct is not None else None,
            "ticket": ({"campaign_id": acct.campaign_id, "resv_id": acct.resv_id} if (acct is not None and acct.resv_id) else None), "input_bound": "tokenizer-or-utf8-bytes", "exact_tokens_required": __import__("os").environ.get("EDUMAS_REQUIRE_EXACT_TOKENS", "1" if __import__("os").environ.get("EDUMAS_REQUIRE_BUDGET") == "1" else "0") == "1", "inflight_limit": svc.cfg.limits.max_concurrent_gen}


def memory_account(svc, request: dict) -> dict:
    """Effective memory-budget accounting bound into the receipts (M12.3). Same shape on EVERY path: memory disabled, zero-call, retrieval failed, estimated/withheld, exact."""
    env = os.environ; raw = env.get("EDUMAS_MEMORY_BUDGET_TOKENS", "600")
    try: requested = int(raw)
    except ValueError: requested = None
    mode = getattr(svc, "memory_mode", None); enabled = bool(getattr(svc, "memory", None)) and mode in ("m0", "m1", "m2", "m2plus", "m3")
    st = request.get("_mem_stats") or {}; performed = "_mem_stats" in request
    if not enabled:
        return {"enabled": False, "mode": mode or "off", "retrieval_performed": False, "requested_budget_tokens": None, "effective_budget_tokens": None, "token_count_kind": "not_applicable", "rendered_tokens": None,
                "role_allocation": {}, "tokenizer": None, "budget_certified": None, "trim_disposition": {"roles_dropped": [], "lines_dropped": {}, "withheld": None}, "error": None}
    kind = st.get("token_count_kind") or ("unknown" if not performed else "not_applicable")
    rendered = st.get("tokens_exact") if st.get("tokens_exact") is not None else st.get("tokens_estimated")
    tb = st.get("m3_budget") or {}
    return {"enabled": True, "mode": mode, "retrieval_performed": performed, "requested_budget_tokens": requested, "effective_budget_tokens": st.get("budget_tokens", requested if not performed else None), "token_count_kind": kind,
            "rendered_tokens": rendered, "role_allocation": dict(st.get("role_tokens") or {}), "tokenizer": st.get("tokenizer"), "budget_certified": st.get("m3_budget_certified"),
            "trim_disposition": {"roles_dropped": list(tb.get("roles_dropped") or []), "lines_dropped": dict(tb.get("lines_dropped") or {}), "withheld": st.get("m3_context_withheld")}, "error": request.get("_mem_error")}


def memory_binding_problems(pre: dict, term: dict | None = None) -> list[str]:
    """Independent re-derivation. PRE block = configuration-level budget (known before any dispatch); TERMINAL block = actual allocation after retrieval. Digest bindings must equal the digest of the
    receipt's own block; config fields must agree; the actual accounting must be internally consistent (certification only from exact counts within the effective budget)."""
    why = []; acct0 = (pre.get("identities") or {}).get("memory_budget"); b = pre.get("bindings", {})
    if acct0 is None: return ["memory_budget_block_missing"]
    if b.get("memory_budget_sha256") != _sha(acct0): why.append("memory_budget_binding_mismatch")
    acct = acct0
    if term is not None:
        t = term.get("terminal") or {}; acct = t.get("memory_account") if t.get("memory_account") is not None else t.get("memory_budget")
        if acct is None: return why + ["terminal_memory_account_missing"]
        tb = term.get("bindings", {})
        if "memory_account_sha256" in tb:
            if tb["memory_account_sha256"] != _sha(acct): why.append("terminal_memory_account_binding_mismatch")
        elif tb.get("memory_budget_sha256") != b.get("memory_budget_sha256"): why.append("terminal_memory_budget_binding_differs")
        if tb.get("memory_budget_sha256") != b.get("memory_budget_sha256"): why.append("terminal_memory_budget_binding_differs")
        for k in ("enabled", "mode", "requested_budget_tokens"):
            if acct.get(k) != acct0.get(k): why.append(f"terminal_memory_{k}_differs_from_pre")
    if acct.get("enabled"):
        req_b, eff = acct.get("requested_budget_tokens"), acct.get("effective_budget_tokens")
        if acct.get("retrieval_performed") and eff is not None and req_b is not None and eff != req_b: why.append("effective_budget_differs_from_requested")
        rend = acct.get("rendered_tokens")
        if acct.get("budget_certified"):
            if acct.get("token_count_kind") != "exact" or rend is None or eff is None or rend > eff: why.append("certified_budget_not_supported_by_exact_count")
            if sum((acct.get("role_allocation") or {}).values()) > (eff or 0): why.append("role_allocation_exceeds_effective_budget")
        if acct.get("token_count_kind") == "estimated" and acct.get("budget_certified"): why.append("estimate_certified")
    return why


def resource_binding_problems(pre: dict, term: dict | None = None) -> list[str]:
    """Effective limits and the dispatch journal bound into the receipts must re-derive from the receipts' own blocks."""
    why = []; rl = (pre.get("identities") or {}).get("resource_limits"); b = pre.get("bindings", {})
    if rl is None: return ["resource_limits_block_missing"]
    if b.get("resource_limits_sha256") != _sha(rl): why.append("resource_limits_binding_mismatch")
    if b.get("max_calls") != rl.get("attempts"): why.append("max_calls_differs_from_effective_attempt_limit")
    if term is not None:
        t = term.get("terminal") or {}; d = t.get("dispatches") or {}
        if term.get("bindings", {}).get("dispatch_journal_sha256") != _sha(d.get("journal", [])): why.append("dispatch_journal_binding_mismatch")
        if rl.get("ticket"):
            if rl.get("attempts") is not None and d.get("generation", 0) > rl["attempts"]: why.append("generation_dispatches_exceed_effective_attempt_limit")
            if rl.get("encoders") is not None and d.get("encoder", 0) > rl["encoders"]: why.append("encoder_dispatches_exceed_effective_encoder_limit")
            if rl.get("tokens") is not None and sum((r[3] if r[3] is not None else r[1]) for r in d.get("journal", []) if r[0] != "encoder") > rl["tokens"]: why.append("dispatch_tokens_exceed_effective_token_limit")
    return why


def build_pre(svc, run_id: str, session_id: str, *, requested_policy: str, effective_policy: str, raw_request: dict, request: dict, notes: dict | None, max_calls: int | None) -> dict:
    """Receipt written BEFORE any model call: inputs, effective budgets, configuration and identities."""
    cfg = svc.cfg; env = os.environ; base = build_receipt(svc, run_id, session_id, {"policy_mode": effective_policy, "normalization": notes or {}}); src = base["source"]; mdl = base["model"]
    clean = lambda r: {k: v for k, v in r.items() if not k.startswith("_") and k != "idempotency_key"}
    dsn = cfg.postgres_dsn or ""; qhost = (cfg.qdrant_url or "").split("//")[-1]
    coll = getattr(getattr(svc, "mem_index", None), "col", None); macct = memory_account(svc, request); rl = resource_limits(svc, max_calls)
    from . import armctl; _arm = armctl.current()
    cfg_eff = {**({"arm": _arm.record()} if _arm is not None else {}), "limits": base["config"]["limits"], "flags": {**{k: base["config"][k] for k in ("skills_enabled", "memory_enabled", "memory_mode", "extract_mode", "memory_header", "skill_routing")}, "memory_budget_tokens_requested": env.get("EDUMAS_MEMORY_BUDGET_TOKENS", "600")}, "prompt_version": base["config"]["prompt_version"], "normalization_version": (notes or {}).get("version")}
    b = {"run_id": run_id, "source_commit": src["git_head"], "source_manifest_sha256": src["src_tree_sha256"], "request_sha256": _sha(clean(request)), "dataset_sha256": env.get("EDUMAS_DATASET_SHA256") or _sha("interactive-no-dataset"),
         "effective_config_sha256": _sha(cfg_eff), "checkpoint_sha256": _sha({k: mdl.get(k) for k in ("served_id", "model_root_sha256", "max_model_len", "test_fixture")}), "tokenizer_sha256": _sha(mdl.get("tokenizer") or {"unavailable": mdl.get("test_fixture", "no-probe")}),
         "requested_policy": requested_policy, "effective_policy": effective_policy, "skill_registry_version": f"skills:{base['config']['skills_version']}/routing:{__import__('edumas.routing', fromlist=['ROUTING_VERSION']).ROUTING_VERSION}:{(base['config']['skill_routing'] or {}).get('mode')}",
         "memory_policy_version": f"memory:{base['config']['memory_version']}/extract:{base['config']['extract_mode']}", "state_backend": svc.repo.backend, "state_namespace": (getattr(svc.repo, "schema", None) or "sqlite:" + _sha(getattr(svc.repo, "path", "") or env.get("EDUMAS_SQLITE_PATH", "memory"))[:16]),
         "vector_index_identity": (f"qdrant:{_sha(qhost)[:12]}:{coll}" if coll else "disabled:no-vector-index"), "memory_budget_sha256": _sha(macct), "context_cap_tokens": cfg.limits.context_cap, "max_calls": rl["attempts"], "resource_limits_sha256": _sha(rl)}
    return {"receipt_version": RECEIPT_V2, "phase": "pre", "run_id": run_id, "created_at": time.time(), "bindings": b,
            "identities": {**({"arm": _arm.record()} if _arm is not None else {}), "source": src, "model": mdl, "embedding": base["embedding"], "backend": base["backend"], "config": base["config"], "memory_budget": macct, "resource_limits": rl, "effective_budgets": {"max_calls": b["max_calls"], "request_deadline_s": cfg.limits.request_deadline_s, "node_timeout_s": svc.exec.node_timeout,
                           "call_max_tokens": cfg.limits.call_max_tokens, "solver_max_tokens": cfg.limits.solver_max_tokens}, "raw_request_sha256": _sha(clean(raw_request)), "evaluation_runner": env.get("EDUMAS_RUNNER_ID"), "exporter": env.get("EDUMAS_EXPORTER_ID"),
                           "normalization": notes or {}}}


def build_terminal(repo, pre: dict, pre_sha: str, res, status_override: str | None = None, memory: dict | None = None) -> dict:
    """Receipt written AFTER the final response is persisted: output digest, prompt manifest, provider trace (including routing attempts), terminal state."""
    run_id = pre["run_id"]
    ob = repo.q("SELECT attempt_id, node, request_sha256, bytes FROM outbound_evidence WHERE run_id=? ORDER BY created_at, attempt_id", (run_id,))
    inf = repo.q("SELECT attempt_id, node, purpose, status, prompt_tokens, completion_tokens, usage_known FROM inference_attempts WHERE run_id=? ORDER BY t_start, attempt_id", (run_id,))
    routing = [r[0] for r in inf if r[2] == "skill_route_args"]; b = dict(pre["bindings"])
    macct = memory if memory is not None else (pre.get("identities") or {}).get("memory_budget")
    tk = ((pre.get("identities") or {}).get("resource_limits") or {}).get("ticket"); jr = []
    if tk and repo.q("SELECT 1 FROM schema_migrations_app WHERE version='015_dispatch_journal'"):      # EVERY provider dispatch (generation AND encoder) of this ticket
        ids = [tk["resv_id"]]
        if repo.q("SELECT 1 FROM schema_migrations_app WHERE version='016_durable_runtime'"):      # M14-C: a resumed durable workflow spans several tickets; the terminal receipt binds EVERY dispatch of the workflow
            ids += [r[0] for r in repo.q("SELECT t.resv_id FROM wf_tickets t JOIN wf_admission a ON a.wf_id=t.wf_id WHERE a.run_id=? AND t.resv_id<>?", (run_id, tk["resv_id"]))]
        jr = [list(r) for r in repo.q("SELECT kind,est_tokens,state,actual_tokens,request_sha256 FROM res_dispatches WHERE resv_id IN (%s) ORDER BY created_at,dispatch_id" % ",".join("?" * len(ids)), tuple(ids))]
    b.update(memory_account_sha256=_sha(macct), dispatch_journal_sha256=_sha(jr))
    b.update(response_sha256=_sha((res.answer or "").encode()), prompt_manifest_sha256=_sha([[r[0], r[2]] for r in ob]), provider_trace_sha256=_sha([list(r) for r in inf]), terminal_status=status_override or res.status)
    return {"receipt_version": RECEIPT_V2, "phase": "terminal", "run_id": run_id, "created_at": time.time(), "pre_receipt_sha256": pre_sha, "bindings": b,
            "terminal": {"memory_account": macct, "memory_budget": (pre.get("identities") or {}).get("memory_budget"), "dispatches": {"generation": sum(1 for r in jr if r[0] != "encoder"), "encoder": sum(1 for r in jr if r[0] == "encoder"), "unknown_outcomes": sum(1 for r in jr if r[2] == "dispatched"), "journal": jr}, "attempts": len(inf), "outbound_requests": len(ob), "routing_attempt_ids": routing, "tokens": {"prompt": res.prompt_tokens, "completion": res.completion_tokens}, "unknown_usage": res.usage_unknown, "detail": (res.detail or "")[:200]}}


class ReceiptError(Exception):
    pass


def write_pre(svc, run_id, session_id, requested_policy, effective_policy, raw_request, request, notes, max_calls):
    """Writes the immutable pre-execution receipt. With EDUMAS_RECEIPTS_STRICT=1 a failure aborts the turn BEFORE any model call (no evidence, no execution)."""
    try:
        body = build_pre(svc, run_id, session_id, requested_policy=requested_policy, effective_policy=effective_policy, raw_request=raw_request, request=request, notes=notes, max_calls=max_calls)
        bad = binding_problems(body["bindings"], terminal=False)
        if bad: raise ReceiptError("incomplete pre-execution bindings: " + ",".join(bad))
        js = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str); sha = hashlib.sha256(js.encode()).hexdigest(); svc.repo.record_receipt(run_id, sha, js)
        return sha, body
    except Exception as e:
        svc.repo.event(run_id, "receipt_error", {"phase": "pre", "error": f"{type(e).__name__}: {str(e)[:160]}"})
        if os.environ.get("EDUMAS_RECEIPTS_STRICT") == "1": raise ReceiptError(f"pre-execution receipt failed: {e}") from e
        return None, None


def write_terminal(svc, pre_sha, pre_body, res):
    if pre_body is None: return None
    try:
        body = build_terminal(svc.repo, pre_body, pre_sha, res, memory=getattr(svc, "_mem_acct", {}).pop(pre_body["run_id"], None)); bad = binding_problems(body["bindings"], terminal=True)
        if bad: raise ReceiptError("incomplete terminal bindings: " + ",".join(bad))
        js = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str); sha = hashlib.sha256(js.encode()).hexdigest(); svc.repo.record_terminal_receipt(pre_body["run_id"], sha, js, pre_sha); return sha
    except Exception as e:
        svc.repo.event(pre_body["run_id"], "receipt_error", {"phase": "terminal", "error": f"{type(e).__name__}: {str(e)[:160]}"})
        if os.environ.get("EDUMAS_RECEIPTS_STRICT") == "1": raise ReceiptError(f"terminal receipt failed: {e}") from e
        return None


def admission(repo, run_id: str, require_dataset: bool = True) -> dict:
    """Evidence admission: a run is ADMISSIBLE only with linked, valid pre + terminal receipts, a response digest equal to the stored terminal answer, a clean source tree, and provider evidence for every attempt."""
    why = []
    pre = repo.q("SELECT receipt_sha256, receipt_json FROM run_receipts WHERE run_id=?", (run_id,)); term = repo.q("SELECT receipt_sha256, receipt_json, pre_receipt_sha256 FROM run_receipts_terminal WHERE run_id=?", (run_id,))
    if not pre: why.append("missing_pre_receipt")
    if not term: why.append("missing_terminal_receipt")
    if pre and term:
        pb, tb = json.loads(pre[0][1]), json.loads(term[0][1])
        if pb.get("receipt_version") != RECEIPT_V2 or tb.get("receipt_version") != RECEIPT_V2: why.append("legacy_receipt_version")
        if term[0][2] != pre[0][0] or tb.get("pre_receipt_sha256") != pre[0][0]: why.append("receipts_not_linked")
        why += binding_problems(tb.get("bindings", {}), terminal=True)
        why += memory_binding_problems(pb, tb)
        why += resource_binding_problems(pb, tb)
        if pb.get("identities", {}).get("source", {}).get("src_dirty"): why.append("dirty_source_tree")
        if require_dataset and tb.get("bindings", {}).get("dataset_sha256") == _sha("interactive-no-dataset"): why.append("no_dataset_binding")
        run = repo.get_run(run_id)
        if run and run.get("response_json"):
            if json.loads(run["response_json"]).get("answer") is not None and _sha(json.loads(run["response_json"])["answer"].encode()) != tb["bindings"].get("response_sha256"): why.append("response_digest_mismatch")
        n_inf = repo.q("SELECT COUNT(*) FROM inference_attempts WHERE run_id=?", (run_id,))[0][0]; n_ob = repo.q("SELECT COUNT(*) FROM outbound_evidence WHERE run_id=?", (run_id,))[0][0]
        if n_inf != n_ob: why.append(f"provider_evidence_incomplete:{n_ob}/{n_inf}")
    return {"run_id": run_id, "admissible": not why, "reasons": why}
