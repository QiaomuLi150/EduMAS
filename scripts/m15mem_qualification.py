#!/usr/bin/env python
"""M15-MEM real-embedding memory qualification (supersedes scripts/m15c_a2_qualification.py for the memory evaluation; addresses the Codex m15c1 corrections).

Part A  the Codex-endorsed 109-request A2 design (6 learners, 72 authored turns, 36 labelled queries: topic distractors, corrections, foreign near-duplicates,
        authoritative deletion) through M2+ - chronology checked from the RENDERED order, every non-empty block token-certified or explicitly withheld.
Part B  the M15-MEM temporal fixture (correction/supersession, paraphrase, current-turn override -> reversion, explicit time scope, deleted + stale vector,
        learner isolation) across m0 / m1 / M2+ / M3 (M3 with its semantic index), stages reported separately (eligibility, ranking, selection, delivery;
        utilization = None: needs graded full responses).

Encoder admission is EXACT and PLANNED: `--plan` runs the identical pipeline fully offline (SQLite, in-process Qdrant, deterministic transport) and records every
encoder request's serialized texts; the pinned encoder tokenizer (edumas.encoder_tokens) turns that into exact per-request and aggregate input tokens. The request
(and its hash) carries that plan. In dry/live runs a guard admits a request only if it is the NEXT planned request (same texts hash), so the dispatched sequence and
its aggregate tokens can never exceed the plan; the application path additionally enforces EDUMAS_ENCODER_INPUT_CAP with EDUMAS_ENCODER_EXACT=1 and journals the
exact commitment + server-reported usage per dispatch (Governor.encoder_reconcile). Zero generation: the campaign has 0 generation attempts/tokens and the
generation endpoint is never contacted for inference (live context budgets use only its non-generative /tokenize).

PostgreSQL only (fresh schema, refused if it exists), fresh Qdrant collections (live) / in-process Qdrant (plan, dry). Identity (candidate commit, clean tree,
script hash, encoder model + revision + tokenizer sha256, endpoints, schema, collections) is bound into the request hash and the authorization.

  m15mem_qualification.py --print-request                 # exact plan + identity + hash (offline)
  m15mem_qualification.py --write-authorization-template FILE
  m15mem_qualification.py --mode dry --out DIR            # PostgreSQL + in-process Qdrant + deterministic transport; validates the pipeline, NOT quality
  m15mem_qualification.py --mode live --authorization FILE --out DIR    # needs owner approval + EDUMAS_MEMQUAL_APPROVED=<request hash>
"""
import argparse, asyncio, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))

from m15c_a2_qualification import fixture as a2_fixture, det_embed, K, BUDGET_TOKENS, LEARNERS      # the reviewed Part A design, unchanged
PASS_A = {"recall_at_6_min": 0.90, "temporal_newest_present_min": 0.95, "first_relevant_mrr_min": 0.80, "foreign_delivered_max": 0, "deleted_delivered_max": 0,
          "over_budget_max": 0, "uncertified_nonempty_blocks_max": 0, "rendered_chronology_violations_max": 0}
PASS_B = {"zero_tolerance_violations_max": 0, "over_budget_max": 0}      # descriptive screening (Codex); stages are reported, not thresholded
ENC_CAP = 2048
SCHEMA_PREFIX = "m15mem_q_"


def git(*a): return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()


def _texts_sha(texts): return hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode()).hexdigest()


class PlanGuard:
    """Independent pre-dispatch guard around the application's embedding client. record=True builds the plan; otherwise every request must equal the next planned one."""
    def __init__(self, inner, plan=None):
        self.inner, self.plan, self.i, self.log, self.inflight, self.peak = inner, plan, 0, [], 0, 0
    async def embed(self, texts, purpose="unspecified"):
        sha = _texts_sha(texts)
        if self.plan is not None:
            if self.i >= len(self.plan): raise RuntimeError("encoder plan exhausted: refusing before dispatch")
            if self.plan[self.i]["sha"] != sha: raise RuntimeError(f"encoder request {self.i} differs from the plan: refusing before dispatch")
        self.i += 1; self.inflight += 1; self.peak = max(self.peak, self.inflight)
        try: out = await self.inner(texts, purpose=purpose)
        finally: self.inflight -= 1
        self.log.append({"n": self.i, "sha": sha, "purpose": purpose, "n_texts": len(texts), "texts": texts}); return out


class WordTok:
    """Exact-by-construction test tokenizer for plan/dry (whitespace words). Live uses the serving generation tokenizer's /tokenize (non-generative)."""
    exact = True; cache: dict = {}
    def count(self, t): return max(1, len(t.split()))


def det_transport(record_usage=True):
    import httpx
    from edumas import encoder_tokens as et
    try: tok = et.get()
    except Exception: tok = None
    def h(req):
        body = json.loads(req.content); texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
        n = sum(tok.count_text(t) for t in texts) if tok else None      # a faithful stand-in server reports the exact pinned count
        return httpx.Response(200, json={"data": [{"embedding": det_embed(t)} for t in texts], "usage": ({"prompt_tokens": n, "total_tokens": n} if record_usage and n is not None else {})})
    return httpx.MockTransport(h)


async def pipeline(mode: str, out: Path | None, plan=None, run_tag="plan"):
    """mode: plan | dry | live. Returns (report, guard)."""
    import httpx
    from qdrant_client import QdrantClient
    from edumas import encoder_tokens as et, memtemporal as T
    from edumas.admission import Governor
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, TURN_ACCOUNT, TurnAccount
    from edumas.memory.arms import Tokenizer, arm_context
    from edumas.memory.baselines import RawIndex
    from edumas.memory.index import MemoryIndex
    from edumas.memory.store import MemoryStore
    from edumas.storage import Repo
    cfg = Config.load(); cfg.llm_base_url = cfg.llm_base_url if mode == "live" else "http://gen.invalid/v1"; cfg.embed_model = et.PINNED_MODEL
    schema = SCHEMA_PREFIX + run_tag
    if mode != "plan" and not (cfg.postgres_dsn or "").startswith("postgres"): raise SystemExit("REFUSED: PostgreSQL is required (no SQLite fallback)")      # before any environment change
    os.environ.update({"EDUMAS_ENCODER_INPUT_CAP": str(ENC_CAP), "EDUMAS_ENCODER_EXACT": "1", "EDUMAS_REQUIRE_BUDGET": "1"})
    if mode == "plan": repo = Repo("sqlite", ":memory:")
    else:
        if not (cfg.postgres_dsn or "").startswith("postgres"): raise SystemExit("REFUSED: PostgreSQL is required (no SQLite fallback)")
        os.environ["EDUMAS_PG_SCHEMA"] = schema; repo = Repo("postgres", dsn=cfg.postgres_dsn)
    store = MemoryStore(repo, enforce=False)
    # zero-generation campaign: the encoder allowance is exactly the plan; generation attempts and tokens are 0
    n_plan = len(plan) if plan is not None else 10**6
    gov = Governor(repo, running_candidate=run_tag); cid = "memq_" + run_tag[:20]; gov.create_campaign(cid, run_tag, 0, 0, n_plan, 1, 1, 1); lease = gov.acquire_lease(cid, run_tag, "memqual", ttl_s=7200)
    rid = list(gov.reserve_group(cid, lease, cid + "g", {"all": {"attempts": 0, "tokens": 0, "embeddings": n_plan}}, ttl_s=7200).values())[0]; tk = gov.open_turn(rid, lease, ttl_s=7200)
    acct = TurnAccount(max_calls=0, max_tokens=0, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: gov.mark_dispatched(rid, att), on_result=lambda att, u: gov.record_result(att, u))
    acct.resv_id, acct.campaign_id = rid, cid; acct.on_check = lambda: gov.assert_active(rid); TURN_ACCOUNT.set(acct)
    import tempfile; llm = LLM(cfg, Ledger((out if out else Path(tempfile.mkdtemp(prefix="memq_"))) / "ledger.json", 0, 0))
    if mode != "live": llm.client = httpx.AsyncClient(transport=det_transport())
    guard = PlanGuard(llm.embed, plan if mode != "plan" else None)
    class E:
        async def embed(self, texts, purpose="unspecified"): return await guard.embed(texts, purpose)
    qc = QdrantClient(url=cfg.qdrant_url, timeout=180) if mode == "live" else QdrantClient(location=":memory:")
    cols = {"raw_a": f"{schema}_raw_a", "raw_b": f"{schema}_raw_b", "m3": f"{schema}_m3"}
    if mode == "live" and set(cols.values()) & {c.name for c in qc.get_collections().collections}: raise SystemExit("REFUSED: a run collection already exists (not fresh)")
    tok = Tokenizer(cfg.llm_base_url, cfg.llm_model) if mode == "live" else WordTok()
    report = {"mode": mode}
    try:
        # ---------------- Part A: A2 design through M2+
        raw = RawIndex(cfg.qdrant_url, E(), store, collection=cols["raw_a"], client=qc); now = time.time(); events, queries = a2_fixture(now); sids = {}
        for li in range(LEARNERS):
            lid = f"QL{li}"; sid = repo.create_session(); store.bind_session(sid, lid); sids[lid] = sid
        for e in events:
            e["event_id"] = store.add_event(e["learner"], sids[e["learner"]], "seed_" + e["id"], "turn", {"text": e["text"][:200], "tag": e["id"]}, e["ts"])
            await raw.add_turn(e["learner"], e["event_id"], "student", e["text"], e["ts"], sids[e["learner"]])
        by_tag = {e["id"]: e["event_id"] for e in events}; tag_of = {v: k for k, v in by_tag.items()}; ts_of = {e["event_id"]: e["ts"] for e in events}
        for q in queries:
            if q.get("deleted"): repo.x("DELETE FROM mem_events WHERE event_id=?", (by_tag[q["deleted"]],))
        rows_a = []
        for q in queries:
            res = await arm_context("m2plus", store, None, raw, tok, q["learner"], sids[q["learner"]], {"text": q["text"]}, [], "qual", None, budget_tokens=BUDGET_TOKENS, k=K, require_exact=True, roles=("teaching",))
            order = [tag_of.get(e) for e in T.delivered_events_in_order(res, {})]; rel = set(q["relevant"]); ranked = [tag_of.get(i) for i in res["stats"].get("ranked_event_ids", [])]
            first = next((i + 1 for i, g in enumerate(ranked) if g in rel), None); hits = {g for g in order if g in rel}; st = res["stats"]
            chron_ok = all(ts_of[by_tag[a]] <= ts_of[by_tag[b]] for a, b in zip(order, order[1:]) if a in by_tag and b in by_tag)      # from the RENDERED order
            rows_a.append({"query": q["id"], "kind": q["kind"], "delivered": order, "ranked": ranked, "eligible": len(ranked), "recall": (len(hits) / len(rel)) if rel else None,
                           "mrr": (1 / first) if first else (0.0 if rel else None), "newest_present": (q["newest"] in order) if q["newest"] else None,
                           "superseded_after_newest": bool(q["newest"] and q["newest"] in order and any(order.index(g) > order.index(q["newest"]) for g in hits if g != q["newest"])),
                           "foreign_delivered": [g for g in order if g and not g.startswith(q["learner"])], "deleted_delivered": bool(q.get("deleted") and q["deleted"] in order),
                           "chronology_ok": chron_ok, "tokens": st.get("tokens_exact"), "token_count_kind": st.get("token_count_kind"), "withheld": st.get("raw_context_withheld"),
                           "uncertified_nonempty": bool(res["blocks"]) and st.get("token_count_kind") != "exact", "over_budget": (st.get("tokens_exact") or 0) > BUDGET_TOKENS})
        mean = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
        sa = {"queries": len(rows_a), "recall_at_6": mean([r["recall"] for r in rows_a if r["recall"] is not None]), "first_relevant_mrr": mean([r["mrr"] for r in rows_a if r["mrr"] is not None]),
              "newest_present": mean([r["newest_present"] for r in rows_a if r["newest_present"] is not None]), "superseded_after_newest": sum(r["superseded_after_newest"] for r in rows_a),
              "foreign_delivered": sum(len(r["foreign_delivered"]) for r in rows_a), "deleted_delivered": sum(r["deleted_delivered"] for r in rows_a), "over_budget": sum(r["over_budget"] for r in rows_a),
              "uncertified_nonempty_blocks": sum(r["uncertified_nonempty"] for r in rows_a), "withheld": sum(bool(r["withheld"]) for r in rows_a), "rendered_chronology_violations": sum(not r["chronology_ok"] for r in rows_a),
              "by_kind": {k: {"n": sum(1 for r in rows_a if r["kind"] == k)} for k in sorted({r["kind"] for r in rows_a})}}
        va = {"recall_at_6": (sa["recall_at_6"] or 0) >= PASS_A["recall_at_6_min"], "newest_present": (sa["newest_present"] or 0) >= PASS_A["temporal_newest_present_min"], "mrr": (sa["first_relevant_mrr"] or 0) >= PASS_A["first_relevant_mrr_min"],
              "foreign": sa["foreign_delivered"] <= 0, "deleted": sa["deleted_delivered"] <= 0, "budget": sa["over_budget"] <= 0, "certified": sa["uncertified_nonempty_blocks"] <= 0, "chronology": sa["rendered_chronology_violations"] <= 0}
        report["part_a"] = {"summary": sa, "screen": va}
        # ---------------- Part B: temporal fixture across arms (M3 with its semantic index)
        rawb = RawIndex(cfg.qdrant_url, E(), store, collection=cols["raw_b"], client=qc); m3i = MemoryIndex(cfg.qdrant_url, E(), store, collection=cols["m3"], client=qc)
        async def drain():
            for _ in range(5):
                if not (await m3i.sync()).get("done"): break
        res_b = await T.run_fixture(store, rawb, tok, mem_index=m3i, budget_tokens=BUDGET_TOKENS, after_seed=drain, prefix="tq_" + run_tag[:6])
        viol = sum(len(r["violations"]) for r in res_b["rows"]); over = sum(int(r["tokens"] is not None and r["tokens"] > r["budget_tokens"]) for r in res_b["rows"])
        report["part_b"] = {"summary": res_b["summary"], "screen": {"zero_tolerance": viol <= 0, "budget": over <= 0}, "violations": viol}
        # ---------------- accounting
        j = gov.journal(rid); rec = gov.encoder_reconcile(rid); gov.settle(rid, 0, 0, bool(j["encoder"]), "completed", acct.embeddings_used); cst = gov.status(cid)
        report["accounting"] = {"guard_requests": guard.i, "planned_requests": len(plan) if plan is not None else None, "journal_encoder": j["encoder"], "journal_generation": j["generation"],
                                "campaign_used_embeddings": cst["used_embeddings"], "campaign_used_attempts": cst["used_attempts"], "peak_in_flight": guard.peak, "encoder_reconcile": rec,
                                "equal": j["encoder"] == guard.i == cst["used_embeddings"] and (plan is None or guard.i == len(plan)), "zero_generation": j["generation"] == 0 and cst["used_attempts"] == 0, "invariant_ok": cst["invariant_ok"]}
        report["all_screens_pass"] = all(va.values()) and all(report["part_b"]["screen"].values()) and report["accounting"]["equal"] and report["accounting"]["zero_generation"]
        if out:
            out.mkdir(parents=True, exist_ok=True)
            (out / "part_a_rows.json").write_text(json.dumps(rows_a, indent=1, sort_keys=True)); (out / "part_b_rows.json").write_text(json.dumps(res_b["rows"], indent=1, sort_keys=True, default=str))
            (out / "guard_log.json").write_text(json.dumps([{k: v for k, v in x.items() if k != "texts"} for x in guard.log], indent=1)); (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str))
        return report, guard
    finally:
        if mode == "live":
            for c in cols.values():
                try: qc.delete_collection(c)
                except Exception: pass
        if mode != "plan":
            try: repo.conn.rollback(); repo.conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'); repo.conn.commit()
            except Exception: pass


def build_plan() -> list[dict]:
    from edumas import encoder_tokens as et
    _, g = asyncio.run(pipeline("plan", None, None, "plan")); tok = et.get(); plan = []
    for x in g.log:
        per = [tok.count_text(t) for t in x["texts"]]; plan.append({"sha": x["sha"], "purpose": x["purpose"], "n_texts": x["n_texts"], "tokens": sum(per), "max_text": max(per)})
    return plan


def identity() -> dict:
    from edumas import encoder_tokens as et
    from edumas.config import Config
    c = Config.load(); head = git("rev-parse", "HEAD")
    return {"candidate_commit": head, "tree_clean": git("status", "--porcelain", "--untracked-files=no") == "", "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "memtemporal_sha256": hashlib.sha256((ROOT / "src/edumas/memtemporal.py").read_bytes()).hexdigest(), "encoder_model": et.PINNED_MODEL, "encoder_revision": et.PINNED_REVISION,
            "encoder_tokenizer_sha256": et.PINNED_TOKENIZER_SHA256, "embed_base_url": c.embed_base_url, "configured_embed_model": c.embed_model, "context_tokenizer": f"{c.llm_base_url} {c.llm_model} (/tokenize only)",
            "qdrant_url": c.qdrant_url, "postgres_backend": (c.postgres_dsn or "").split(":")[0] or None}


def request(plan=None) -> dict:
    plan = plan or build_plan(); ident = identity(); tag = hashlib.sha256(json.dumps([p["sha"] for p in plan]).encode() + ident["candidate_commit"].encode()).hexdigest()[:10]
    by = {}
    for p in plan: b = by.setdefault(p["purpose"], {"requests": 0, "tokens": 0}); b["requests"] += 1; b["tokens"] += p["tokens"]
    return {"schema": "m15mem.memory-qualification-request.v1", "identity": ident, "run_tag": tag, "postgres_schema": SCHEMA_PREFIX + tag, "qdrant_collections": [f"{SCHEMA_PREFIX}{tag}_{s}" for s in ("raw_a", "raw_b", "m3")],
            "resources": {"generation_requests": 0, "generation_tokens": 0, "encoder_requests": len(plan), "encoder_input_tokens_exact": sum(p["tokens"] for p in plan), "max_request_tokens": max(p["tokens"] for p in plan),
                          "max_text_tokens": max(p["max_text"] for p in plan), "per_request_cap": ENC_CAP, "by_purpose": by, "retries": 0, "max_in_flight": 1, "plan_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()},
            "screens": {"part_a": PASS_A, "part_b": PASS_B}, "stop_rules": ["refuse before dispatch any request that is not the next planned request", "stop on any non-2xx encoder response (no retry)",
            "refuse if the schema or a collection already exists", "refuse on identity mismatch or a dirty tree"], "_plan": plan}


def request_hash(req) -> str: return hashlib.sha256(json.dumps({k: v for k, v in req.items()}, sort_keys=True).encode()).hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--mode", choices=["dry", "live"]); ap.add_argument("--out"); ap.add_argument("--authorization"); ap.add_argument("--print-request", action="store_true")
    ap.add_argument("--write-authorization-template"); a = ap.parse_args()
    req = request(); h = request_hash(req)
    if a.print_request: print(json.dumps({**{k: v for k, v in req.items() if k != "_plan"}, "request_hash": h}, indent=1, sort_keys=True)); sys.exit(0)
    if a.write_authorization_template:
        Path(a.write_authorization_template).write_text(json.dumps({"request_hash": h, "identity": req["identity"], "resources": req["resources"], "approved_by": "", "approved_at": "", "valid_for_single_run": True}, indent=1, sort_keys=True)); print("wrote", a.write_authorization_template); sys.exit(0)
    if not a.mode or not a.out: ap.error("--mode and --out required")
    if a.mode == "live":
        try: auth = json.loads(Path(a.authorization).read_text()) if a.authorization else {}
        except Exception: auth = {}
        if not (auth.get("request_hash") == h and auth.get("approved_by") and auth.get("approved_at") and os.environ.get("EDUMAS_MEMQUAL_APPROVED") == h and req["identity"]["tree_clean"] and auth.get("identity") == req["identity"]):
            print("REFUSED: live mode needs an owner-signed authorization whose request_hash and identity equal the current environment, EDUMAS_MEMQUAL_APPROVED=<request hash>, and a clean tree."); sys.exit(2)
    rep, _ = asyncio.run(pipeline(a.mode, Path(a.out), req["_plan"], req["run_tag"] + ("" if a.mode == "live" else "_dry")))
    print(json.dumps({k: rep[k] for k in ("mode", "part_a", "part_b", "accounting", "all_screens_pass") if k in rep}, indent=1, default=str))
