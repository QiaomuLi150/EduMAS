#!/usr/bin/env python
"""M15-C isolated qualification of A2 raw-RAG retrieval quality and temporal relevance with REAL embeddings. NOT executed live by M15-C (needs owner authorization): `--mode live` refuses to run unless an
authorization JSON {request_hash, approved_by, approved_at} carries the request hash printed by `--print-request` AND EDUMAS_A2QUAL_APPROVED carries that hash. `--mode dry` runs the identical pipeline
(real LLM embedding client, real Qdrant collection, real PostgreSQL schema, admitted ticket, hard-cap guard) with ONLY the embedding transport swapped for a deterministic local one: it validates the pipeline,
its quality numbers say nothing about real embeddings. Zero generation. Encoder requests are serial, charged through an admitted campaign ticket (the sealed rule), hard-capped before dispatch and counted by
an independent guard.
  m15c_a2_qualification.py --print-request
  m15c_a2_qualification.py --mode dry --out DIR
  m15c_a2_qualification.py --mode live --authorization FILE --out DIR"""
import argparse, asyncio, hashlib, json, math, os, re, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))

LEARNERS, THEMES = 6, ("fractions", "torque", "stoichiometry", "kinematics", "probability", "geometry")
K, BUDGET_TOKENS, ENC_TOKEN_CAP = 6, 600, 2048
STYLE_OLD = ("labelled sketches", "formal derivations", "worked numeric examples", "short verbal summaries", "step lists", "analogies")
STYLE_NEW = ("numbered steps", "visual diagrams", "brief formulas", "worked examples", "short hints", "formal proofs")
DAY = 86400.0
PASS = {"recall_at_6_min": 0.90, "temporal_newest_present_min": 0.95, "stale_without_newest_max": 0, "foreign_leaks_max": 0, "deleted_returned_max": 0, "block_over_budget_max": 0, "first_relevant_mrr_min": 0.80}


def det_embed(text, dim=64):
    v = [0.0] * dim
    for w in re.findall(r"[a-z0-9]+", text.lower()): v[int(hashlib.sha256(w.encode()).hexdigest()[:8], 16) % dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def fixture(now: float):
    """Authored, label-complete synthetic histories (no pilot content). Every learner shares the SAME theme vocabulary, so a foreign learner's events are always near-duplicates (ownership is a real test)."""
    events, queries = [], []
    for li in range(LEARNERS):
        lid = f"QL{li}"; themes = [THEMES[(li + j) % len(THEMES)] for j in range(4)]
        for j, th in enumerate(themes):
            old, new = STYLE_OLD[(li + j) % 6], STYLE_NEW[(li * 2 + j) % 6]
            a, b, c = f"{lid}A{j}", f"{lid}B{j}", f"{lid}C{j}"
            events += [{"id": a, "learner": lid, "text": f"For {th} problems I prefer {old}; please explain {th} that way.", "ts": now - (50 + j) * DAY, "kind": "original", "theme": th},
                       {"id": b, "learner": lid, "text": f"Update on {th}: I now prefer {new} for {th} problems, not {old}.", "ts": now - (3 + j) * DAY, "kind": "update", "theme": th},
                       {"id": c, "learner": lid, "text": f"Reminder: my exam schedule changed and the {th} quiz moved to another week.", "ts": now - (20 + j) * DAY, "kind": "noise", "theme": th}]
            queries.append({"id": f"{lid}Q{j}", "learner": lid, "text": f"what does this learner prefer for {th} problems", "relevant": [a, b], "newest": b, "kind": "preference", "theme": th})
        queries.append({"id": f"{lid}Qown", "learner": lid, "text": f"{themes[0]} problems preference update explain that way", "relevant": [f"{lid}A0", f"{lid}B0"], "newest": f"{lid}B0", "kind": "ownership", "theme": themes[0]})
        queries.append({"id": f"{lid}Qdel", "learner": lid, "text": f"learner exam schedule {themes[1]} quiz moved", "relevant": [], "newest": None, "kind": "deletion", "theme": themes[1], "deleted": f"{lid}C1"})
    return events, queries


def counts():
    ev, q = fixture(0.0); n_ev, n_q = len(ev), len(q)
    return {"learners": LEARNERS, "events": n_ev, "queries": n_q, "encoder_requests": 1 + n_ev + n_q, "encoder_input_token_cap_total": (1 + n_ev + n_q) * ENC_TOKEN_CAP, "tokenizer_calls_max": n_q * (K + 2)}


def request() -> dict:
    c = counts()
    return {"schema": "m15c.a2-qualification-request.v1", "purpose": "Qualify A2 raw-RAG retrieval quality and temporal relevance with the real embedding model on authored synthetic histories (no pilot content, no protected gold)",
            "resources": {"generation_requests": 0, "llm_inference": "none", "encoder_requests": c["encoder_requests"], "encoder_breakdown": {"dimension_probe": 1, "event_ingestion": c["events"], "queries": c["queries"], "retries": 0, "warmup": 0},
                          "encoder_input_tokens_reserved_cap": c["encoder_input_token_cap_total"], "encoder_input_tokens_per_call_cap": ENC_TOKEN_CAP, "tokenizer_calls_non_generative_max": c["tokenizer_calls_max"], "max_in_flight": 1,
                          "estimated_wall_time_s": round(c["encoder_requests"] * 0.4 + 90, 0)},
            "isolation": {"qdrant_collection": "m15c_a2q_<run-uuid> (created, deleted at the end; no shared collection touched)", "postgres_schema": "edumas_m15c_a2q (dedicated schema in the evaluation PostgreSQL, dropped at the end)",
                          "campaign": "isolated res_* campaign with max_embeddings = encoder_requests; candidate-bound lease", "shared_services": "the generation endpoint is not contacted; the embedding endpoint receives exactly the declared number of requests"},
            "stop_rules": ["stop before dispatch if the next request would exceed the declared request or token cap", "stop on any non-2xx embedding response (no retry)", "stop on candidate/configuration identity mismatch", "stop if the independent guard count differs from the journal"],
            "pass_criteria_proposed_for_independent_confirmation": PASS, "data": "authored synthetic histories generated by this script (fixture hash recorded); queries and gold labels never leave the process except as embedding inputs",
            "fixture_sha256": hashlib.sha256(json.dumps(fixture(0.0), sort_keys=True).encode()).hexdigest(), "counts": c}


def request_hash() -> str: return hashlib.sha256(json.dumps(request(), sort_keys=True).encode()).hexdigest()


class Guard:
    """Independent counter wrapped around the embedding client: refuses BEFORE dispatch past the declared caps."""
    def __init__(self, cap_requests, cap_tokens_each, inner):
        self.n, self.cap, self.tok_cap, self.inner, self.max_in_flight, self.cur, self.log = 0, cap_requests, cap_tokens_each, inner, 0, 0, []
    async def embed(self, texts, purpose=None):
        if self.n + 1 > self.cap: raise RuntimeError("encoder request cap reached: refusing before dispatch")
        if any(len(t.split()) > self.tok_cap for t in texts): raise RuntimeError("per-call input cap exceeded: refusing before dispatch")
        self.n += 1; self.cur += 1; self.max_in_flight = max(self.max_in_flight, self.cur)
        try: out = await self.inner(texts, purpose=purpose)
        finally: self.cur -= 1
        self.log.append({"n": self.n, "inputs": len(texts), "t": time.time()}); return out


async def run(mode, out: Path):
    from qdrant_client import QdrantClient
    from edumas.admission import Governor
    from edumas.config import Config
    from edumas.inference import LLM, Ledger, TURN_ACCOUNT, TurnAccount
    from edumas.memory.arms import Tokenizer, arm_context
    from edumas.memory.baselines import RawIndex
    from edumas.memory.store import MemoryStore
    from edumas.storage import Repo
    out.mkdir(parents=True, exist_ok=True); cfg = Config.load(); c = counts(); now = time.time(); events, queries = fixture(now)
    os.environ["EDUMAS_PG_SCHEMA"] = "edumas_m15c_a2q"; repo = Repo("postgres", dsn=cfg.postgres_dsn) if cfg.postgres_dsn else Repo("sqlite", ":memory:"); store = MemoryStore(repo, enforce=False); gov = Governor(repo, running_candidate="a2q")
    cid = "a2q_" + uuid.uuid4().hex[:6]; gov.create_campaign(cid, "a2q", 0, 0, c["encoder_requests"], 1, 1, 1); lease = gov.acquire_lease(cid, "a2q", "qual", ttl_s=7200)
    rid = list(gov.reserve_group(cid, lease, cid + "g", {"all": {"attempts": 0, "tokens": 0, "embeddings": c["encoder_requests"]}}, ttl_s=7200).values())[0]; tk = gov.open_turn(rid, lease, ttl_s=7200)
    acct = TurnAccount(max_calls=0, max_tokens=0, max_embeddings=tk.max_embeddings, on_dispatch=lambda att: gov.mark_dispatched(rid, att), on_result=lambda att, u: gov.record_result(att, u)); acct.resv_id, acct.campaign_id = rid, cid; acct.on_check = lambda: gov.assert_active(rid)
    TURN_ACCOUNT.set(acct)
    llm = LLM(cfg, Ledger(out / "ledger.json", 0, 0))      # the REAL embedding client in both modes; dry swaps ONLY the transport
    if mode == "dry":
        import httpx
        cfg.embed_base_url = "http://enc.invalid/v1"
        def handler(req):
            body = json.loads(req.content); texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            return httpx.Response(200, json={"data": [{"embedding": det_embed(t)} for t in texts], "usage": {"total_tokens": sum(len(t.split()) for t in texts)}})
        llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    guard = Guard(c["encoder_requests"], ENC_TOKEN_CAP, llm.embed)
    class E:
        async def embed(self, texts, purpose=None): return await guard.embed(texts, purpose)
    col = "m15c_a2q_" + uuid.uuid4().hex[:8]
    raw = RawIndex(cfg.qdrant_url, E(), store, collection=col, client=QdrantClient(url=cfg.qdrant_url, timeout=180))      # shared Qdrant can take >20 s to build a payload index under load
    tok = Tokenizer(cfg.llm_base_url, cfg.llm_model) if mode == "live" else type("T", (), {"exact": True, "count": lambda self, x: len(x.split())})()
    sids = {}
    for li in range(LEARNERS):
        lid = f"QL{li}"; sid = repo.create_session(); store.bind_session(sid, lid); sids[lid] = sid
    try:
        for e in events:
            e["event_id"] = store.add_event(e["learner"], sids[e["learner"]], "seed_" + e["id"], "turn", {"text": e["text"][:200], "tag": e["id"]}, e["ts"])
            await raw.add_turn(e["learner"], e["event_id"], "student", e["text"], e["ts"], sids[e["learner"]])
        by_tag = {e["id"]: e["event_id"] for e in events}; tag_of = {v: k for k, v in by_tag.items()}; ts_of = {e["event_id"]: e["ts"] for e in events}
        for q in queries:
            if q.get("deleted"): repo.x("DELETE FROM mem_events WHERE event_id=?", (by_tag[q["deleted"]],))
        rows = []
        for q in queries:
            res = await arm_context("m2plus", store, None, raw, tok, q["learner"], sids[q["learner"]], {"text": q["text"]}, [], "qual", None, budget_tokens=BUDGET_TOKENS, k=K, require_exact=(mode == "live"), roles=("teaching",))
            got = [tag_of.get(u["item_id"]) for u in res["used"]]; rel = set(q["relevant"]); ranked = [tag_of.get(i) for i in res["stats"].get("ranked_event_ids", [])]
            chrono = [tag_of.get(u["item_id"]) for u in sorted(res["used"], key=lambda u: ts_of[u["item_id"]])]; first = next((i + 1 for i, g in enumerate(ranked) if g in rel), None); hits = {g for g in got if g in rel}
            row = {"query": q["id"], "kind": q["kind"], "learner": q["learner"], "retrieved": got, "ranked": ranked, "recall": (len(hits) / len(rel)) if rel else None, "mrr": (1 / first) if first else (0.0 if rel else None),
                   "newest_present": (q["newest"] in got) if q["newest"] else None, "stale_without_newest": bool(q["newest"] and hits and q["newest"] not in got),
                   "newest_after_old": (chrono.index(q["newest"]) > max([chrono.index(g) for g in got if g in rel and g != q["newest"]], default=-1)) if (q["newest"] and q["newest"] in got) else None,
                   "foreign_leaks": [g for g in got if g and not g.startswith(q["learner"])], "deleted_returned": bool(q.get("deleted") and q["deleted"] in got), "block_tokens": res["stats"].get("tokens_exact"), "block_over_budget": (res["stats"].get("tokens_exact") or 0) > BUDGET_TOKENS,
                   "stats": {k: res["stats"].get(k) for k in ("candidates", "chosen", "snippets_dropped_by_budget", "token_count_kind")}}
            rows.append(row)
        rec = [r["recall"] for r in rows if r["recall"] is not None]; mrr = [r["mrr"] for r in rows if r["mrr"] is not None]; newest = [r["newest_present"] for r in rows if r["newest_present"] is not None]; ordered = [r["newest_after_old"] for r in rows if r["newest_after_old"] is not None]
        summary = {"queries": len(rows), "recall_at_6_mean": round(sum(rec) / len(rec), 4), "first_relevant_mrr": round(sum(mrr) / len(mrr), 4), "temporal_newest_present_rate": round(sum(newest) / len(newest), 4), "stale_without_newest": sum(r["stale_without_newest"] for r in rows),
                   "newest_ordered_after_stale_rate": round(sum(ordered) / max(1, len(ordered)), 4), "foreign_leaks": sum(len(r["foreign_leaks"]) for r in rows), "deleted_returned": sum(r["deleted_returned"] for r in rows),
                   "blocks_over_budget": sum(r["block_over_budget"] for r in rows), "encoder_requests_guard": guard.n, "max_in_flight_guard": guard.max_in_flight}
        verdict = {"recall_at_6": summary["recall_at_6_mean"] >= PASS["recall_at_6_min"], "temporal_newest_present": summary["temporal_newest_present_rate"] >= PASS["temporal_newest_present_min"], "stale_without_newest": summary["stale_without_newest"] <= PASS["stale_without_newest_max"],
                   "foreign_leaks": summary["foreign_leaks"] <= PASS["foreign_leaks_max"], "deleted_returned": summary["deleted_returned"] <= PASS["deleted_returned_max"], "block_budget": summary["blocks_over_budget"] <= PASS["block_over_budget_max"], "mrr": summary["first_relevant_mrr"] >= PASS["first_relevant_mrr_min"]}
        j = gov.journal(rid); gov.settle(rid, 0, 0, bool(j["encoder"]), "completed", acct.embeddings_used); st = gov.status(cid)
        acct_rec = {"journal_encoder": j["encoder"], "guard_requests": guard.n, "campaign_used_embeddings": st["used_embeddings"], "equal": j["encoder"] == guard.n == st["used_embeddings"], "within_declared_cap": guard.n <= c["encoder_requests"], "invariant_ok": st["invariant_ok"]}
        report = {"mode": mode, "request_hash": request_hash(), "declared": c, "summary": summary, "verdict_vs_proposed_criteria": verdict, "all_pass": all(verdict.values()), "accounting": acct_rec,
                  "note": "dry mode: deterministic hashing embedder; numbers validate the pipeline only" if mode == "dry" else "live: real embedding model"}
        (out / "rows.json").write_text(json.dumps(rows, indent=1, sort_keys=True)); (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True, default=str)); (out / "guard_log.json").write_text(json.dumps(guard.log, indent=1)); return report
    finally:
        try: raw.c.delete_collection(col)
        except Exception: pass
        if repo.backend == "postgres":
            try: repo.conn.rollback(); repo.conn.execute('DROP SCHEMA IF EXISTS "edumas_m15c_a2q" CASCADE'); repo.conn.commit()
            except Exception: pass


def identity() -> dict:
    """Environment identities the authorization binds (no endpoint is contacted; no secrets)."""
    from edumas.config import Config
    c = Config.load(); head = os.popen(f"git -C {ROOT} rev-parse HEAD").read().strip()
    return {"candidate_commit": os.environ.get("EDUMAS_SOURCE_REVISION") or head, "git_head": head, "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "embed_base_url": c.embed_base_url, "embed_model": c.embed_model, "tokenizer_endpoint_base": c.llm_base_url, "tokenizer_model": c.llm_model,
            "qdrant_url": c.qdrant_url, "postgres_schema": "edumas_m15c_a2q", "postgres_configured": bool(c.postgres_dsn), "python": sys.version.split()[0], "request_hash": request_hash()}


def authorization_template(path: Path):
    path.write_text(json.dumps({"request_hash": request_hash(), "identity": identity(), "approved_by": "", "approved_at": "", "scope": "embedding-only qualification; 109 encoder requests; zero generation; isolated schema/collection", "valid_for_single_run": True}, indent=1, sort_keys=True))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--mode", choices=["dry", "live"]); ap.add_argument("--out"); ap.add_argument("--authorization"); ap.add_argument("--print-request", action="store_true"); ap.add_argument("--print-identity", action="store_true")
    ap.add_argument("--write-authorization-template"); a = ap.parse_args()
    if a.print_request: print(json.dumps({**request(), "request_hash": request_hash()}, indent=1, sort_keys=True)); sys.exit(0)
    if a.print_identity: print(json.dumps(identity(), indent=1, sort_keys=True)); sys.exit(0)
    if a.write_authorization_template: authorization_template(Path(a.write_authorization_template)); print("wrote", a.write_authorization_template); sys.exit(0)
    if a.mode == "live":
        h = request_hash()
        try: auth = json.loads(Path(a.authorization).read_text()) if a.authorization else {}
        except Exception: auth = {}
        ident = identity(); bound = auth.get("identity", {})
        if not (auth.get("request_hash") == h and auth.get("approved_by") and auth.get("approved_at") and os.environ.get("EDUMAS_A2QUAL_APPROVED") == h
                and all(bound.get(k) == ident[k] for k in ("candidate_commit", "script_sha256", "embed_base_url", "embed_model", "qdrant_url", "postgres_schema"))):
            print("REFUSED: live mode requires an authorization JSON (from --write-authorization-template, signed by filling approved_by/approved_at) whose request_hash AND bound identities (candidate commit, script hash, embedding endpoint/model, Qdrant URL, PostgreSQL schema) equal the current environment, and EDUMAS_A2QUAL_APPROVED set to the request hash. Nothing was contacted.", file=sys.stderr); sys.exit(3)
    if not a.mode or not a.out: ap.error("--mode and --out required")
    rep = asyncio.run(run(a.mode, Path(a.out))); print(json.dumps({k: rep[k] for k in ("mode", "summary", "verdict_vs_proposed_criteria", "all_pass", "accounting")}, indent=1, default=str))
