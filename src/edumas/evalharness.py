"""M15-C evaluation execution infrastructure: the five-arm campaign runner for the registered Stage Q / Stage R protocols (Codex M15-A.2). A CLIENT of the sealed API (arm adapter, EDUMAS_ARMS=1) and operator of
the campaign governor: it adds no serving behaviour. Properties:
  * atomic matched-group reservation (one `reserve_group` call per complete five-arm block, all turns, maintenance and retries) - an incomplete block can never start;
  * counterbalanced, pre-committed arm order (balanced Williams-style design over 10 orders, seeded by the committed seed + group id);
  * arm-isolated learner namespaces, pinned configuration lock (candidate, arm digests, limits, batch/input hashes), 120 s turn work / 150 s offer deadlines, hard ceilings;
  * one durable JSON record per OFFER (full response, effective arm, dispatches, tokens, latency, failure, receipts, post-turn maintenance charges) joined one-to-one through the sealed offer ledger;
  * resumable: completed offers are never re-sent, failed/unknown outcomes are retained (never silently replaced), interrupted offers are adopted from the ledger or recorded as unknown;
  * reproducible result tables from (synthetic or independent) grading inputs.
Nothing here reads gold, rubric or holdout data; grading inputs are supplied separately by the independent custodian."""
from __future__ import annotations
import hashlib, json, os, sqlite3, time
from pathlib import Path

ARMS = ("A0", "A1", "A2", "A3", "A4")
MEM_ARMS = ("A2", "A3", "A4")
PER_OFFER = {"generation_starts": 8, "tokens": 12000, "encoder_requests_mem_arms": 5, "encoder_input_tokens_cap": 2048, "turn_deadline_s": 120.0, "offer_deadline_s": 150.0, "max_output_tokens": 1536, "memory_context_tokens": 600}
STARTUP_ENCODER_PROBES_Q = 6


def sha(o) -> str: return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
def file_sha(p) -> str: return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------ plan
def arm_orders() -> list[list[str]]:
    """10 pre-defined orders: the 5 cyclic rotations and their reversals (each arm occupies every position equally often over a full cycle of 10; first-order carry-over is balanced for the reversed pairs)."""
    rot = [list(ARMS[i:] + ARMS[:i]) for i in range(5)]; return rot + [list(reversed(r)) for r in rot]


def order_for(seed: str, group_id: str, idx: int) -> list[str]:
    """Committed arm order: group index walks the 10 orders in a seed-permuted sequence, so any 10 consecutive groups are fully balanced (Stage Q = exactly one cycle)."""
    perm = sorted(range(10), key=lambda i: hashlib.sha256(f"{seed}:{i}".encode()).hexdigest()); cycle, pos = divmod(idx, 10)
    perm = perm if cycle == 0 else sorted(range(10), key=lambda i: hashlib.sha256(f"{seed}:{cycle}:{i}".encode()).hexdigest())
    return arm_orders()[perm[pos]]


def stage_ceilings(offers_by_arm: dict, startup_probes: int = 0) -> dict:
    n = sum(offers_by_arm.values()); nm = sum(offers_by_arm.get(a, 0) for a in MEM_ARMS)
    enc = PER_OFFER["encoder_requests_mem_arms"] * nm + startup_probes
    return {"offered_turns": n, "generation_starts": PER_OFFER["generation_starts"] * n, "generation_tokens": PER_OFFER["tokens"] * n, "encoder_requests": enc, "encoder_input_tokens": enc * PER_OFFER["encoder_input_tokens_cap"], "joint_in_flight": 2}


def load_batch(path) -> dict: return json.loads(Path(path).read_text())


def plan(batch: dict, inputs: dict, stage: str) -> dict:
    ids = batch["stage_Q_group_ids"] if stage == "Q" else batch["stage_R_group_ids"]; by = {g["id"]: g for g in inputs["groups"]}
    missing = [i for i in ids if i not in by]
    if missing: raise ValueError(f"inputs lack registered groups: {missing[:5]}")
    groups = [by[i] for i in ids]; per_arm = {a: sum(len(g["turns"]) for g in groups) for a in ARMS}
    return {"stage": stage, "groups": groups, "offers": sum(per_arm.values()), "ceilings": stage_ceilings(per_arm, STARTUP_ENCODER_PROBES_Q if stage == "Q" else 0)}


# ------------------------------------------------------------------------------------------------ durable state
class State:
    """Runner state in SQLite (separate from the application database). Records are append-only per offer; a terminal offer is never overwritten."""
    TERMINAL = ("done", "failed", "interrupted_unknown", "budget_refused", "client_timeout", "adopted")
    def __init__(self, path):
        self.c = sqlite3.connect(str(path), isolation_level=None, timeout=30); self.c.execute("PRAGMA journal_mode=WAL")
        self.c.executescript("""CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
          CREATE TABLE IF NOT EXISTS groups(group_id TEXT PRIMARY KEY, idx INTEGER, kind TEXT, stratum TEXT, order_json TEXT, status TEXT, resv_json TEXT, note TEXT);
          CREATE TABLE IF NOT EXISTS offers(offer_key TEXT PRIMARY KEY, group_id TEXT, arm TEXT, turn INTEGER, status TEXT, record_json TEXT, started_at REAL, finished_at REAL);""")
    def meta(self, k, default=None):
        r = self.c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone(); return json.loads(r[0]) if r else default
    def set_meta(self, k, v): self.c.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
    def group(self, gid):
        r = self.c.execute("SELECT group_id,idx,kind,stratum,order_json,status,resv_json,note FROM groups WHERE group_id=?", (gid,)).fetchone()
        return dict(zip(("group_id", "idx", "kind", "stratum", "order", "status", "resv", "note"), r[:4] + (json.loads(r[4]), r[5], json.loads(r[6] or "null"), r[7]))) if r else None
    def put_group(self, gid, idx, kind, stratum, order, status, resv=None, note=""):
        self.c.execute("INSERT INTO groups VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(group_id) DO UPDATE SET status=excluded.status, resv_json=COALESCE(excluded.resv_json, resv_json), note=excluded.note", (gid, idx, kind, stratum, json.dumps(order), status, json.dumps(resv) if resv is not None else None, note))
    def offer(self, key):
        r = self.c.execute("SELECT status, record_json FROM offers WHERE offer_key=?", (key,)).fetchone(); return {"status": r[0], "record": json.loads(r[1]) if r[1] else None} if r else None
    def begin_offer(self, key, gid, arm, turn):
        self.c.execute("INSERT INTO offers VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(offer_key) DO NOTHING", (key, gid, arm, turn, "dispatching", None, time.time(), None))
    def finish_offer(self, key, status, record):
        cur = self.c.execute("SELECT status FROM offers WHERE offer_key=?", (key,)).fetchone()
        if cur and cur[0] in self.TERMINAL: raise RuntimeError(f"offer {key} already terminal ({cur[0]}): outcomes are never replaced")
        self.c.execute("UPDATE offers SET status=?, record_json=?, finished_at=? WHERE offer_key=?", (status, json.dumps(record, sort_keys=True), time.time(), key))
    def all_records(self) -> list[dict]:
        return [json.loads(r[0]) for r in self.c.execute("SELECT record_json FROM offers WHERE record_json IS NOT NULL ORDER BY group_id, arm, turn")]
    def counts(self) -> dict:
        return dict(self.c.execute("SELECT status, COUNT(*) FROM offers GROUP BY status").fetchall())


# ------------------------------------------------------------------------------------------------ capture (independent transport evidence)
class FileCapture:
    """Reads the independent provider relay's append-only JSONL ({"kind":"gen"|"enc","tokens":n,"t":ts,"purpose":..}). Offers are attributed by index window (offers are sequential)."""
    def __init__(self, path): self.path = Path(path)
    def mark(self) -> int: return sum(1 for _ in open(self.path)) if self.path.exists() else 0
    def since(self, mark: int) -> list[dict]:
        if not self.path.exists(): return []
        return [json.loads(l) for i, l in enumerate(open(self.path)) if i >= mark and l.strip()]


# ------------------------------------------------------------------------------------------------ runner
class StopCampaign(Exception):
    def __init__(self, reason): super().__init__(reason); self.reason = reason


class Runner:
    def __init__(self, *, api: str, gov, repo, campaign: str, lease: str, state: State, out: Path, capture: FileCapture, lock: dict, key: str, seed: str, ticket_ttl_s: float = 6 * 3600.0,
                 offer_deadline_s: float = PER_OFFER["offer_deadline_s"], protected_refs: dict | None = None, stop_after_offers: int | None = None, httpx_client=None, release_on_stop: bool = True):
        import httpx
        self.api, self.gov, self.repo, self.campaign, self.lease, self.state, self.out, self.capture, self.lock, self.key, self.seed = api.rstrip("/"), gov, repo, campaign, lease, state, Path(out), capture, lock, key, seed
        self.ttl, self.deadline, self.protected, self.stop_after, self.sent, self.release_on_stop = ticket_ttl_s, offer_deadline_s, protected_refs or {}, stop_after_offers, 0, release_on_stop
        self.c = httpx_client or httpx.Client(base_url=self.api, timeout=offer_deadline_s); self.H = {"Authorization": "Bearer " + key}; self.out.mkdir(parents=True, exist_ok=True)
        self.lock_sha = sha(lock); self.stop_reason: str | None = None; self.order_fn = order_for

    # -- helpers
    def ns(self, stage, gid, arm): return f"{stage}-{gid}-{arm}"
    def pre_group(self, prev_group) -> None: return None
    def cell_query(self, arm) -> str: return f"arm={arm}"      # hook: matched-cell runners map a cell id to (arm, controls)
    def okey(self, stage, gid, arm, turn): return f"{stage}:{gid}:{arm}:t{turn}"

    def verify_lock(self):
        h = self.c.get("/health").json(); want = self.lock["candidate_revision"]
        if h.get("source_revision") != want: raise StopCampaign(f"identity_mismatch: server {h.get('source_revision')} != locked {want}")
        prior = self.state.meta("lock_sha")
        if prior is None: self.state.set_meta("lock_sha", self.lock_sha); self.state.set_meta("lock", self.lock)
        elif prior != self.lock_sha: raise StopCampaign("config_lock_changed_since_campaign_start: a changed configuration is a separate cohort, never resumed")

    def session(self, ns: str, label: str) -> str:
        r = self.c.post("/v1/sessions", json={"learner_id": ns, "idempotency_key": f"{ns}:{label}"}, headers=self.H)
        if r.status_code != 200: raise StopCampaign(f"loss_of_isolation_or_auth: session create {r.status_code} {r.text[:80]}")
        return r.json()["session_id"]

    def _arm_spec(self, a): return {"attempts": PER_OFFER["generation_starts"], "tokens": PER_OFFER["tokens"], "embeddings": PER_OFFER["encoder_requests_mem_arms"] if a in MEM_ARMS else 0}

    def reserve_block(self, stage, group, order) -> dict:
        arms = {f"{a}.t{t}": self._arm_spec(a) for a in order for t, _ in enumerate(group["turns"], 1)}
        from .admission import AdmissionError
        try: ids = self.gov.reserve_group(self.campaign, self.lease, f"{stage}:{group['id']}", arms, ttl_s=self.ttl)
        except AdmissionError as e: raise StopCampaign(f"cannot_reserve_complete_block: {e.reason}") from e
        return ids

    def ensure_reservations(self, stage, group, order, ids) -> dict:
        """Resume after a stop that released (or whose TTL expired) the unused reservations: the REMAINING offers of a started block are re-reserved atomically (one group); offers with a live reservation or a terminal outcome are untouched."""
        need = {}
        for a in order:
            for t in range(1, len(group["turns"]) + 1):
                s = self.state.offer(self.okey(stage, group["id"], a, t))
                if s and s["status"] in State.TERMINAL: continue
                rv = self.gov.reservation(ids.get(f"{a}.t{t}", "")) or {}
                if rv.get("status") not in ("reserved", "active"): need[f"{a}.t{t}"] = self._arm_spec(a)
        if not need: return ids
        from .admission import AdmissionError
        n = int(self.state.meta(f"rereserve:{group['id']}", 0)) + 1
        try: new = self.gov.reserve_group(self.campaign, self.lease, f"{stage}:{group['id']}:r{n}", need, ttl_s=self.ttl)
        except AdmissionError as e: raise StopCampaign(f"cannot_reserve_remaining_offers: {e.reason}") from e
        self.state.set_meta(f"rereserve:{group['id']}", n); return {**ids, **new}

    def close_out(self, stage, release: bool = True) -> dict:
        """Explicit stop-time settlement: every reservation of a started block whose offer never ran is settled as released_undispatched (consumed and committed resources stay separate in the report). With release=False the open
        commitments are reported together with their expiry bound; the governor's reaper (`gov.reap()`) releases them after the TTL even if this process never gets here (crash)."""
        released, kept = [], []
        for (gid,) in self.state.c.execute("SELECT group_id FROM groups WHERE resv_json IS NOT NULL").fetchall():
            g = self.state.group(gid)
            for name, rid in (g["resv"] or {}).items():
                arm, _, t = name.rpartition(".t"); s = self.state.offer(self.okey(stage, gid, arm, int(t)))
                if s and s["status"] in State.TERMINAL: continue
                rv = self.gov.reservation(rid) or {}
                if rv.get("status") == "reserved":
                    if release: self.gov.settle(rid, 0, 0, False, "cancelled"); released.append(rid)
                    else: kept.append({"resv_id": rid, "expires_at": rv.get("expires_at")})
        st = self.gov.status(self.campaign)
        return {"released_unused": len(released), "kept_open": len(kept), "latest_expiry": max([k["expires_at"] for k in kept], default=None), "ttl_s": self.ttl, "consumed": {"attempts": st["used_attempts"], "tokens": st["used_tokens"], "embeddings": st["used_embeddings"]},
                "still_reserved": {"attempts": st["reserved_attempts"], "tokens": st["reserved_tokens"], "embeddings": st["reserved_embeddings"]}, "invariant_ok": st["invariant_ok"]}

    # -- one offer
    def offer(self, stage, group, arm, turn_i, resv_id) -> dict:
        from . import offers as O
        key = self.okey(stage, group["id"], arm, turn_i); turn = group["turns"][turn_i - 1]; ns = self.ns(stage, group["id"], arm)
        st = self.state.offer(key)
        if st and st["status"] in State.TERMINAL: return st["record"]
        if st and st["status"] == "dispatching": return self.adopt(stage, group, arm, turn_i, key, resv_id)      # interrupted before this run: never blindly re-sent
        sid = self.session(ns, turn.get("session", "s1")); self.state.begin_offer(key, group["id"], arm, turn_i)      # 'dispatching' is recorded only once the request is really about to leave
        body = {k: v for k, v in turn.items() if k in ("text", "intent", "constraint", "student_attempt", "output_format", "history", "edu")}
        mark = self.capture.mark(); t0 = time.time(); err = None; r = None
        try: r = self.c.post(f"/v1/sessions/{sid}/turns?{self.cell_query(arm)}&resv_id={resv_id}&lease_id={self.lease}", json={**body, "idempotency_key": key}, headers=self.H, timeout=self.deadline)
        except Exception as e: err = f"{type(e).__name__}"
        latency = time.time() - t0; self.sent += 1
        if err is not None: self.settle_wait(resv_id)
        return self.finalize(stage, group, arm, turn_i, key, sid, ns, r, err, latency, mark, resv_id)

    def settle_wait(self, resv_id, patience_s=30.0):
        t = time.time()
        while time.time() - t < patience_s:
            rv = self.gov.reservation(resv_id)
            if rv and rv["status"] not in ("reserved", "active"): return rv
            time.sleep(0.25)
        self.gov.settle(resv_id, 0, 0, True, "interrupted"); return self.gov.reservation(resv_id)      # conservative: journal-authoritative charge, never released as free

    def adopt(self, stage, group, arm, turn_i, key, resv_id):
        """The previous runner process died while this offer was in flight: recover the outcome from the offer ledger if the server finished it, else record it as an unknown outcome (charged by the journal)."""
        from . import offers as O
        j = O.export_join(self.repo, self.gov, key); first = j.get("first")
        if first and first.get("run_id") and j.get("run") and j["run"]["status"] not in ("running", None): status = "adopted"; r = None; self.settle_wait(resv_id, 5.0)
        else: status = "interrupted_unknown"; self.settle_wait(resv_id, 5.0)
        return self.finalize(stage, group, arm, turn_i, key, first["session_id"] if first else None, self.ns(stage, group["id"], arm), None, None, None, self.capture.mark(), resv_id, forced_status=status, adopted=True)

    def finalize(self, stage, group, arm, turn_i, key, sid, ns, r, err, latency, mark, resv_id, forced_status=None, adopted=False) -> dict:
        from . import offers as O
        j = O.export_join(self.repo, self.gov, key); problems = O.verify_join(j) if j.get("first") else ["no_offer_binding"]
        cap = self.capture.since(mark) if not adopted else []; rv = self.gov.reservation(resv_id) or {}
        resp = (j.get("run") or {}).get("response") or {}; usage = {}
        if r is not None and r.status_code == 200:
            try: usage = r.json().get("usage", {})
            except Exception: usage = {}
        gen_j = [x for x in j.get("dispatch_journal", []) if x[0] != "encoder"]; enc_j = [x for x in j.get("dispatch_journal", []) if x[0] == "encoder"]; maint = j.get("maintenance_dispatches", [])
        status = forced_status or ("client_timeout" if err else "done" if (r is not None and r.status_code == 200 and not problems) else "failed")
        rec = {"stage": stage, "group_id": group["id"], "stratum": group.get("stratum"), "arm": arm, "turn": turn_i, "offer_key": key, "namespace": ns, "session_id": sid, "config_lock_sha256": self.lock_sha,
               "input_source": group.get("input_source", "registered"), "request": {k: v for k, v in group["turns"][turn_i - 1].items() if k != "session"},
               "http_status": r.status_code if r is not None else None, "client_error": err, "client_latency_s": round(latency, 4) if latency is not None else None, "response": resp or (r.json() if (r is not None and r.headers.get("content-type", "").startswith("application/json")) else None),
               "effective_arm": (j.get("pre_receipt") or {}).get("arm"), "run_id": (j.get("run") or {}).get("run_id"), "publication_count": len((j.get("publication") or {}).get("assistant_messages", [])),
               "api_usage": usage, "dispatches": {"generation": len(gen_j), "encoder": len(enc_j), "maintenance_encoder": len(maint), "encoder_input_commit_tokens": sum(x[1] for x in enc_j) + sum(x[1] for x in maint), "encoder_input_commit_max_single": max([x[1] for x in enc_j + maint], default=0), "tokens": sum((x[3] if x[3] is not None else x[1]) for x in gen_j),
                                                 "maintenance_dispatches": maint, "journal_sha256": j.get("journal_sha256")},
               "capture": {"generation": sum(1 for c in cap if c["kind"] == "gen" and c.get("phase", "start") == "start"), "encoder": sum(1 for c in cap if c["kind"] == "enc" and c.get("phase", "start") == "start"),
                           "tokens": sum(c.get("tokens", 0) for c in cap if c["kind"] == "gen" and c.get("phase", "end") == "end"),
                           "unknown_starts_at_close": len({c["id"] for c in cap if c.get("phase") == "start" and "id" in c} - {c["id"] for c in cap if c.get("phase") == "end" and "id" in c})} if not adopted else None,
               "reservation": {"resv_id": resv_id, "status": rv.get("status"), "charged_attempts": rv.get("charged_attempts"), "charged_tokens": rv.get("charged_tokens"), "outcome": rv.get("outcome")},
               "receipts": {"pre": (j.get("pre_receipt") or {}).get("sha256"), "terminal": (j.get("terminal_receipt") or {}).get("sha256")}, "join_problems": problems, "offer_ledger": [o["outcome"] for o in j.get("offers", [])],
               "status": status, "adopted_after_interruption": adopted}
        if rec["capture"] is not None:
            jg, je = rec["dispatches"]["generation"], rec["dispatches"]["encoder"] + rec["dispatches"]["maintenance_encoder"]; cg, ce = rec["capture"]["generation"], rec["capture"]["encoder"]
            if cg > jg or ce > je or (status == "done" and (cg != jg or ce != je)):      # traffic the journal does not account for is ALWAYS unexplained; a journalled-but-never-sent row is legitimate only for an offer that did not complete (cancel/timeout window)
                rec["join_problems"] = problems + ["unexplained_traffic_capture_differs_from_journal"]; rec["status"] = "failed" if status == "done" else status
            elif (cg, ce) != (jg, je): rec["unsent_journal_rows"] = {"generation": jg - cg, "encoder": je - ce}      # retained, conservatively charged unknowns
        self.state.finish_offer(key, rec["status"], rec)
        with open(self.out / "offers.jsonl", "a") as f: f.write(json.dumps(rec, sort_keys=True) + "\n")
        self.check_stop(rec, group); return rec

    def check_stop(self, rec, group):
        bad = [p for p in rec["join_problems"] if p in ("unexplained_traffic_capture_differs_from_journal", "effective_arm_differs_from_offer") or p.startswith("publication_count_") or (p == "no_offer_binding" and not rec["adopted_after_interruption"])]      # an offer lost with the dead runner (never observed by the server) is a retained UNKNOWN outcome, not a stop
        if bad: raise StopCampaign("record_ungradeable_or_unexplained_traffic: " + ",".join(bad))
        ref = self.protected.get(f"{group['id']}:{rec['turn']}")
        if ref and rec["request"].get("constraint") == "hint_only" and rec.get("response"):
            from .validators import leaks
            if leaks(rec["response"].get("answer", ""), {"final_answer": ref["final_answer"], "numeric_value": ref.get("numeric_value")}): raise StopCampaign(f"final_answer_disclosure_on_protected_hint: {rec['offer_key']}")

    # -- campaign
    def run(self, stage, groups) -> dict:
        try:
            self.verify_lock()
            if hasattr(self, "wait_idle"): self.wait_idle()      # before the first group as well
            for idx, g in enumerate(groups):
                if idx > 0: self.pre_group(groups[idx - 1])      # M15-D.2 hook: e.g. a blinded matched-group review of the PREVIOUS group must be on record before the next whole group is reserved
                st = self.state.group(g["id"])
                if st and st["status"] == "complete": continue
                order = st["order"] if st else self.order_fn(self.seed, g["id"], idx)
                if not st or not st["resv"]:
                    ids = self.reserve_block(stage, g, order); self.state.put_group(g["id"], idx, g.get("kind", "?"), g.get("stratum", "?"), order, "reserved", ids)
                else:
                    ids = self.ensure_reservations(stage, g, order, st["resv"])
                    if ids is not st["resv"]: self.state.put_group(g["id"], idx, g.get("kind", "?"), g.get("stratum", "?"), order, "reserved", ids)
                self.state.put_group(g["id"], idx, g.get("kind", "?"), g.get("stratum", "?"), order, "running")
                for arm in order:
                    for t in range(1, len(g["turns"]) + 1):
                        if self.stop_after is not None and self.sent >= self.stop_after: raise StopCampaign("interrupted_for_test")
                        self.offer(stage, g, arm, t, ids[f"{arm}.t{t}"])
                recs = [self.state.offer(self.okey(stage, g["id"], a, t)) for a in order for t in range(1, len(g["turns"]) + 1)]
                complete = all(r and r["status"] in State.TERMINAL for r in recs); self.state.put_group(g["id"], idx, g.get("kind", "?"), g.get("stratum", "?"), order, "complete" if complete else "incomplete")
        except StopCampaign as e: self.stop_reason = e.reason
        self.close_out_report = self.close_out(stage, release=self.release_on_stop)
        return self.summary()

    def summary(self) -> dict:
        return {"stop_reason": self.stop_reason, "offer_status_counts": self.state.counts(), "campaign": self.gov.status(self.campaign), "close_out": getattr(self, "close_out_report", None)}


# ------------------------------------------------------------------------------------------------ reconciliation + tables
def reconcile(records: list[dict], campaign_status: dict, capture_all: list[dict], ceilings: dict | None = None) -> dict:
    """Final campaign accounting must equal the per-offer journals INCLUDING maintenance after terminal publication, and the independent capture."""
    gen = sum(r["dispatches"]["generation"] for r in records); enc_t = sum(r["dispatches"]["encoder"] for r in records); enc_m = sum(r["dispatches"]["maintenance_encoder"] for r in records)
    cg = sum(1 for c in capture_all if c["kind"] == "gen" and c.get("phase", "start") == "start"); ce = sum(1 for c in capture_all if c["kind"] == "enc" and c.get("phase", "start") == "start")
    out = {"offers": len(records), "journal_generation": gen, "journal_encoder_in_terminal_receipts": enc_t, "journal_encoder_maintenance_after_terminal": enc_m, "journal_encoder_total": enc_t + enc_m,
           "campaign_used_attempts": campaign_status["used_attempts"], "campaign_used_embeddings": campaign_status["used_embeddings"], "campaign_used_tokens": campaign_status["used_tokens"], "capture_generation": cg, "capture_encoder": ce,
           "campaign_reserved_attempts_open": campaign_status.get("reserved_attempts"), "invariant_ok": campaign_status.get("invariant_ok"), "admission_gate": campaign_status.get("admission_gate")}
    out["encoder_input_commit_total"] = sum(r["dispatches"].get("encoder_input_commit_tokens", 0) for r in records); out["encoder_input_commit_max_single"] = max([r["dispatches"].get("encoder_input_commit_max_single", 0) for r in records], default=0)
    out["campaign_includes_maintenance"] = out["campaign_used_embeddings"] == out["journal_encoder_total"] and (enc_m == 0 or out["campaign_used_embeddings"] > enc_t)
    out["campaign_attempts_equal_journal"] = out["campaign_used_attempts"] >= gen      # settle charges max(journal, counters): never below the journal
    out["capture_equals_journal"] = cg == gen and ce == enc_t + enc_m; out["capture_never_exceeds_journal"] = cg <= gen and ce <= enc_t + enc_m; out["unsent_journal_rows_retained"] = {"generation": gen - cg, "encoder": enc_t + enc_m - ce}
    if ceilings: out["within_ceilings"] = gen <= ceilings["generation_starts"] and out["journal_encoder_total"] <= ceilings["encoder_requests"] and out["campaign_used_tokens"] <= ceilings["generation_tokens"] and out["encoder_input_commit_total"] <= ceilings["encoder_input_tokens"]
    return out
