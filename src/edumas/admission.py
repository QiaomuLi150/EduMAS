"""M13-A resource admission (PostgreSQL/SQLite through Repo; no new infrastructure).

A budget identifier echoed in metadata is NOT enforcement. Enforcement here is transactional state:
  campaign     candidate-bound budget row (attempts / tokens / embeddings ceilings, concurrency, per-turn limits)
  lease        a holder's right to spend, bound to ONE candidate identity (must equal the campaign's and the running build's) with a TTL
  group        an atomic, all-or-nothing, matched reservation across arms (a matched comparison is admitted completely or not at all)
  reservation  one arm's single-turn allowance (attempts <= turn_max_attempts, tokens <= turn_max_tokens; configurable per campaign, NOT hard-coded for production)
  slot         campaign-wide concurrency permit with TTL
Invariant (checked in tests, on SQLite and PostgreSQL): used + reserved <= max for attempts, tokens and embeddings at every commit.
Settlement: completed => charge actual (pessimistic estimate for unknown usage); cancelled/interrupted AFTER any dispatch => charge the pessimistic amount (outcome unknown stays charged);
cancelled/interrupted BEFORE any dispatch => release in full (CANCELLED_BEFORE_DISPATCH). Orphaned reservations are reaped by TTL under the same rule.
"""
from __future__ import annotations
import time, uuid

DDL = [
    """CREATE TABLE IF NOT EXISTS res_campaigns(campaign_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, max_attempts INTEGER NOT NULL, max_tokens INTEGER NOT NULL, max_embeddings INTEGER NOT NULL,
       max_concurrent INTEGER NOT NULL, turn_max_attempts INTEGER NOT NULL, turn_max_tokens INTEGER NOT NULL, used_attempts INTEGER NOT NULL DEFAULT 0, used_tokens INTEGER NOT NULL DEFAULT 0,
       used_embeddings INTEGER NOT NULL DEFAULT 0, reserved_attempts INTEGER NOT NULL DEFAULT 0, reserved_tokens INTEGER NOT NULL DEFAULT 0, reserved_embeddings INTEGER NOT NULL DEFAULT 0, created_at DOUBLE PRECISION)""",
    "CREATE TABLE IF NOT EXISTS res_leases(lease_id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL, candidate_id TEXT NOT NULL, holder TEXT, expires_at DOUBLE PRECISION, status TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS res_groups(group_id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL, lease_id TEXT NOT NULL, created_at DOUBLE PRECISION)",
    """CREATE TABLE IF NOT EXISTS res_reservations(resv_id TEXT PRIMARY KEY, group_id TEXT, campaign_id TEXT NOT NULL, arm TEXT, attempts INTEGER NOT NULL, tokens INTEGER NOT NULL, embeddings INTEGER NOT NULL,
       status TEXT NOT NULL, dispatched INTEGER NOT NULL DEFAULT 0, charged_attempts INTEGER NOT NULL DEFAULT 0, charged_tokens INTEGER NOT NULL DEFAULT 0, outcome TEXT, expires_at DOUBLE PRECISION, created_at DOUBLE PRECISION)""",
    """CREATE TABLE IF NOT EXISTS res_dispatches(dispatch_id TEXT PRIMARY KEY, resv_id TEXT NOT NULL, kind TEXT NOT NULL, est_tokens INTEGER NOT NULL, request_sha256 TEXT, state TEXT NOT NULL,
       actual_tokens INTEGER, created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION)""",
    "CREATE TABLE IF NOT EXISTS res_slots(slot_id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL, resv_id TEXT NOT NULL, expires_at DOUBLE PRECISION)",
]


class AdmissionError(Exception):
    def __init__(self, reason, detail=""): super().__init__(f"{reason}: {detail}" if detail else reason); self.reason = reason


class Overloaded(Exception):
    def __init__(self, reason, retry_after=5.0): super().__init__(reason); self.reason, self.retry_after = reason, retry_after


class Ticket:
    def __init__(self, resv_id, campaign_id, max_calls, max_tokens, max_embeddings=0): self.resv_id, self.campaign_id, self.max_calls, self.max_tokens, self.max_embeddings = resv_id, campaign_id, max_calls, max_tokens, max_embeddings


class Governor:
    def __init__(self, repo, running_candidate: str | None = None, clock=time.time):
        self.repo, self.running_candidate, self.clock = repo, running_candidate, clock
        with repo.tx():
            for d in DDL: repo.x(d)                                             # all CREATE ... IF NOT EXISTS: M13 databases gain the dispatch journal, fresh ones everything
            for v in ("013_admission", "015_dispatch_journal"):
                if not repo.q("SELECT 1 FROM schema_migrations_app WHERE version=?", (v,)): repo.x("INSERT INTO schema_migrations_app VALUES(?, ?)", (v, time.time()))

    def _fu(self): return " FOR UPDATE" if self.repo.backend == "postgres" else ""

    def _campaign(self, cid):
        r = self.repo.q("SELECT campaign_id,candidate_id,max_attempts,max_tokens,max_embeddings,max_concurrent,turn_max_attempts,turn_max_tokens,used_attempts,used_tokens,used_embeddings,reserved_attempts,reserved_tokens,reserved_embeddings "
                        "FROM res_campaigns WHERE campaign_id=?" + self._fu(), (cid,))
        if not r: raise AdmissionError("unknown_campaign", cid)
        return dict(zip(("campaign_id", "candidate_id", "max_attempts", "max_tokens", "max_embeddings", "max_concurrent", "turn_max_attempts", "turn_max_tokens", "used_attempts", "used_tokens", "used_embeddings",
                         "reserved_attempts", "reserved_tokens", "reserved_embeddings"), r[0]))

    def create_campaign(self, campaign_id, candidate_id, max_attempts, max_tokens, max_embeddings=0, max_concurrent=2, turn_max_attempts=4, turn_max_tokens=6000):
        with self.repo.tx():
            self.repo.x("INSERT INTO res_campaigns VALUES(?,?,?,?,?,?,?,?,0,0,0,0,0,0,?)", (campaign_id, candidate_id, max_attempts, max_tokens, max_embeddings, max_concurrent, turn_max_attempts, turn_max_tokens, self.clock()))

    def _require_identity(self):
        if not self.running_candidate: raise AdmissionError("running_candidate_missing", "the running build identity is unknown: admission fails closed")

    def acquire_lease(self, campaign_id, candidate_id, holder, ttl_s=3600.0) -> str:
        self._require_identity()
        with self.repo.tx():
            c = self._campaign(campaign_id)
            if candidate_id != c["candidate_id"]: raise AdmissionError("candidate_mismatch", "lease candidate differs from the campaign's bound candidate")
            if candidate_id != self.running_candidate: raise AdmissionError("candidate_mismatch", "lease candidate differs from the running build")
            lid = "ls_" + uuid.uuid4().hex[:12]; self.repo.x("INSERT INTO res_leases VALUES(?,?,?,?,?,?)", (lid, campaign_id, candidate_id, holder, self.clock() + ttl_s, "active")); return lid

    def _lease(self, lease_id, campaign_id):
        r = self.repo.q("SELECT campaign_id,candidate_id,expires_at,status FROM res_leases WHERE lease_id=?", (lease_id,))
        if not r or r[0][0] != campaign_id: raise AdmissionError("unknown_lease")
        if r[0][3] != "active" or r[0][2] < self.clock(): raise AdmissionError("lease_expired")
        self._require_identity()
        if r[0][1] != self.running_candidate: raise AdmissionError("candidate_mismatch")

    def reserve_group(self, campaign_id, lease_id, group_id, arms: dict, ttl_s=900.0) -> dict:
        """arms = {arm: {"attempts": n, "tokens": n, "embeddings": n}}. Atomic: every arm is reserved or none is. Each arm is capped by the campaign's per-turn limits."""
        with self.repo.tx():
            c = self._campaign(campaign_id); self._lease(lease_id, campaign_id)
            if self.repo.q("SELECT 1 FROM res_groups WHERE group_id=?", (group_id,)): raise AdmissionError("duplicate_group", group_id)
            need = {k: sum(int(a.get(k, 0)) for a in arms.values()) for k in ("attempts", "tokens", "embeddings")}
            for arm, a in arms.items():
                if a.get("attempts", 0) > c["turn_max_attempts"] or a.get("tokens", 0) > c["turn_max_tokens"]: raise AdmissionError("exceeds_turn_limit", arm)
            for k in ("attempts", "tokens", "embeddings"):
                if c[f"used_{k}"] + c[f"reserved_{k}"] + need[k] > c[f"max_{k}"]: raise AdmissionError("budget_exhausted", k)
            now = self.clock(); self.repo.x("INSERT INTO res_groups VALUES(?,?,?,?)", (group_id, campaign_id, lease_id, now)); ids = {}
            for arm, a in arms.items():
                rid = "rv_" + uuid.uuid4().hex[:12]; ids[arm] = rid
                self.repo.x("INSERT INTO res_reservations VALUES(?,?,?,?,?,?,?,?,0,0,0,NULL,?,?)", (rid, group_id, campaign_id, arm, int(a.get("attempts", 0)), int(a.get("tokens", 0)), int(a.get("embeddings", 0)), "reserved", now + ttl_s, now))
            self.repo.x("UPDATE res_campaigns SET reserved_attempts=reserved_attempts+?, reserved_tokens=reserved_tokens+?, reserved_embeddings=reserved_embeddings+? WHERE campaign_id=?", (need["attempts"], need["tokens"], need["embeddings"], campaign_id))
            return ids

    def open_turn(self, resv_id, lease_id, ttl_s=300.0) -> Ticket:
        with self.repo.tx():
            r = self.repo.q("SELECT campaign_id,attempts,tokens,status,embeddings FROM res_reservations WHERE resv_id=?" + self._fu(), (resv_id,))
            if not r: raise AdmissionError("unknown_reservation")
            cid, att, tok, status, emb = r[0]; c = self._campaign(cid); self._lease(lease_id, cid)
            if status != "reserved": raise AdmissionError("reservation_not_available", status)
            now = self.clock(); self.repo.x("DELETE FROM res_slots WHERE campaign_id=? AND expires_at<?", (cid, now))
            if self.repo.q("SELECT COUNT(*) FROM res_slots WHERE campaign_id=?", (cid,))[0][0] >= c["max_concurrent"]: raise Overloaded("campaign_concurrency", 2.0)
            self.repo.x("INSERT INTO res_slots VALUES(?,?,?,?)", ("sl_" + uuid.uuid4().hex[:10], cid, resv_id, now + ttl_s)); self.repo.x("UPDATE res_reservations SET status='active', expires_at=? WHERE resv_id=?", (now + ttl_s, resv_id))
            return Ticket(resv_id, cid, min(att, c["turn_max_attempts"]), min(tok, c["turn_max_tokens"]), emb)

    def check_reservation(self, resv_id, lease_id) -> dict:
        """M14-C: validate (without opening) that a reservation may be bound to a durable workflow: it exists, is still 'reserved', and its campaign lease is live for the running build."""
        with self.repo.tx():
            r = self.repo.q("SELECT campaign_id,attempts,tokens,embeddings,status FROM res_reservations WHERE resv_id=?" + self._fu(), (resv_id,))
            if not r: raise AdmissionError("unknown_reservation")
            cid, att, tok, emb, status = r[0]; c = self._campaign(cid); self._lease(lease_id, cid)
            if status != "reserved": raise AdmissionError("reservation_not_available", status)
            return {"campaign_id": cid, "attempts": min(att, c["turn_max_attempts"]), "tokens": min(tok, c["turn_max_tokens"]), "embeddings": emb}

    def reservation(self, resv_id) -> dict | None:
        r = self.repo.q("SELECT campaign_id,status,dispatched,charged_attempts,charged_tokens,outcome,expires_at FROM res_reservations WHERE resv_id=?", (resv_id,))
        if not r: return None
        return dict(zip(("campaign_id", "status", "dispatched", "charged_attempts", "charged_tokens", "outcome", "expires_at"), r[0]))

    def extend(self, resv_id, ttl_s=300.0) -> bool:
        """Heartbeat for a long-running (durable) ticket: only an ACTIVE, unexpired reservation can be extended. A reaped, settled or expired ticket is never revived."""
        with self.repo.tx():
            now = self.clock()
            r = self.repo.q("SELECT status,expires_at FROM res_reservations WHERE resv_id=?" + self._fu(), (resv_id,))
            if not r or r[0][0] != "active" or (r[0][1] is not None and r[0][1] < now): return False
            self.repo.x("UPDATE res_reservations SET expires_at=? WHERE resv_id=?", (now + ttl_s, resv_id)); self.repo.x("UPDATE res_slots SET expires_at=? WHERE resv_id=?", (now + ttl_s, resv_id)); return True

    def assert_active(self, resv_id):
        """A ticket may dispatch only while its reservation is 'active' and unexpired. Settled, reaped or expired tickets refuse (AdmissionError: ticket_not_active)."""
        r = self.repo.q("SELECT status,expires_at FROM res_reservations WHERE resv_id=?" + self._fu(), (resv_id,))
        if not r or r[0][0] != "active" or (r[0][1] is not None and r[0][1] < self.clock()): raise AdmissionError("ticket_not_active", (r[0][0] if r else "unknown"))

    def mark_dispatched(self, resv_id, att=None):
        """DURABLE pre-dispatch record (one row per provider request, generation or encoder), committed BEFORE the request leaves. Raising here aborts the dispatch (fail closed)."""
        att = att if isinstance(att, dict) else {}; did = "dp_" + uuid.uuid4().hex[:14]; now = self.clock()
        kind = "encoder" if att.get("kind") == "encoder" else "generation"; est = int(att.get("reserved") or 0)
        with self.repo.tx():
            self.assert_active(resv_id)      # atomic with the journal write: the same transaction that records the dispatch proves the ticket is still live
            self.repo.x("INSERT INTO res_dispatches VALUES(?,?,?,?,?,?,?,?,?)", (did, resv_id, kind, est, ((att.get("outbound") or {}).get("request_sha256")), "dispatched", None, now, now))
            self.repo.x("UPDATE res_reservations SET dispatched=1 WHERE resv_id=?", (resv_id,))
        att["_dispatch_id"] = did; return did

    def record_result(self, att, usage):
        """Provider-reported usage for a journalled dispatch. Never clips: the reported figure replaces the estimate even when it exceeds it (an overrun is surfaced by settle/status)."""
        did = (att or {}).get("_dispatch_id")
        if not did: return
        u = usage or {}      # M15-MEM: encoder usage is RECORDED (prompt_tokens), so the pre-dispatch commitment can be reconciled against what the server reports
        tok = (u.get("prompt_tokens") if u.get("prompt_tokens") is not None else u.get("total_tokens")) if (att or {}).get("kind") == "encoder" else u.get("total_tokens")
        with self.repo.tx(): self.repo.x("UPDATE res_dispatches SET state='returned', actual_tokens=?, updated_at=? WHERE dispatch_id=?", (int(tok) if tok is not None else None, self.clock(), did))

    def encoder_reconcile(self, resv_id=None) -> dict:
        """M15-MEM: per encoder dispatch, pre-dispatch commitment (est_tokens) vs server-reported prompt tokens. Unknown outcomes (no result) stay charged at the
        commitment; a returned dispatch with no reported usage is 'unreported' (not assumed to match). exact_match is meaningful only for exact_pinned commitments."""
        sql = "SELECT dispatch_id,est_tokens,state,actual_tokens FROM res_dispatches WHERE kind='encoder'" + (" AND resv_id=?" if resv_id else "")
        rows = self.repo.q(sql, (resv_id,) if resv_id else ())
        out = {"dispatches": len(rows), "returned": 0, "matched": 0, "mismatched": [], "unreported": 0, "unknown_outcomes": 0, "committed": 0, "reported": 0, "unknown_committed": 0}
        for did, est, st, act in rows:
            out["committed"] += int(est or 0)
            if st == "dispatched": out["unknown_outcomes"] += 1; out["unknown_committed"] += int(est or 0); continue
            out["returned"] += 1
            if act is None: out["unreported"] += 1; continue
            out["reported"] += int(act)
            if int(act) == int(est or 0): out["matched"] += 1
            else: out["mismatched"].append({"dispatch_id": did, "committed": est, "reported": act})
        return out

    def journal(self, resv_id) -> dict:
        rows = self.repo.q("SELECT kind,est_tokens,state,actual_tokens FROM res_dispatches WHERE resv_id=?", (resv_id,))
        gen = [r for r in rows if r[0] != "encoder"]; enc = [r for r in rows if r[0] == "encoder"]
        return {"generation": len(gen), "encoder": len(enc), "tokens": sum((r[3] if r[3] is not None else r[1]) for r in gen), "unknown_estimate": any(r[3] is None and r[1] == 0 for r in gen),
                "unknown_outcomes": sum(1 for r in rows if r[2] == "dispatched")}

    def settle(self, resv_id, attempts: int, tokens: int, dispatched: bool, outcome: str, embeddings: int = 0):
        """outcome: completed | cancelled | interrupted | failed. The DISPATCH JOURNAL is authoritative: every journalled request is charged (unknown outcomes at their pre-dispatch estimate,
        completed ones at provider-reported usage, never clipped to the ticket); caller counters can only raise the charge. A turn with NO dispatch released in full (CANCELLED_BEFORE_DISPATCH).
        An overrun (charge above the reservation) is recorded in the outcome and surfaced by status(): it is never hidden."""
        with self.repo.tx():
            r = self.repo.q("SELECT campaign_id,attempts,tokens,embeddings,status,dispatched FROM res_reservations WHERE resv_id=?" + self._fu(), (resv_id,))
            if not r: raise AdmissionError("unknown_reservation")
            cid, ra, rt, re_, status, flag = r[0]
            if status in ("settled", "released_undispatched", "interrupted_charged"): return status      # idempotent
            self._campaign(cid); j = self.journal(resv_id)
            ca = max(int(attempts), j["generation"], 1 if (flag and not j["encoder"] and not j["generation"]) else 0); ce = max(int(embeddings), j["encoder"]); ct = max(int(tokens), j["tokens"])
            if j["unknown_estimate"] or (flag and not j["generation"] and ca): ct = max(ct, rt)      # a dispatch whose size was never recorded keeps the WHOLE turn allowance charged
            undispatched = ca == 0 and ce == 0 and not dispatched and not flag and outcome in ("cancelled", "interrupted", "failed")
            if undispatched: ca, ct, ce, final = 0, 0, 0, "released_undispatched"
            else: final = "settled" if outcome == "completed" else "interrupted_charged"
            over = [n for n, c, lim in (("attempts", ca, ra), ("tokens", ct, rt), ("encoders", ce, re_)) if c > lim]
            self.repo.x("UPDATE res_reservations SET status=?, charged_attempts=?, charged_tokens=?, outcome=? WHERE resv_id=?", (final, ca, ct, outcome + (";overrun=" + ",".join(over) if over else ""), resv_id))
            self.repo.x("UPDATE res_campaigns SET reserved_attempts=reserved_attempts-?, reserved_tokens=reserved_tokens-?, reserved_embeddings=reserved_embeddings-?, used_attempts=used_attempts+?, used_tokens=used_tokens+?, used_embeddings=used_embeddings+? WHERE campaign_id=?", (ra, rt, re_, ca, ct, ce, cid))
            self.repo.x("DELETE FROM res_slots WHERE resv_id=?", (resv_id,)); return final

    def reap(self) -> dict:
        """Orphaned reservations (worker/process died): active past TTL => interrupted (charged if dispatched, released if not); un-opened 'reserved' past TTL => released."""
        now = self.clock(); out = {"released": 0, "charged": 0}
        for rid, status, disp, rt, re_ in self.repo.q("SELECT resv_id,status,dispatched,tokens,embeddings FROM res_reservations WHERE status IN ('reserved','active') AND expires_at<?", (now,)):
            s = self.settle(rid, 0, 0, bool(disp), "interrupted", 0)      # charges come from the DISPATCH JOURNAL (every observed dispatch, unknown outcomes at their pre-dispatch estimate)
            out["charged" if s == "interrupted_charged" else "released"] += 1
        return out

    _claims: dict = {}
    _claim_lock = __import__("threading").Lock()

    def claim_process(self, campaign_id, directory=None) -> bool:
        """Single-process guard for the hard campaign-wide bound on model calls in flight (the generation semaphore is per process). First process to claim holds a non-blocking
        flock for its lifetime; any other process on the host is refused. Global (multi-host) enforcement is NOT available: campaigns must run on one host, one serving process."""
        import fcntl, os, pathlib
        with Governor._claim_lock:      # M15-C.1: check-and-claim is atomic within the process (two first requests racing on separate file descriptions refused EACH OTHER's flock and 503'd a legitimate same-process offer)
            if campaign_id in Governor._claims: return True
            d = pathlib.Path(directory or os.environ.get("EDUMAS_CAMPAIGN_LOCK_DIR") or (pathlib.Path(__file__).resolve().parents[2] / "data")); d.mkdir(parents=True, exist_ok=True)
            f = open(d / f"campaign_{campaign_id}.lock", "w")
            try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError: f.close(); return False
            Governor._claims[campaign_id] = f; return True

    def status(self, campaign_id) -> dict:
        c = self._campaign(campaign_id); ov = self.repo.q("SELECT COALESCE(SUM(CASE WHEN charged_tokens>tokens THEN charged_tokens-tokens ELSE 0 END),0), COALESCE(SUM(CASE WHEN charged_attempts>attempts THEN charged_attempts-attempts ELSE 0 END),0) FROM res_reservations WHERE campaign_id=?", (campaign_id,))[0]
        c["overrun"] = {"tokens": ov[0], "attempts": ov[1]}; c["active_slots"] = self.repo.q("SELECT COUNT(*) FROM res_slots WHERE campaign_id=? AND expires_at>=?", (campaign_id, self.clock()))[0][0]
        c["admission_gate"] = "PASS" if not (ov[0] or ov[1]) else "FAIL_OVERRUN"      # a provider-reported overrun fails the gate explicitly
        c["invariant_ok"] = all(c[f"used_{k}"] + c[f"reserved_{k}"] <= c[f"max_{k}"] and c[f"reserved_{k}"] >= 0 for k in ("attempts", "tokens", "embeddings")); return c
