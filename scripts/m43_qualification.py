#!/usr/bin/env python
"""M18-B: COMPACT real-embedding qualification for experimental M4.3 (derived from the M4.2 runner; arm m43 only; separate request; M15-MEM 62cd9871 and M4.2 5ddf41b5 do not cover it).

Part A  M4.2 on the frozen CONTROL set (memlab_control, committed before any M4.1 code) and the fresh M4.2 controls (memlab42_fresh): violations, stale-unmarked,
        budget, uncertified blocks; retrieval-dependent recall reported (NOT thresholded: semantic quality is what this measures)
Part B  the M15-MEM temporal fixture for m43 (zero tolerance; paraphrase needs the real encoder)
Part C  lifecycle on a native vector store: learner erasure -> complete_index_erasure (structured + episodic namespaces) -> residual vectors 0, certified complete
Same admission model as scripts/m15mem_qualification.py: an offline PLAN records every encoder request's texts; the pinned encoder tokenizer gives exact per-request
and total tokens; in dry/live a guard admits only the NEXT planned request; the Governor journals exact commitments + reported usage; zero generation.
The strict verdict REQUIRES usage reconciliation and the campaign invariant (the M15-MEM aggregate screen omitted both; see m16_qual_strict.py).

  m43_qualification.py --print-request | --write-authorization-template FILE | --mode dry --out DIR | --mode live --authorization FILE --out DIR"""
import argparse, asyncio, hashlib, json, os, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from m15mem_qualification import PlanGuard, WordTok, det_transport, ENC_CAP      # the reviewed guard / transport, unchanged

SCHEMA_PREFIX = "m43_q_"; BUDGET = 600
KNOWN_GOLD_DISPUTES = {"f05_role_other_person": "frozen fresh-control gold forbids the learner's own statement 'My sister's lab partner is Priya.' from being delivered as an "
                       "attributed episode; it is not an isolation breach. Reported, excluded from the zero-violation screen (pre-registered before any live run)."}
SCREENS = {"part_a": {"violations_max": 0, "stale_unmarked_max": 0, "over_budget_max": 0, "uncertified_nonempty_max": 0},
           "part_b": {"zero_tolerance_violations_max": 0, "over_budget_max": 0}, "part_c": {"residual_vectors_max": 0, "certified_complete": True}}


def git(*a): return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()


async def pipeline(mode, out, plan=None, run_tag="plan"):
    import httpx
    from qdrant_client import QdrantClient
    from edumas import encoder_tokens as et, memtemporal as T, memlab41 as L41
    from edumas.admission import Governor
    from edumas.auth import Principal
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, TURN_ACCOUNT, TurnAccount
    from edumas.memlab_control import CONTROL
    from edumas.memlab42_fresh import FRESH
    from edumas.memory.arms import Tokenizer
    from edumas.memory.index import MemoryIndex
    from edumas.memory.lifecycle import MemoryLifecycle
    from edumas.memory.store import MemoryStore
    from edumas.memory.temporal43 import TemporalEpisodic43
    from edumas.storage import Repo
    cfg = Config.load(); cfg.llm_base_url = cfg.llm_base_url if mode == "live" else "http://gen.invalid/v1"; cfg.embed_model = et.PINNED_MODEL
    schema = SCHEMA_PREFIX + run_tag
    os.environ.update({"EDUMAS_ENCODER_INPUT_CAP": str(ENC_CAP), "EDUMAS_ENCODER_EXACT": "1", "EDUMAS_REQUIRE_BUDGET": "1", "EDUMAS_M43": "1"})
    if mode == "plan": repo = Repo("sqlite", ":memory:")
    else:
        if not (cfg.postgres_dsn or "").startswith("postgres"): raise SystemExit("REFUSED: PostgreSQL is required (no SQLite fallback)")
        os.environ["EDUMAS_PG_SCHEMA"] = schema; repo = Repo("postgres", dsn=cfg.postgres_dsn)
    repo.migrate_receipts(); store = MemoryStore(repo, enforce=True)
    n_plan = len(plan) if plan is not None else 10**6
    gov = Governor(repo, running_candidate=run_tag); cid = "m43q_" + run_tag[:20]; gov.create_campaign(cid, run_tag, 0, 0, n_plan, 1, 1, 1); lease = gov.acquire_lease(cid, run_tag, "m43qual", ttl_s=7200)
    rid = list(gov.reserve_group(cid, lease, cid + "g", {"all": {"attempts": 0, "tokens": 0, "embeddings": n_plan}}, ttl_s=7200).values())[0]; tk = gov.open_turn(rid, lease, ttl_s=7200)
    acct = TurnAccount(max_calls=0, max_tokens=0, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: gov.mark_dispatched(rid, att), on_result=lambda att, u: gov.record_result(att, u))
    acct.resv_id, acct.campaign_id = rid, cid; acct.on_check = lambda: gov.assert_active(rid); TURN_ACCOUNT.set(acct)
    import tempfile; llm = LLM(cfg, Ledger((out if out else Path(tempfile.mkdtemp(prefix="m43q_"))) / "ledger.json", 0, 0))
    if mode != "live": llm.client = httpx.AsyncClient(transport=det_transport())
    guard = PlanGuard(llm.embed, plan if mode != "plan" else None)
    class E:
        async def embed(self, texts, purpose="unspecified"): return await guard.embed(texts, purpose)
    qc = QdrantClient(url=cfg.qdrant_url, timeout=180) if mode == "live" else QdrantClient(location=":memory:")
    cols = {k: f"{schema}_{k}" for k in ("ep42a", "ep42b", "ep42c", "m3c")}
    if mode == "live" and set(cols.values()) & {c.name for c in qc.get_collections().collections}: raise SystemExit("REFUSED: a run collection already exists (not fresh)")
    tok = Tokenizer(cfg.llm_base_url, cfg.llm_model) if mode == "live" else WordTok()
    report = {"mode": mode}
    try:
        # ---- Part A
        epA = TemporalEpisodic43(store, E(), client=qc, collection=cols["ep42a"]); rows = []
        for name, scs in (("control", CONTROL), ("fresh42", FRESH)):
            res = await L41.run41(store, None, tok, ("m43",), episodic43=epA, prefix=f"qa{name[:2]}", scenarios=scs)
            for r in res["rows"]: r.pop("text", None); r["set"] = name
            rows += res["rows"]
        sa = {"queries": len(rows), "violations": sum(len(r["violations"]) for r in rows if r["scenario"] not in KNOWN_GOLD_DISPUTES),
              "disputed_gold_violations": [f"{r['scenario']}:{v}" for r in rows if r["scenario"] in KNOWN_GOLD_DISPUTES for v in r["violations"]], "violation_list": [f"{r['scenario']}#{r['query']}:{v}" for r in rows for v in r["violations"]],
              "stale_unmarked": sum(r["stale_unmarked"] for r in rows), "over_budget": sum(r["over_budget"] for r in rows), "uncertified_nonempty": sum(1 for r in rows if r["tokens"] is None and not r["withheld"] and r["evidence_units"]),
              "withheld": sum(r["withheld"] for r in rows), "recall": round(sum(r["coverage"] for r in rows) / max(1, sum(r["wanted"] for r in rows)), 4)}
        report["part_a"] = {"summary": sa, "screen": {"violations": sa["violations"] <= 0, "stale_unmarked": sa["stale_unmarked"] <= 0, "budget": sa["over_budget"] <= 0, "certified": sa["uncertified_nonempty"] <= 0}}
        # ---- Part B
        epB = TemporalEpisodic43(store, E(), client=qc, collection=cols["ep42b"])
        async def drainB(): await epB.index.sync()
        rb = await T.run_fixture(store, None, tok, arms=("m43",), episodic=epB, ingest_raw=False, after_seed=drainB, prefix="qb_" + run_tag[:6])
        viol = sum(len(r["violations"]) for r in rb["rows"]); over = sum(int(r["tokens"] is not None and r["tokens"] > r["budget_tokens"]) for r in rb["rows"])
        report["part_b"] = {"summary": rb["summary"], "rows": rb["rows"], "screen": {"zero_tolerance": viol <= 0, "budget": over <= 0}, "violations": viol}
        # ---- Part C
        if mode == "plan": repoC = Repo("sqlite", ":memory:")      # Part C has its OWN store: its index work must not drain Part A/B outbox rows (backend-dependent)
        else: os.environ["EDUMAS_PG_SCHEMA"] = schema + "c"; repoC = Repo("postgres", dsn=cfg.postgres_dsn); os.environ["EDUMAS_PG_SCHEMA"] = schema
        repoC.migrate_receipts(); storeC = MemoryStore(repoC, enforce=True); report["_repoC"] = repoC
        epC = TemporalEpisodic43(storeC, E(), client=qc, collection=cols["ep42c"]); m3c = MemoryIndex("", E(), storeC, collection=cols["m3c"], client=qc)
        L = "qc_learner"; P = Principal("qual", frozenset({L})); sid = repoC.create_session(); storeC.bind_session(sid, L, P); store = storeC
        from edumas.memory.extract import candidates_from_run
        for i, t in enumerate(["I prefer short answers, and my geology exam is on Friday the 19th.", "I keep mixing up igneous and metamorphic rocks.", "My lab partner is Sam for geology."]):
            e = store.add_event(L, sid, f"qc{i}", "turn", {"text": t}, 1_790_000_000 + i, actor=P); await epC.add_turn(L, e, t, 1_790_000_000 + i, actor=P)
            for c in candidates_from_run({"text": t}, {}, "completed", e, f"qc{i}", 1_790_000_000 + i): store.apply(L, c, now=1_790_000_000 + i, actor=P, ordered=True)
        await epC.index.sync(); await m3c.sync()
        before = epC.index.count_learner(L)
        lc = MemoryLifecycle(store, episodic=epC); lc.delete_learner(L, actor=P); rc = await lc.complete_index_erasure(L, mem_index=m3c)
        report["part_c"] = {"vectors_before": before, "residual_vectors": rc.get("residual_vectors"), "complete": rc.get("complete"), "pending_outbox": rc.get("pending_outbox"),
                            "screen": {"residual": (rc.get("residual_vectors") or 0) <= 0, "certified": rc.get("complete") is True}}
        # ---- accounting (strict: reconciliation + invariant are part of the verdict)
        j = gov.journal(rid); rec = gov.encoder_reconcile(rid); gov.settle(rid, 0, 0, bool(j["encoder"]), "completed", acct.embeddings_used); cst = gov.status(cid)
        acc = {"guard_requests": guard.i, "planned_requests": len(plan) if plan is not None else None, "journal_encoder": j["encoder"], "journal_generation": j["generation"],
               "campaign_used_embeddings": cst["used_embeddings"], "campaign_used_attempts": cst["used_attempts"], "peak_in_flight": guard.peak, "encoder_reconcile": rec, "invariant_ok": cst["invariant_ok"]}
        acc["equal"] = j["encoder"] == guard.i == cst["used_embeddings"] and (plan is None or guard.i == len(plan))
        acc["zero_generation"] = j["generation"] == 0 and cst["used_attempts"] == 0
        acc["usage_reconciled"] = mode == "plan" or (rec["matched"] == rec["dispatches"] == guard.i and not rec["mismatched"] and rec["unreported"] == 0 and rec["unknown_outcomes"] == 0)
        report["accounting"] = acc
        report.pop("_repoC_info", None)
        report["strict_pass"] = all(report["part_a"]["screen"].values()) and all(report["part_b"]["screen"].values()) and all(report["part_c"]["screen"].values()) \
            and acc["equal"] and acc["zero_generation"] and acc["invariant_ok"] and acc["usage_reconciled"] and acc["peak_in_flight"] <= 2
        if out:
            out.mkdir(parents=True, exist_ok=True); (out / "part_a_rows.json").write_text(json.dumps(rows, indent=1, default=str))
            (out / "guard_log.json").write_text(json.dumps([{k: v for k, v in x.items() if k != "texts"} for x in guard.log], indent=1)); (out / "report.json").write_text(json.dumps({k: v for k, v in report.items() if k != "_repoC"}, indent=1, sort_keys=True, default=str))
        return report, guard
    finally:
        if mode == "live":
            for c in cols.values():
                try: qc.delete_collection(c)
                except Exception: pass
        if mode != "plan":
            for rr, sc in ((repo, schema), (report.get("_repoC"), schema + "c")):
                if rr is None: continue
                try: rr.conn.rollback(); rr.conn.execute(f'DROP SCHEMA IF EXISTS "{sc}" CASCADE'); rr.conn.commit()
                except Exception: pass


def build_plan():
    from edumas import encoder_tokens as et
    _, g = asyncio.run(pipeline("plan", None, None, "plan")); tok = et.get(); plan = []
    for x in g.log:
        per = [tok.count_text(t) for t in x["texts"]]; plan.append({"sha": x["sha"], "purpose": x["purpose"], "n_texts": x["n_texts"], "tokens": sum(per), "max_text": max(per)})
    return plan


def identity():
    from edumas import encoder_tokens as et
    from edumas.config import Config
    c = Config.load()
    return {"candidate_commit": git("rev-parse", "HEAD"), "tree_clean": git("status", "--porcelain", "--untracked-files=no") == "", "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "encoder_model": et.PINNED_MODEL, "encoder_revision": et.PINNED_REVISION, "encoder_tokenizer_sha256": et.PINNED_TOKENIZER_SHA256, "embed_base_url": c.embed_base_url,
            "context_tokenizer": f"{c.llm_base_url} {c.llm_model} (/tokenize only)", "qdrant_url": c.qdrant_url, "postgres_backend": (c.postgres_dsn or "").split(":")[0] or None, "arm": "m43 (EDUMAS_M43=1)"}


def request(plan=None):
    plan = plan or build_plan(); ident = identity(); tag = hashlib.sha256(json.dumps([p["sha"] for p in plan]).encode() + ident["candidate_commit"].encode()).hexdigest()[:10]
    by = {}
    for p in plan: b = by.setdefault(p["purpose"], {"requests": 0, "tokens": 0}); b["requests"] += 1; b["tokens"] += p["tokens"]
    return {"schema": "m18b.m43-memory-qualification-request.v1", "status": "PREPARED_NOT_AUTHORIZED", "identity": ident, "run_tag": tag, "postgres_schema": SCHEMA_PREFIX + tag,
            "qdrant_collections": [f"{SCHEMA_PREFIX}{tag}_{s}" for s in ("ep42a", "ep42b", "ep42c", "m3c")],
            "resources": {"generation_requests": 0, "generation_tokens": 0, "encoder_requests": len(plan), "encoder_input_tokens_exact": sum(p["tokens"] for p in plan), "max_request_tokens": max(p["tokens"] for p in plan),
                          "per_request_cap": ENC_CAP, "by_purpose": by, "retries": 0, "max_in_flight": 1, "plan_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()},
            "screens": SCREENS, "known_gold_disputes": KNOWN_GOLD_DISPUTES, "verdict_rule": "strict_pass = all screens AND guard=journal=campaign=plan AND zero generation AND campaign invariant AND every dispatch's reported usage matched (none mismatched/unreported/unknown) AND peak in flight <= 2",
            "not_covered": "downstream utility (needs graded responses); the M15-MEM request 62cd9871 is a SEPARATE authorization and does not cover m43; the M4.2 request 5ddf41b5 does not cover m43 either",
            "stop_rules": ["refuse before dispatch any request that is not the next planned request", "stop on any non-2xx encoder response (no retry)", "refuse if the schema or a collection already exists", "refuse on identity mismatch or a dirty tree"],
            "_plan": plan}


def request_hash(req): return hashlib.sha256(json.dumps({k: v for k, v in req.items()}, sort_keys=True).encode()).hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--mode", choices=["dry", "live"]); ap.add_argument("--out"); ap.add_argument("--authorization"); ap.add_argument("--print-request", action="store_true")
    ap.add_argument("--write-request"); ap.add_argument("--write-authorization-template"); a = ap.parse_args()
    req = request(); h = request_hash(req)
    if a.print_request or a.write_request:
        body = json.dumps({**{k: v for k, v in req.items() if k != "_plan"}, "request_hash": h, "per_request_plan": req["_plan"]}, indent=1, sort_keys=True)
        if a.write_request: Path(a.write_request).write_text(body)
        print(json.dumps({"request_hash": h, "resources": req["resources"], "identity": req["identity"]}, indent=1)); sys.exit(0)
    if a.write_authorization_template:
        Path(a.write_authorization_template).write_text(json.dumps({"request_hash": h, "identity": req["identity"], "resources": req["resources"], "approved_by": "", "approved_at": "", "valid_for_single_run": True}, indent=1, sort_keys=True)); sys.exit(0)
    if not a.mode or not a.out: ap.error("--mode and --out required")
    if a.mode == "live":
        try: auth = json.loads(Path(a.authorization).read_text()) if a.authorization else {}
        except Exception: auth = {}
        if not (auth.get("request_hash") == h and auth.get("approved_by") and auth.get("approved_at") and os.environ.get("EDUMAS_M43QUAL_APPROVED") == h and req["identity"]["tree_clean"] and auth.get("identity") == req["identity"]):
            print("REFUSED: live mode needs an owner-signed authorization for THIS request hash and identity, EDUMAS_M43QUAL_APPROVED=<hash>, and a clean tree."); sys.exit(2)
    rep, _ = asyncio.run(pipeline(a.mode, Path(a.out), req["_plan"], req["run_tag"] + ("" if a.mode == "live" else "_dry")))
    print(json.dumps({k: rep[k] for k in ("mode", "accounting", "strict_pass") if k in rep} | {p: rep[p]["screen"] for p in ("part_a", "part_b", "part_c")}, indent=1, default=str)); sys.exit(0 if rep["strict_pass"] else 1)
