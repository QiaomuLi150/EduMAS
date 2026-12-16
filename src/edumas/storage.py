"""Repository: SQLite (prototype) and PostgreSQL adapters behind one SQL contract.
Append-only artifacts, run/attempt/event history, compare-and-swap session versions, transactional commits."""
from __future__ import annotations
import json, sqlite3, time, threading
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from .contracts import Artifact, new_id

SCHEMA = [
 "CREATE TABLE IF NOT EXISTS sessions(session_id TEXT PRIMARY KEY, version INTEGER NOT NULL, created_at DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS messages(msg_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id), role TEXT, content TEXT, run_id TEXT, created_at DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id), idempotency_key TEXT UNIQUE, route TEXT, policy TEXT, status TEXT, base_version INTEGER, created_at DOUBLE PRECISION, finished_at DOUBLE PRECISION, response_json TEXT)",
 "CREATE TABLE IF NOT EXISTS attempts(attempt_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), node TEXT, role TEXT, generation INTEGER, status TEXT, calls INTEGER, tokens INTEGER, started DOUBLE PRECISION, finished DOUBLE PRECISION, error TEXT)",
 "CREATE TABLE IF NOT EXISTS artifacts(artifact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), session_id TEXT NOT NULL, node TEXT, role TEXT, artifact_type TEXT, content_hash TEXT, comp_key TEXT, status TEXT, generation INTEGER, payload_json TEXT, meta_json TEXT, created_at DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS artifact_deps(artifact_id TEXT NOT NULL REFERENCES artifacts(artifact_id), dep_id TEXT NOT NULL REFERENCES artifacts(artifact_id), PRIMARY KEY(artifact_id, dep_id))",
 "CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY, run_id TEXT, ts DOUBLE PRECISION, kind TEXT, data_json TEXT)",
]

INFER_DDL = ("CREATE TABLE IF NOT EXISTS inference_attempts(attempt_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), node TEXT, node_attempt_id TEXT, "
             "role TEXT, generation INTEGER, step INTEGER, purpose TEXT, status TEXT, reserved INTEGER, prompt_tokens INTEGER, completion_tokens INTEGER, "
             "total_tokens INTEGER, usage_known INTEGER, latency_s DOUBLE PRECISION, t_start DOUBLE PRECISION, t_end DOUBLE PRECISION, error TEXT)")


SKILL_DDL = ("CREATE TABLE IF NOT EXISTS skill_invocations(inv_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), node TEXT, node_attempt_id TEXT, "
             "skill_id TEXT, skill_version TEXT, mode TEXT, status TEXT, fallback_reason TEXT, input_hash TEXT, output_artifact_id TEXT, tool_calls INTEGER, llm_attempts INTEGER, "
             "prompt_tokens INTEGER, completion_tokens INTEGER, latency_s DOUBLE PRECISION, validation TEXT, final_status TEXT, tried_json TEXT, t DOUBLE PRECISION)")


RECEIPT_DDL = [
 "CREATE TABLE IF NOT EXISTS run_receipts(run_id TEXT PRIMARY KEY, receipt_sha256 TEXT NOT NULL, receipt_json TEXT NOT NULL, created_at DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS outbound_evidence(attempt_id TEXT PRIMARY KEY, run_id TEXT, node TEXT, role TEXT, request_sha256 TEXT, bytes INTEGER, message_sha256_json TEXT, memory_refs_json TEXT, body_json TEXT, created_at DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS embedding_events(event_id TEXT PRIMARY KEY, run_id TEXT, purpose TEXT, n_texts INTEGER, chars INTEGER, tokens INTEGER, latency_s DOUBLE PRECISION, model TEXT, ts DOUBLE PRECISION)",
]


class StaleVersion(Exception):
    pass


def _refuse_split_schema(conn):
    """Versions before this fix kept the default schema's tables in `public` whenever the `edumas` schema did not exist (no db/init).
    Opening such a database with `edumas` would start a second, empty set of tables and hide the learner data, so refuse instead."""
    def has(schema): return conn.execute("SELECT to_regclass(%s)", (f"{schema}.schema_migrations_app",)).fetchone()[0] is not None
    legacy = has("public") and not has("edumas")
    conn.rollback()
    if legacy:
        raise RuntimeError("This database keeps the EduMAS tables in schema 'public' (created by an earlier version without db/init). "
                           "Set EDUMAS_PG_SCHEMA=public to keep using them, or move them into schema 'edumas' (ALTER TABLE ... SET SCHEMA edumas).")


class Repo:
    def __init__(self, backend: str = "sqlite", sqlite_path: str = ":memory:", dsn: str = ""):
        self.backend = backend
        self.lock = threading.RLock()
        self._write_fence = ContextVar("workflow_write_fence", default=None)
        if backend == "postgres":
            import psycopg
            self.conn = psycopg.connect(dsn, autocommit=False)
            import os, re
            sch = os.environ.get("EDUMAS_PG_SCHEMA", "edumas")
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", sch): raise ValueError("bad EDUMAS_PG_SCHEMA")
            if sch == "edumas": _refuse_split_schema(self.conn)
            # Always create the schema, the default one included: without it PostgreSQL put the tables in `public` (the first schema
            # on the search path that exists), and a later db/init or upgrade that created `edumas` hid them behind a new, empty set.
            self.conn.execute(f"CREATE SCHEMA IF NOT EXISTS {sch}")
            self.conn.execute(f"SET search_path TO {sch}, public")
            self.schema = sch
            self.conn.commit()
            self.ph = "%s"
        else:
            if sqlite_path != ":memory:":
                import os; os.makedirs(os.path.dirname(sqlite_path) or ".", exist_ok=True)
            self.conn = sqlite3.connect(sqlite_path, check_same_thread=False, isolation_level=None)
            self.conn.execute("PRAGMA journal_mode=WAL"); self.conn.execute("PRAGMA foreign_keys=ON")
            self.ph = "?"
        self.migrate()

    # -- plumbing
    def _sql(self, s: str) -> str:
        return s.replace("?", self.ph) if self.ph != "?" else s

    @contextmanager
    def workflow_writes(self, fence):
        """Require the worker's lease in every application write transaction in this task."""
        token = self._write_fence.set(fence)
        try:
            yield
        finally:
            self._write_fence.reset(token)

    @contextmanager
    def tx(self):
        from .metrics import METRICS      # M13-A: lock-wait and transaction-duration histograms (outermost transaction only)
        _t_req = time.perf_counter()
        with self.lock:
            fence = self._write_fence.get()
            if getattr(self, "_intx", False):
                if fence is None:
                    raise RuntimeError("Nested transactions require a fenced workflow")
                # Joined transaction. Callers must propagate failures to the outer boundary.
                yield
                return
            if self.backend == "sqlite":
                self.conn.execute("BEGIN IMMEDIATE")
            _t_begin = time.perf_counter(); METRICS.observe("db_lock_wait_s", _t_begin - _t_req)
            self._intx = True
            try:
                if fence is not None:
                    fence()
                yield
                self.conn.commit() if self.backend == "postgres" else self.conn.execute("COMMIT")
            except BaseException:
                self.conn.rollback() if self.backend == "postgres" else self.conn.execute("ROLLBACK")
                raise
            finally:
                self._intx = False; METRICS.observe("db_tx_s", time.perf_counter() - _t_begin)

    def x(self, sql: str, args: tuple = ()):
        with self.lock:
            try:
                cur = self.conn.execute(self._sql(sql), args)
            except Exception:
                if self.backend == "postgres" and not getattr(self, "_intx", False):
                    try: self.conn.rollback()      # M14-A: a failed statement OUTSIDE a transaction must not leave the single shared connection in an aborted state (found by the integrated deployment smoke test)
                    except Exception: pass
                raise
            return cur

    def q(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self.lock:
            rows = self.x(sql, args).fetchall()
            if self.backend == "postgres" and not getattr(self, "_intx", False):   # M8: a read inside a transaction must not commit it half-way
                self.conn.commit()
            return rows

    def migrate(self):
        with self.tx():
            self.x("CREATE TABLE IF NOT EXISTS schema_migrations_app(version TEXT PRIMARY KEY, applied_at DOUBLE PRECISION)")
            if not self.q("SELECT 1 FROM schema_migrations_app WHERE version='003_inference'") and self.q("SELECT 1 FROM schema_migrations_app WHERE version='002_core'"):
                self.x(INFER_DDL)
                self.x("INSERT INTO schema_migrations_app VALUES('003_inference', ?)", (time.time(),))
            if not self.q("SELECT 1 FROM schema_migrations_app WHERE version='002_core'"):
                for s in SCHEMA:
                    self.x(s)
                self.x("INSERT INTO schema_migrations_app VALUES('002_core', ?)", (time.time(),))
                self.x(INFER_DDL)
                self.x("INSERT INTO schema_migrations_app VALUES('003_inference', ?)", (time.time(),))
            from . import scale_indexes; scale_indexes.apply(self, "core")      # M13-C: versioned scalability indexes (messages/artifacts/events); idempotent, after the core tables exist

    def migrate_skills(self):
        with self.tx():
            if not self.q("SELECT 1 FROM schema_migrations_app WHERE version='004_skills'"):
                self.x(SKILL_DDL); self.x("INSERT INTO schema_migrations_app VALUES('004_skills', ?)", (time.time(),))

    def migrate_offers(self):
        """M15-B.1 offer ledger: one append-only row per evaluation OFFER (new / replay / rejected / in-flight), bound to the exact session, canonical request, effective arm and control digest.
        A partial unique index makes the FIRST offer for an idempotency key atomic: concurrent conflicting submissions cannot both become 'new'."""
        with self.tx():
            if not self.q("SELECT 1 FROM schema_migrations_app WHERE version='017_offer_ledger'"):
                self.x("CREATE TABLE IF NOT EXISTS offer_ledger(offer_id TEXT PRIMARY KEY, idem_key TEXT NOT NULL, offer_sha256 TEXT NOT NULL, session_id TEXT NOT NULL, arm TEXT, arm_digest TEXT, canonical_request_sha256 TEXT NOT NULL, outcome TEXT NOT NULL, run_id TEXT, detail TEXT, created_at DOUBLE PRECISION)")
                self.x("CREATE UNIQUE INDEX IF NOT EXISTS ux_offer_first ON offer_ledger(idem_key) WHERE outcome='new'")
                self.x("CREATE INDEX IF NOT EXISTS ix_offer_key ON offer_ledger(idem_key, created_at)")
                self.x("INSERT INTO schema_migrations_app VALUES('017_offer_ledger', ?)", (time.time(),))

    def _offers_ready(self):
        if not getattr(self, "_offer_tbl", False): self.migrate_offers(); self._offer_tbl = True

    def offer_first(self, key):
        self._offers_ready()
        r = self.q("SELECT offer_sha256, session_id, arm, arm_digest, run_id FROM offer_ledger WHERE idem_key=? AND outcome='new'", (key,))
        return dict(zip(("offer_sha256", "session_id", "arm", "arm_digest", "run_id"), r[0])) if r else None

    def offer_record(self, key, offer: dict, outcome: str, run_id=None, detail=""):
        """Append one offer row. outcome 'new' is the binding row (unique per key); returns False when another 'new' row already owns the key."""
        import uuid
        self._offers_ready()
        try:
            with self.tx():
                self.x("INSERT INTO offer_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)", ("of_" + uuid.uuid4().hex[:14], key, offer["offer_sha256"], offer["session_id"], offer["arm"], offer["arm_digest"], offer["canonical_request_sha256"], outcome, run_id, detail, time.time()))
            return True
        except Exception as e:
            if outcome == "new" and ("UNIQUE" in str(e).upper() or "unique" in str(e) or type(e).__name__ in ("IntegrityError", "UniqueViolation")): return False
            raise

    def migrate_receipts(self):
        with self.tx():
            if not self.q("SELECT 1 FROM schema_migrations_app WHERE version='007_receipts'"):
                for d in RECEIPT_DDL: self.x(d)
                for t in ("run_receipts", "outbound_evidence"):   # append-only: updates and deletes are refused by the database itself
                    if self.backend == "sqlite":
                        self.x(f"CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t} BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
                        self.x(f"CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
                    else:
                        self.x("CREATE OR REPLACE FUNCTION edumas_immutable() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'immutable evidence'; END; $$ LANGUAGE plpgsql")
                        self.x(f"DROP TRIGGER IF EXISTS {t}_imm ON {t}"); self.x(f"CREATE TRIGGER {t}_imm BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION edumas_immutable()")
                self.x("INSERT INTO schema_migrations_app VALUES('007_receipts', ?)", (time.time(),))
            if not self.q("SELECT 1 FROM schema_migrations_app WHERE version='009_terminal_receipts'"):   # M9-B: linked terminal receipts (append-only)
                self.x("CREATE TABLE IF NOT EXISTS run_receipts_terminal(run_id TEXT PRIMARY KEY, receipt_sha256 TEXT NOT NULL, receipt_json TEXT NOT NULL, pre_receipt_sha256 TEXT NOT NULL, created_at DOUBLE PRECISION)")
                if self.backend == "sqlite":
                    self.x("CREATE TRIGGER IF NOT EXISTS run_receipts_terminal_no_update BEFORE UPDATE ON run_receipts_terminal BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
                    self.x("CREATE TRIGGER IF NOT EXISTS run_receipts_terminal_no_delete BEFORE DELETE ON run_receipts_terminal BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
                else:
                    self.x("CREATE OR REPLACE FUNCTION edumas_immutable() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'immutable evidence'; END; $$ LANGUAGE plpgsql")
                    self.x("DROP TRIGGER IF EXISTS run_receipts_terminal_imm ON run_receipts_terminal"); self.x("CREATE TRIGGER run_receipts_terminal_imm BEFORE UPDATE OR DELETE ON run_receipts_terminal FOR EACH ROW EXECUTE FUNCTION edumas_immutable()")
                self.x("INSERT INTO schema_migrations_app VALUES('009_terminal_receipts', ?)", (time.time(),))

    def record_receipt(self, run_id: str, sha: str, js: str):
        with self.tx():
            self.x("INSERT INTO run_receipts VALUES(?,?,?,?)", (run_id, sha, js, time.time()))

    def record_terminal_receipt(self, run_id: str, sha: str, js: str, pre_sha: str):
        with self.tx():
            self.x("INSERT INTO run_receipts_terminal VALUES(?,?,?,?,?)", (run_id, sha, js, pre_sha, time.time()))

    def record_embedding(self, run_id, ev: dict):
        with self.tx():
            self.x("INSERT INTO embedding_events VALUES(?,?,?,?,?,?,?,?,?)", (new_id("em"), run_id, ev.get("purpose"), ev.get("n_texts"), ev.get("chars"), ev.get("tokens"), ev.get("latency_s"), ev.get("model"), ev.get("ts")))

    def record_skill(self, inv: dict):
        with self.tx():
            self.x("INSERT INTO skill_invocations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (inv["inv_id"], inv["run_id"], inv["node"], inv["node_attempt_id"], inv["skill_id"], inv["skill_version"], inv["mode"], inv["status"], inv.get("fallback_reason", ""),
                    inv.get("input_hash", ""), inv.get("output_artifact_id"), inv.get("tool_calls", 0), inv.get("llm_attempts", 0), inv.get("prompt_tokens", 0), inv.get("completion_tokens", 0),
                    inv.get("latency_s", 0.0), inv.get("validation", ""), inv.get("final_status", ""), json.dumps(inv.get("tried", [])), time.time()))

    # -- sessions
    def create_session(self, sid: str | None = None) -> str:
        sid = sid or new_id("s")
        with self.tx():
            self.x("INSERT INTO sessions VALUES(?,?,?)", (sid, 0, time.time()))
        return sid

    def session_version(self, sid: str) -> int:
        r = self.q("SELECT version FROM sessions WHERE session_id=?", (sid,))
        if not r:
            raise KeyError(sid)
        return r[0][0]

    def history(self, sid: str, limit: int = 10) -> list[dict]:
        rows = self.q("SELECT role, content FROM messages WHERE session_id=? ORDER BY created_at DESC, msg_id LIMIT ?", (sid, limit))
        return [{"role": r, "content": c} for r, c in reversed(rows)]

    # -- runs
    def start_run(self, run_id, sid, route, policy, key=None, existing_ok=True):
        base = self.session_version(sid)
        with self.tx():
            if key:
                r = self.q("SELECT run_id FROM runs WHERE idempotency_key=?", (key,))
                if r:
                    return ("duplicate", r[0][0])
            self.x("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (run_id, sid, key, route, policy, "running", base, time.time(), None, None))
        return ("new", run_id)

    def get_run_by_key(self, key):
        r = self.q("SELECT run_id FROM runs WHERE idempotency_key=?", (key,))
        return self.get_run(r[0][0]) if r else None

    def get_run(self, run_id):
        r = self.q("SELECT run_id,session_id,route,policy,status,base_version,response_json FROM runs WHERE run_id=?", (run_id,))
        if not r:
            return None
        k = ["run_id", "session_id", "route", "policy", "status", "base_version", "response_json"]
        return dict(zip(k, r[0]))

    def finish_run(self, run_id, sid, base_version, status, response: dict, user_text: str, in_tx=None):
        """CAS session version, append messages, close run — one transaction. Stale base => StaleVersion.
        M10: `in_tx` (lease fence + workflow terminal marker) runs in the same transaction; with it, publication is idempotent:
        a run that is already terminal is left untouched and the call returns 'already_published' (no second version bump, no duplicate messages)."""
        with self.tx():
            if in_tx:
                cur_st = self.q("SELECT status FROM runs WHERE run_id=?", (run_id,))
                in_tx(status)
                if cur_st and cur_st[0][0] != "running":
                    return "already_published"
            cur = self.x("UPDATE sessions SET version=version+1 WHERE session_id=? AND version=?", (sid, base_version))
            if cur.rowcount != 1:
                self.x("UPDATE runs SET status='stale_rejected', finished_at=? WHERE run_id=?", (time.time(), run_id))
                raise StaleVersion(f"session {sid} moved past version {base_version}")
            now = time.time()
            self.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (new_id("m"), sid, "user", user_text, run_id, now))
            self.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (new_id("m"), sid, "assistant", response.get("answer", ""), run_id, now + 0.001))
            self.x("UPDATE runs SET status=?, finished_at=?, response_json=? WHERE run_id=?",
                   (status, now, json.dumps(response), run_id))
            return "published"

    def abort_run(self, run_id, status, response: dict, in_tx=None):
        with self.tx():
            if in_tx:
                cur_st = self.q("SELECT status FROM runs WHERE run_id=?", (run_id,))
                in_tx(status)
                if cur_st and cur_st[0][0] != "running":
                    return "already_terminal"
            self.x("UPDATE runs SET status=?, finished_at=?, response_json=? WHERE run_id=?",
                   (status, time.time(), json.dumps(response), run_id))

    def record_inference(self, run_id, attempts: list[dict]):
        from . import audit_payloads as _ap
        if _ap.enabled() and any(a.get("outbound") for a in attempts) and self.q("SELECT 1 FROM schema_migrations_app WHERE version='007_receipts'") \
                and not self.q("SELECT 1 FROM schema_migrations_app WHERE version='023_audit_payloads'"):
            _ap.migrate(self)      # own transaction, BEFORE the evidence transaction (no nesting)
        with self.tx():
            for a in attempts:   # M8.2: actual outbound-request evidence (hash of the bytes sent), distinct from prepared context
                o = a.get("outbound")
                if o and self.q("SELECT 1 FROM schema_migrations_app WHERE version='007_receipts'"):
                    from . import audit_payloads as _ap
                    if _ap.enabled():      # M18-B (experimental): content -> erasable payloads, keyed commitments; immutable row keeps metadata only
                        com, body = _ap.record_outbound(self, run_id, a)
                    else: com, body = json.dumps(o["message_sha256"]), (json.dumps(o["body"]) if "body" in o else None)
                    o.pop("_messages", None)
                    self.x("INSERT INTO outbound_evidence VALUES(?,?,?,?,?,?,?,?,?,?)", (a["attempt_id"], run_id, a.get("node"), a.get("role"), o["request_sha256"], o["bytes"], com,
                           json.dumps(o["memory_refs"]), body, time.time()))
            for a in attempts:
                self.x("INSERT INTO inference_attempts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (a["attempt_id"], run_id, a.get("node"), a.get("node_attempt_id"), a.get("role"), a.get("gen"), a.get("step"), a.get("purpose"),
                        a.get("status"), a.get("reserved"), a.get("prompt_tokens"), a.get("completion_tokens"), a.get("total_tokens"),
                        1 if a.get("usage_known") else 0, a.get("latency_s"), a.get("t_start"), a.get("t_end"), a.get("error")))

    # -- attempts / events
    def record_attempt(self, attempt_id, run_id, node, role, gen, status, calls, tokens, started, finished, error=None):
        with self.tx():
            self.x("INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (attempt_id, run_id, node, role, gen, status, calls, tokens, started, finished, error))

    def event(self, run_id, kind, data=None, *, join_transaction=False):
        if join_transaction and not getattr(self, "_intx", False):
            raise RuntimeError("An active transaction is required")
        with (nullcontext() if join_transaction else self.tx()):
            self.x("INSERT INTO events VALUES(?,?,?,?,?)", (new_id("e"), run_id, time.time(), kind, json.dumps(data or {}, default=str)))

    # -- artifacts (append-only; status changes recorded as status column + event)
    def commit_artifact(self, a: Artifact, node: str, session_id: str, comp_key: str, generation: int,
                        current_generation_check=None, in_tx=None):
        """Insert artifact+deps+event atomically. Fencing: refuse if generation is stale.
        M10: `in_tx` runs inside the SAME transaction before the insert (lease/epoch fence, FencedOut) and may return a callable
        that runs after the insert (durable checkpoint) - artifact and checkpoint are atomic or neither exists."""
        with self.tx():
            after = in_tx() if in_tx else None
            if current_generation_check and not current_generation_check():
                raise StaleVersion("stale generation; late completion discarded")
            self.x("INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (a.artifact_id, a.run_id, session_id, node, a.agent_role, a.artifact_type, a.content_hash, comp_key,
                    a.validation_status, generation, json.dumps(a.payload),
                    json.dumps(a.model_dump(exclude={"payload"})), a.created_at))
            for d in a.input_artifact_ids:
                self.x("INSERT INTO artifact_deps VALUES(?,?)", (a.artifact_id, d))
            self.x("INSERT INTO events VALUES(?,?,?,?,?)", (new_id("e"), a.run_id, time.time(), "artifact_committed",
                   json.dumps({"artifact_id": a.artifact_id, "node": node, "status": a.validation_status})))
            if after: after()

    def set_status(self, artifact_id, status, run_id, reason=""):
        with self.tx():
            self.x("UPDATE artifacts SET status=? WHERE artifact_id=?", (status, artifact_id))
            self.x("INSERT INTO events VALUES(?,?,?,?,?)", (new_id("e"), run_id, time.time(), "artifact_status",
                   json.dumps({"artifact_id": artifact_id, "status": status, "reason": reason})))

    def artifacts(self, run_id):
        rows = self.q("SELECT artifact_id,node,role,artifact_type,status,generation,content_hash,payload_json FROM artifacts WHERE run_id=? ORDER BY created_at", (run_id,))
        return [dict(zip(["artifact_id", "node", "role", "type", "status", "generation", "content_hash", "payload"], r)) for r in rows]

    def deps(self, run_id):
        return self.q("SELECT d.artifact_id, d.dep_id FROM artifact_deps d JOIN artifacts a ON a.artifact_id=d.artifact_id WHERE a.run_id=?", (run_id,))

    def events(self, run_id):
        return [{"ts": t, "kind": k, "data": json.loads(d)} for t, k, d in
                self.q("SELECT ts,kind,data_json FROM events WHERE run_id=? ORDER BY ts", (run_id,))]
