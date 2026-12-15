"""Durable educational turns (M23). THE CONTRACT.

  Accepted-input boundary. When an authenticated learner message is accepted for a durable workflow, the educational transition is committed as an IDEMPOTENT KEYED SEQUENCE under the run id
  (no single transaction is possible across the existing stores, and none is needed because every step is keyed):
      1 turn event (mem_events, keyed by run id + content hash)   2 observations / profile rows (UNIQUE(learner, idem_key))   3 strategy row, status 'planned'   4 edu_accept row = the COMMIT POINT
  A crash before 4 leaves learner evidence that was genuinely received (never lost, never duplicated: resubmitting with the same idempotency key replays steps 1-4 as no-ops) and no workflow.
  Generation is a SEPARATE, recoverable step: at-least-once (a recovered epoch may call the model again; the repeat is counted), never exactly-once inference or billing.
  Publication boundary. In the SAME transaction that publishes the reply (and after the lease fence) the evidence the plan depended on is re-read: if the turn's own source event, its observations or the evidence
  the plan cited were erased, corrected or superseded in the meantime, the publication is REJECTED (StaleEduState, nothing published, nothing delivered) and the worker replans from current state and regenerates.
  If the turn itself was erased the workflow ends 'failed: source_erased' with no provider call and no content. On success the same transaction flips the strategy to 'delivered'.
  Learner-state version (M26). Citing evidence is not enough: a preference or correction ADDED after acceptance is cited by nothing, and was silently ignored. The plan therefore records a digest of the
  learner's rows taken before it read them; a different digest at load time forces a replan, and at publication time rejects the reply as stale.
  Boundary of erasure: logical (rows tombstoned, text columns cleared, request payloads replaced by an erased marker); vectors leave through the existing outbox; physical storage erasure is not claimed."""
from __future__ import annotations
import hashlib, json, time

DDL = ["CREATE TABLE IF NOT EXISTS edu_accept(run_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, session_id TEXT NOT NULL, event_id TEXT, state_digest TEXT, evidence_json TEXT, payload_json TEXT, "
       "status TEXT NOT NULL, replans INTEGER DEFAULT 0, created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION)"]
COLS = "run_id, learner_id, session_id, event_id, state_digest, evidence_json, payload_json, status, replans, created_at, updated_at"
KEYS = [c.strip() for c in COLS.split(",")]


class StaleEduState(Exception):
    """The evidence a generated reply depended on changed before publication; the reply must not be published."""


class EduErased(Exception):
    """The turn (or the evidence it consisted of) was erased; nothing may be generated or published for it."""


class AcceptStore:
    def __init__(self, repo):
        self.r = repo
        with self.r.tx():
            for d in DDL: self.r.x(d)

    def get(self, run_id: str) -> dict | None:
        rows = self.r.q(f"SELECT {COLS} FROM edu_accept WHERE run_id=?", (run_id,))
        if not rows: return None
        d = dict(zip(KEYS, rows[0])); d["payload"] = json.loads(d.pop("payload_json")) if d.get("payload_json") else None; d["evidence"] = json.loads(d.pop("evidence_json") or "[]"); return d

    def put(self, run_id, learner_id, session_id, event_id, digest, evidence, payload) -> dict:
        """Idempotent: the first writer wins; a replay returns the stored row unchanged (the plan a recovered epoch uses is the plan that was accepted)."""
        with self.r.tx():
            if not self.r.q("SELECT 1 FROM edu_accept WHERE run_id=?", (run_id,)):
                now = time.time()
                self.r.x(f"INSERT INTO edu_accept({COLS}) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (run_id, learner_id, session_id, event_id, digest, json.dumps(evidence), json.dumps(payload, default=str), "accepted", 0, now, now))
        return self.get(run_id)

    def replan(self, run_id, digest, evidence, payload) -> None:
        with self.r.tx():
            self.r.x("UPDATE edu_accept SET state_digest=?, evidence_json=?, payload_json=?, replans=replans+1, updated_at=? WHERE run_id=? AND status='accepted'", (digest, json.dumps(evidence), json.dumps(payload, default=str), time.time(), run_id))


def evidence_status(repo, learner_id: str, ids: list[str]) -> dict:
    """Current status of observation / profile / strategy rows (and 'missing' for anything not found)."""
    out = {}
    for i in ids:
        row = repo.q("SELECT status FROM edu_observations WHERE obs_id=? AND learner_id=?", (i, learner_id))
        if not row: row = repo.q("SELECT status FROM edu_profile_obs WHERE obs_id=? AND learner_id=?", (i, learner_id))
        out[i] = row[0][0] if row else "missing"
    return out


def learner_version(repo, learner_id: str, run_id: str | None = None) -> str:
    """Content-free digest of every learner row that can change this run's plan: observations and profile rows (id and status). A turn-scoped row of ANOTHER run never applies, so it does not count."""
    from .learner_state import table_exists
    h = hashlib.sha256()
    if table_exists(repo, "edu_observations"):
        for oid, status in repo.q("SELECT obs_id, status FROM edu_observations WHERE learner_id=? ORDER BY obs_id", (learner_id,)): h.update(f"o|{oid}|{status}\n".encode())
    if table_exists(repo, "edu_profile_obs"):
        for oid, status, scope, rid in repo.q("SELECT obs_id, status, scope, run_id FROM edu_profile_obs WHERE learner_id=? ORDER BY obs_id", (learner_id,)):
            if scope == "turn" and rid != run_id: continue
            h.update(f"p|{oid}|{status}\n".encode())
    return h.hexdigest()[:16]


def publish_check(repo, run_id: str, learner_id: str, in_tx: bool = True) -> dict:
    """Run INSIDE the publication transaction. Raises EduErased if the turn itself is gone, StaleEduState if cited evidence is no longer active. On success flips strategy -> delivered and accept -> published."""
    row = repo.q("SELECT event_id, status, evidence_json, payload_json FROM edu_accept WHERE run_id=? AND learner_id=?", (run_id, learner_id))
    if not row: raise EduErased("no accepted educational turn for this run")
    ev, status, evj, payload = row[0]
    if status == "erased" or (ev and not repo.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (ev, learner_id))): raise EduErased("source event erased")
    bad = {k: v for k, v in evidence_status(repo, learner_id, json.loads(evj or "[]")).items() if v != "active"}
    if bad: raise StaleEduState(json.dumps(bad, sort_keys=True))
    planned = ((json.loads(payload) if payload else {}).get("edu") or {}).get("learner_version")      # rows accepted before M26 carry none
    if planned and planned != learner_version(repo, learner_id, run_id): raise StaleEduState('{"learner_state": "changed"}')
    repo.x("UPDATE edu_strategy SET status='delivered' WHERE learner_id=? AND run_id=? AND status='planned'", (learner_id, run_id))
    repo.x("UPDATE edu_accept SET status='published', updated_at=? WHERE run_id=? AND status='accepted'", (time.time(), run_id))
    return {"run_id": run_id, "published": True}


PUBLISHABLE = ("completed", "clarification_required", "abstained")


def publication_hook(memory, run_id: str, learner_id: str, fence):
    """What a durable educational turn does inside its publication transaction, in lock order.

    1. Lock the learner's row (`mem_index_owners`, the lock every learner-state write and erasure already takes), 2. run `fence` (worker lease and terminal marker), 3. re-check what the plan read.
    On PostgreSQL (READ COMMITTED) a concurrent writer of this learner has then either committed before the lock was granted, so the check, a new statement, sees it, or waits until this reply has
    committed. Lock order learner -> workflow row is the same as erasure, which updates workflow rows while it holds the learner lock. SQLite already serialises writers (BEGIN IMMEDIATE)."""
    def hook(status):
        if status in PUBLISHABLE: memory.lock_index_owner(learner_id)
        fence(status)
        if status in PUBLISHABLE: publish_check(memory.r, run_id, learner_id)
    return hook


def erase_for_events(repo, learner_id: str, event_ids) -> int:
    """Lifecycle hook (called with the other educational tombstones): the accepted turn payload and the durable request copies of an erased turn are replaced by an erased marker."""
    from .learner_state import table_exists
    n = 0
    if not table_exists(repo, "edu_accept"): return 0
    erased = json.dumps({"erased": True})
    for eid in event_ids:
        for (rid,) in repo.q("SELECT run_id FROM edu_accept WHERE learner_id=? AND event_id=? AND status<>'erased'", (learner_id, eid)):
            repo.x("UPDATE edu_accept SET status='erased', payload_json=NULL, evidence_json='[]', updated_at=? WHERE run_id=?", (time.time(), rid)); n += 1
            if table_exists(repo, "wf_workflows"): repo.x("UPDATE wf_workflows SET request_json=? WHERE run_id=?", (erased, rid))
            if table_exists(repo, "wf_admission"): repo.x("UPDATE wf_admission SET raw_request_json=? WHERE run_id=?", (erased, rid))
    return n


def erase_for_learner(repo, learner_id: str) -> int:
    """Learner erasure: scrub the durable request copies of every accepted turn of the learner (the accept rows themselves are deleted by the caller afterwards)."""
    from .learner_state import table_exists
    if not table_exists(repo, "edu_accept"): return 0
    erased = json.dumps({"erased": True}); n = 0
    for (rid,) in repo.q("SELECT run_id FROM edu_accept WHERE learner_id=?", (learner_id,)):
        if table_exists(repo, "wf_workflows"): repo.x("UPDATE wf_workflows SET request_json=? WHERE run_id=?", (erased, rid))
        if table_exists(repo, "wf_admission"): repo.x("UPDATE wf_admission SET raw_request_json=? WHERE run_id=?", (erased, rid))
        n += 1
    return n
