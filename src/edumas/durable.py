"""M10 durable agent execution on the existing store (PostgreSQL or SQLite via Repo). No new infrastructure.

Contract (proposed interface; no Codex durable-execution design existed to reuse - see docs/M10_DURABLE_EXECUTION.md):
  wf_workflows  one row per durable workflow: status, epoch (monotonic fencing token), owner, lease_until, attempts/max_attempts,
                request, scheduler-state checkpoint, terminal outcome.
  wf_nodes      one row per committed node attempt, written in the SAME transaction as the artifact it describes
                (artifact_id, generation, tool_log) - the dependency-aware checkpoint.
Guarantees:  at-least-once EXECUTION of nodes (a crash can repeat an LLM call; that is counted, never hidden);
             effectively-once LOGICAL state: an artifact/checkpoint/publication is committed only by the current epoch holder,
             inside one transaction that re-reads the epoch (a stale worker is FencedOut and its write rolls back), and publication
             is idempotent (a terminal run is never published twice). NOT exactly-once inference.
"""
from __future__ import annotations
import json, time, uuid
from dataclasses import dataclass
from .contracts import sha

DDL = [
    """CREATE TABLE IF NOT EXISTS wf_workflows(
        wf_id TEXT PRIMARY KEY, run_id TEXT UNIQUE, session_id TEXT, workflow TEXT, policy TEXT, ctx_mode TEXT, request_json TEXT,
        status TEXT, epoch INTEGER, owner TEXT, lease_until DOUBLE PRECISION, attempts INTEGER, max_attempts INTEGER,
        state_json TEXT, outcome_json TEXT, error TEXT, created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION)""",
    """CREATE TABLE IF NOT EXISTS wf_nodes(
        wf_id TEXT, node TEXT, generation INTEGER, artifact_id TEXT, epoch INTEGER, status TEXT, tool_log_json TEXT, ts DOUBLE PRECISION,
        PRIMARY KEY(wf_id, node, generation))""",
    """CREATE TABLE IF NOT EXISTS wf_attempts(
        attempt_id TEXT PRIMARY KEY, wf_id TEXT, epoch INTEGER, node TEXT, generation INTEGER, disposition TEXT, ts DOUBLE PRECISION)""",
]
PROVIDER_DDL = """CREATE TABLE IF NOT EXISTS wf_provider_attempts(
    attempt_id TEXT PRIMARY KEY, wf_id TEXT NOT NULL, epoch INTEGER NOT NULL, node_attempt_id TEXT,
    request_sha256 TEXT NOT NULL, estimated_tokens INTEGER, state TEXT NOT NULL, provider_id TEXT,
    usage_json TEXT, reserved_at DOUBLE PRECISION NOT NULL, invoked_at DOUBLE PRECISION,
    received_at DOUBLE PRECISION, result_committed_at DOUBLE PRECISION, updated_at DOUBLE PRECISION NOT NULL)"""
STATUSES = ("queued", "running", "succeeded", "failed", "dead")   # dead = max_attempts exhausted (terminal failure)


class FencedOut(Exception):
    """The caller no longer holds the workflow lease at its epoch; its transaction is rolled back and nothing is published."""


@dataclass
class Lease:
    wf_id: str
    epoch: int
    owner: str
    run_id: str


class Durable:
    def __init__(self, repo, lease_s: float = 15.0, max_attempts: int = 3, clock=None):
        self.repo, self.lease_s, self.max_attempts = repo, lease_s, max_attempts
        self.clock = clock
        self.migrate()

    def migrate(self):
        r = self.repo
        with r.tx():
            if not r.q("SELECT 1 FROM schema_migrations_app WHERE version='010_durable'"):
                for d in DDL: r.x(d)
                r.x("INSERT INTO schema_migrations_app VALUES('010_durable', ?)", (time.time(),))
            if not r.q("SELECT 1 FROM schema_migrations_app WHERE version='013_provider_intents'"):
                r.x(PROVIDER_DDL)
                r.x("INSERT INTO schema_migrations_app VALUES('013_provider_intents',?)", (time.time(),))
            if not r.q("SELECT 1 FROM schema_migrations_app WHERE version='014_checkpoint_integrity'"):
                r.x("ALTER TABLE wf_nodes ADD COLUMN checkpoint_sha256 TEXT")
                r.x("INSERT INTO schema_migrations_app VALUES('014_checkpoint_integrity',?)", (time.time(),))
            from . import scale_indexes; scale_indexes.apply(r, "durable")      # M13-C: partial indexes on queued/running workflows

    def now(self):
        if self.clock is not None:
            return self.clock()
        if self.repo.backend == "postgres":
            return self.repo.q("SELECT EXTRACT(EPOCH FROM clock_timestamp())::double precision")[0][0]
        return time.time()

    def lock_timeout(self):
        if self.repo.backend == "postgres":
            self.repo.x("SET LOCAL lock_timeout = '250ms'")
            self.repo.x("SET LOCAL statement_timeout = '2500ms'")

    # -- submission / acquisition ------------------------------------------------------------------------------
    def submit(self, wf_name: str, req: dict, session_id: str, policy: str, ctx_mode: str, run_id: str | None = None,
               max_attempts: int | None = None, wf_args: tuple = (True, False)) -> str:
        wf_id = "wf_" + uuid.uuid4().hex[:14]; run_id = run_id or "run_" + uuid.uuid4().hex[:12]
        spec = (session_id, json.dumps([wf_name, *wf_args]), policy, ctx_mode,
                json.dumps(req, sort_keys=True))
        cap = self.max_attempts if max_attempts is None else max_attempts
        if type(cap) is not int or cap < 1:
            raise ValueError("max_attempts must be a positive integer")
        with self.repo.tx():
            self.lock_timeout()
            now = self.now()
            if self.repo.get_run(run_id) and not self.repo.q("SELECT 1 FROM wf_workflows WHERE run_id=?", (run_id,)):
                raise ValueError("Run ID already belongs to an application run")
            self.repo.x("INSERT INTO wf_workflows VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(run_id) DO NOTHING",
                        (wf_id, run_id, *spec, "queued", 0, None, 0.0, 0, cap, None, None, None, now, now))
            existing = self.repo.q("SELECT wf_id,session_id,workflow,policy,ctx_mode,request_json,max_attempts "
                                   "FROM wf_workflows WHERE run_id=?", (run_id,))[0]
            if (*existing[1:5], json.dumps(json.loads(existing[5]), sort_keys=True)) != spec or existing[6] != cap:
                raise ValueError("Run ID already binds a different workflow")
            return existing[0]

    def _fu(self) -> str:
        return " FOR UPDATE" if self.repo.backend == "postgres" else ""

    def acquire(self, owner: str, wf_id: str | None = None) -> Lease | None:
        """Transactional task acquisition: one winner per queued/expired workflow; every grant bumps the epoch (monotonic fencing token)."""
        r = self.repo
        with r.tx():
            self.lock_timeout()
            if wf_id:
                rows = r.q("SELECT wf_id,run_id,epoch,status,lease_until,attempts,max_attempts FROM wf_workflows WHERE wf_id=?" + self._fu(), (wf_id,))
            else:
                rows = r.q("SELECT wf_id,run_id,epoch,status,lease_until,attempts,max_attempts FROM wf_workflows WHERE status='queued' "
                           "ORDER BY created_at LIMIT 1" + self._fu() + (" SKIP LOCKED" if r.backend == "postgres" else ""))
            if not rows: return None
            wid, run_id, epoch, status, lease_until, attempts, mx = rows[0]
            now = self.now()
            if status != "queued": return None
            if attempts >= mx:
                r.x("UPDATE wf_workflows SET status='dead', error=?, updated_at=? WHERE wf_id=?", ("max_attempts exhausted", now, wid))
                return None
            r.x("UPDATE wf_workflows SET status='running', epoch=epoch+1, owner=?, lease_until=?, attempts=attempts+1, updated_at=? WHERE wf_id=?",
                (owner, now + self.lease_s, now, wid))
            return Lease(wid, epoch + 1, owner, run_id)

    def heartbeat(self, lease: Lease) -> bool:
        try:
            with self.repo.tx():
                self.fence(lease)
                now = self.now()
                self.repo.x("UPDATE wf_workflows SET lease_until=?, updated_at=? WHERE wf_id=?",
                            (now + self.lease_s, now, lease.wf_id))
        except FencedOut:
            return False
        return True

    def release(self, lease: Lease):
        """M14-C: hand a freshly acquired workflow back to the queue (e.g. its campaign was momentarily saturated) without consuming a recovery attempt."""
        with self.repo.tx():
            self.fence(lease)
            self.repo.x("UPDATE wf_workflows SET status='queued', owner=NULL, attempts=CASE WHEN attempts>0 THEN attempts-1 ELSE 0 END, updated_at=? WHERE wf_id=?", (self.now(), lease.wf_id))

    def recover_expired(self) -> list[str]:
        out = []
        r = self.repo
        with r.tx():
            self.lock_timeout()
            now = self.now()
            suffix = " FOR UPDATE SKIP LOCKED" if r.backend == "postgres" else ""
            for wid, attempts, mx, run_id in r.q(
                "SELECT wf_id,attempts,max_attempts,run_id FROM wf_workflows "
                "WHERE status='running' AND lease_until<=?" + suffix, (now,)
            ):
                self._reconcile_provider(wid)
                if attempts >= mx:
                    detail = "durable: max attempts exhausted"
                    outcome = json.dumps({"status": "failed", "answer": "", "detail": detail})
                    r.x("UPDATE wf_workflows SET status='dead', owner=NULL, error=?, outcome_json=?, updated_at=? WHERE wf_id=?",
                        (detail, outcome, now, wid))
                    sid, workflow, policy, ctx = r.q(
                        "SELECT session_id,workflow,policy,ctx_mode FROM wf_workflows WHERE wf_id=?", (wid,))[0]
                    version = r.session_version(sid)
                    r.x("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(run_id) DO NOTHING",
                        (run_id, sid, None, json.loads(workflow)[0], f"{policy}/{ctx}",
                         "failed", version, now, now, outcome))
                    r.x("UPDATE runs SET status='failed', finished_at=?, response_json=? WHERE run_id=? AND status='running'",
                        (now, outcome, run_id))
                    r.event(run_id, "workflow_dead", {"wf_id": wid, "attempts": attempts}, join_transaction=True)
                else:
                    r.x("UPDATE wf_workflows SET status='queued', owner=NULL, updated_at=? WHERE wf_id=?", (now, wid))
                    r.event(run_id, "lease_expired_requeued", {"wf_id": wid, "attempts": attempts}, join_transaction=True)
                out.append(wid)
        return out

    def fence(self, lease: Lease):
        self.lock_timeout()
        rows = self.repo.q("SELECT epoch,owner,status,lease_until,run_id FROM wf_workflows WHERE wf_id=?" + self._fu(),
                           (lease.wf_id,))
        if (not rows or rows[0][:3] != (lease.epoch, lease.owner, "running")
                or rows[0][3] <= self.now() or rows[0][4] != lease.run_id):
            raise FencedOut(f"{lease.wf_id}: epoch {lease.epoch} is no longer current")

    def commit_hook(self, lease: Lease, node: str, generation: int, artifact_id_ref, status_ref, tool_log_ref, state_ref):
        """Returns the `in_tx` callable for Repo.commit_artifact: fence first, then (after the artifact insert) the node checkpoint + scheduler state."""
        def in_tx():
            from .metrics import METRICS; METRICS.inc("checkpoint_writes")
            self.fence(lease)
            def after():
                now = self.now()
                artifact_id, status, tools = artifact_id_ref(), status_ref(), tool_log_ref()
                identity = [lease.wf_id, node, generation, artifact_id, lease.epoch, status, tools]
                self.repo.x("INSERT INTO wf_nodes VALUES(?,?,?,?,?,?,?,?,?)",
                            (lease.wf_id, node, generation, artifact_id, lease.epoch, status,
                             json.dumps(tools), now, sha(identity)))
                self.repo.x("UPDATE wf_workflows SET state_json=?, updated_at=? WHERE wf_id=?", (json.dumps(state_ref()), now, lease.wf_id))
            return after
        return in_tx

    def save_state(self, lease: Lease, state: dict):
        with self.repo.tx():
            self.fence(lease)
            self.repo.x("UPDATE wf_workflows SET state_json=?, updated_at=? WHERE wf_id=?", (json.dumps(state), self.now(), lease.wf_id))

    def publish_hook(self, lease: Lease):
        """in_tx for finish_run/abort_run: fence + terminal workflow marker in the publication transaction."""
        def in_tx(status):
            self.fence(lease)
            st = "succeeded" if status in ("completed", "clarification_required", "abstained") else "failed"
            self.repo.x("UPDATE wf_workflows SET status=?, outcome_json=?, owner=NULL, updated_at=? WHERE wf_id=?", (st, json.dumps({"status": status}), self.now(), lease.wf_id))
        return in_tx

    def note_attempt(self, lease: Lease, attempt_id: str, node: str, generation: int, disposition: str):
        with self.repo.tx():
            self.fence(lease)
            self.repo.x("INSERT INTO wf_attempts VALUES(?,?,?,?,?,?,?) ON CONFLICT(attempt_id) DO NOTHING",
                        (attempt_id, lease.wf_id, lease.epoch, node, generation, disposition, self.now()))

    def reserve_provider(self, lease, attempt, request_sha256):
        with self.repo.tx():
            self.fence(lease)
            now = self.now()
            self.repo.x("INSERT INTO wf_provider_attempts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (attempt["attempt_id"], lease.wf_id, lease.epoch, attempt.get("node_attempt_id"),
                         request_sha256, attempt.get("reserved"), "reserved", None, None, now, None, None, None, now))

    def provider_invoking(self, lease, attempt_id):
        self._provider_transition(lease, attempt_id, "reserved", "possibly_invoked", "invoked_at")

    def provider_returned(self, lease, attempt_id, provider_id=None, usage=None):
        self._provider_transition(lease, attempt_id, "possibly_invoked", "response_received",
                                  "received_at", provider_id, usage)

    def provider_unknown(self, lease, attempt_id):
        self._provider_transition(lease, attempt_id, "possibly_invoked", "outcome_unknown", None)

    def _provider_transition(self, lease, attempt_id, prior, state, field, provider_id=None, usage=None):
        with self.repo.tx():
            self.fence(lease)
            now = self.now()
            args = [state, now]
            stamp = f", {field}=?" if field else ""
            if field:
                args.append(now)
            if state == "response_received":
                stamp += ", provider_id=?, usage_json=?"
                args.extend((provider_id, json.dumps(usage) if usage is not None else None))
            args.extend((attempt_id, lease.wf_id, lease.epoch, prior))
            n = self.repo.x(f"UPDATE wf_provider_attempts SET state=?, updated_at=?{stamp} "
                            "WHERE attempt_id=? AND wf_id=? AND epoch=? AND state=?", tuple(args)).rowcount
            if n != 1:
                raise ValueError("Provider attempt transition does not match its durable intent")

    def commit_provider_results(self, lease, attempts):
        self.fence(lease)
        now = self.now()
        for attempt in attempts:
            self.repo.x("UPDATE wf_provider_attempts SET state='application_result_committed', "
                        "result_committed_at=?, updated_at=? WHERE attempt_id=? AND wf_id=? AND epoch=? "
                        "AND state='response_received'",
                        (now, now, attempt["attempt_id"], lease.wf_id, lease.epoch))

    def _reconcile_provider(self, wf_id):
        """Call while owning the expired workflow row. Never infer usage from a timeout."""
        self.repo.x("UPDATE wf_provider_attempts SET state=CASE WHEN state='reserved' THEN 'not_invoked' "
                    "ELSE 'outcome_unknown' END, updated_at=? WHERE wf_id=? AND state IN ('reserved','possibly_invoked')",
                    (self.now(), wf_id))

    # -- inspection -----------------------------------------------------------------------------------------------
    def get(self, wf_id: str) -> dict | None:
        r = self.repo.q("SELECT wf_id,run_id,session_id,workflow,policy,ctx_mode,request_json,status,epoch,owner,lease_until,attempts,max_attempts,state_json,outcome_json,error FROM wf_workflows WHERE wf_id=?", (wf_id,))
        if not r: return None
        k = ["wf_id", "run_id", "session_id", "workflow", "policy", "ctx_mode", "request_json", "status", "epoch", "owner", "lease_until", "attempts", "max_attempts", "state_json", "outcome_json", "error"]
        return dict(zip(k, r[0]))

    def checkpoints(self, wf_id: str) -> list[dict]:
        return [dict(zip(("node", "generation", "artifact_id", "epoch", "status"), x)) for x in
                self.repo.q("SELECT node,generation,artifact_id,epoch,status FROM wf_nodes WHERE wf_id=? ORDER BY ts", (wf_id,))]
