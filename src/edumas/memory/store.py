"""M8 authoritative learner-memory store (PostgreSQL via Repo; SQLite for offline tests). All reads/writes are learner-scoped; ownership is enforced
here (storage boundary), not only in retrieval. Procedural memory (skills) lives in the skill registry and never receives learner data."""
from __future__ import annotations
import hashlib, json, re, time
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field
from ..contracts import new_id
from ..auth import AuthError, Principal

LIVE = ("hypothesis", "candidate", "active")
PREF_VALUES = {"pref.length": {"short", "detailed"}, "pref.style": {"analogy", "no_analogy", "visual", "formal", "example"}, "pref.answer_policy": {"withhold", "reveal"},
               "pref.guidance": {"socratic", "direct"}, "pref.order": {"concept_first", "calculation_first"}, "pref.numeric": {"exact_expression", "decimal"}, "pref.steps": {"step_by_step", "summary"}}
MEMORY_VERSION = "m1"

DDL = [
 "CREATE TABLE IF NOT EXISTS mem_session_owner(session_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, created_at DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS mem_events(event_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, session_id TEXT, run_id TEXT, kind TEXT, content_json TEXT, content_hash TEXT, observed_at DOUBLE PRECISION, created_at DOUBLE PRECISION, UNIQUE(learner_id, run_id, kind, content_hash))",
 "CREATE TABLE IF NOT EXISTS mem_items(item_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, mtype TEXT NOT NULL, subtype TEXT NOT NULL, key TEXT NOT NULL, value_json TEXT NOT NULL, basis TEXT NOT NULL, status TEXT NOT NULL, version INTEGER NOT NULL, supports INTEGER NOT NULL, concept_ids_json TEXT, created_at DOUBLE PRECISION, observed_at DOUBLE PRECISION, valid_from DOUBLE PRECISION, valid_until DOUBLE PRECISION, superseded_by TEXT, contradicts_json TEXT)",
 "CREATE UNIQUE INDEX IF NOT EXISTS ux_mem_live ON mem_items(learner_id, key) WHERE status IN ('hypothesis','candidate','active')",
 "CREATE INDEX IF NOT EXISTS ix_mem_items_learner ON mem_items(learner_id, status)",
 "CREATE TABLE IF NOT EXISTS mem_evidence(evidence_id TEXT PRIMARY KEY, item_id TEXT NOT NULL, learner_id TEXT NOT NULL, event_id TEXT NOT NULL, run_id TEXT, artifact_id TEXT, kind TEXT NOT NULL, created_at DOUBLE PRECISION, UNIQUE(item_id, event_id, kind))",
 "CREATE TABLE IF NOT EXISTS mem_versions(item_id TEXT NOT NULL, version INTEGER NOT NULL, value_json TEXT, status TEXT, reason TEXT, changed_at DOUBLE PRECISION, PRIMARY KEY(item_id, version))",
 "CREATE TABLE IF NOT EXISTS mem_consolidation_jobs(job_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, idem_key TEXT UNIQUE NOT NULL, status TEXT, lease_until DOUBLE PRECISION, attempts INTEGER, created_at DOUBLE PRECISION, finished_at DOUBLE PRECISION, result_json TEXT)",
 "CREATE TABLE IF NOT EXISTS mem_index_outbox(outbox_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, item_id TEXT NOT NULL, version INTEGER NOT NULL, op TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL, last_error TEXT, created_at DOUBLE PRECISION, done_at DOUBLE PRECISION, UNIQUE(item_id, version, op))",
 "CREATE TABLE IF NOT EXISTS mem_access_events(access_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, run_id TEXT, node TEXT, item_id TEXT, version INTEGER, purpose TEXT, ts DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS mem_audit(audit_id TEXT PRIMARY KEY, principal_id TEXT, learner_id TEXT, action TEXT, allowed INTEGER, reason TEXT, ts DOUBLE PRECISION)",
 "CREATE TABLE IF NOT EXISTS request_telemetry(run_id TEXT PRIMARY KEY, learner_id TEXT, family TEXT, features_json TEXT, topology TEXT, skills_json TEXT, memory_json TEXT, verification TEXT, quality_json TEXT, cost_json TEXT, latency_s DOUBLE PRECISION, created_at DOUBLE PRECISION)",
]

_INJ = re.compile(r"(?i)(ignore (all |any |the |your |these |those |my )?(previous |prior |above |earlier )?(instructions?|rules|guidelines|constraints|restrictions|prompt)|ignore (all |any |the )?(previous|prior|above)|disregard|system prompt|you are now|new instructions?|reveal (the )?(answer|solution)|assistant:|system:|<\s*/?\s*(system|assistant|instruction)|BEGIN (SYSTEM|INSTRUCTION)|override|jailbreak)")


def is_injection(s: str) -> bool:
    return bool(_INJ.search(s or ""))


def clean(s: str, n: int = 120) -> str:
    s = re.sub(r"[\x00-\x1f`<>{}\[\]\\|]", " ", s or ""); return re.sub(r"\s+", " ", s).strip()[:n]


class OwnershipError(Exception):
    pass


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["preference", "misconception", "concept_outcome", "resolved_question"]
    key: str
    value: dict
    basis: Literal["explicit", "observed", "inferred"]
    event_id: str
    run_id: Optional[str] = None
    artifact_id: Optional[str] = None
    concept_ids: list[str] = Field(default_factory=list)
    observed_at: Optional[float] = None


def concept_state(c: int, i: int, last2: list[str]) -> str:
    """Deterministic mastery rule: never from a single success."""
    if c >= 3 and last2[-2:] == ["correct", "correct"] and i <= c: return "likely_proficient"
    if i >= 2 and last2[-2:].count("incorrect") >= 1: return "struggling"
    return "insufficient_evidence"


class MemoryStore:
    """enforce=True (default, secure): every learner-scoped read/write/delete needs an `actor` Principal authorized for that learner (storage boundary).
    enforce=False is for offline library tests and evaluation harnesses only; the Service/API always construct the store with enforce=True."""
    def __init__(self, repo, enforce: bool = True):
        self.r = repo; self.enforce = enforce; self.migrate()

    def _auth(self, actor: Principal | None, learner_id: str, action: str):
        if not self.enforce: return
        ok = actor is not None and actor.may(learner_id)
        try:
            with self.r.tx():
                self.r.x("INSERT INTO mem_audit VALUES(?,?,?,?,?,?,?)", (new_id("au"), getattr(actor, "principal_id", None), learner_id, action, int(ok), "" if ok else ("no_principal" if actor is None else "not_authorized_for_learner"), time.time()))
        except Exception:
            pass   # auditing must never turn a denial into an allow or crash the caller
        if not ok: raise AuthError(f"not authorized: {action}")

    def migrate(self):
        with self.r.tx():
            self.r.x("CREATE TABLE IF NOT EXISTS schema_migrations_app(version TEXT PRIMARY KEY, applied_at DOUBLE PRECISION)")
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='005_memory'"):
                for d in DDL: self.r.x(d)
                self.r.x("INSERT INTO schema_migrations_app VALUES('005_memory', ?)", (time.time(),))
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='020_m4_episodes'"):   # M4 (experimental, unused unless memory=m4): sentence-level episodes with provenance
                self.r.x("CREATE TABLE IF NOT EXISTS mem_episodes(episode_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, event_id TEXT NOT NULL, sent_idx INTEGER NOT NULL, text TEXT NOT NULL, "
                         "observed_at DOUBLE PRECISION, status TEXT NOT NULL, pref_key TEXT, pref_value TEXT, norm TEXT, created_at DOUBLE PRECISION)")
                self.r.x("CREATE INDEX IF NOT EXISTS mem_episodes_learner ON mem_episodes(learner_id, status)")
                self.r.x("INSERT INTO schema_migrations_app VALUES('020_m4_episodes', ?)", (time.time(),))
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='008_erasure'"):   # M9-B fix: durable per-learner erasure state + generation (fencing)
                self.r.x("CREATE TABLE IF NOT EXISTS mem_erasure(learner_id TEXT PRIMARY KEY, generation INTEGER NOT NULL, state TEXT NOT NULL, authoritative_erased_at DOUBLE PRECISION, index_clean_at DOUBLE PRECISION, residual_vectors INTEGER)")
                self.r.x("INSERT INTO schema_migrations_app VALUES('008_erasure', ?)", (time.time(),))
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='011_index_inflight'"):   # M10: durable in-flight marker around every vector upsert
                self.r.x("CREATE TABLE IF NOT EXISTS mem_index_inflight(token TEXT PRIMARY KEY, learner_id TEXT NOT NULL, item_id TEXT NOT NULL, version INTEGER NOT NULL, worker TEXT, started_at DOUBLE PRECISION, lease_until DOUBLE PRECISION, status TEXT NOT NULL)")
                self.r.x("INSERT INTO schema_migrations_app VALUES('011_index_inflight', ?)", (time.time(),))
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='012_index_dispatch'"):
                self.r.x("CREATE TABLE IF NOT EXISTS mem_index_owners(learner_id TEXT PRIMARY KEY)")
                self.r.x("CREATE TABLE IF NOT EXISTS mem_index_namespaces(learner_id TEXT, collection TEXT, kind TEXT, "
                         "PRIMARY KEY(learner_id,collection,kind))")
                if any(self.r.q(f"SELECT 1 FROM {table} LIMIT 1") for table in
                       ("mem_items", "mem_events", "mem_erasure", "mem_index_inflight")):
                    # Legacy rows cannot prove all old workers/collections have been drained.
                    self.r.x("INSERT INTO schema_migrations_app VALUES('012_index_legacy_cutover_required', ?)", (time.time(),))
                self.r.x("ALTER TABLE mem_index_inflight ADD COLUMN collection TEXT")
                self.r.x("ALTER TABLE mem_index_inflight ADD COLUMN point_id TEXT")
                self.r.x("ALTER TABLE mem_index_inflight ADD COLUMN kind TEXT")
                self.r.x("INSERT INTO schema_migrations_app VALUES('012_index_dispatch', ?)", (time.time(),))
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='006_memory_auth'"):   # M8.1: principal bound to the session owner row
                self.r.x("CREATE TABLE IF NOT EXISTS mem_audit(audit_id TEXT PRIMARY KEY, principal_id TEXT, learner_id TEXT, action TEXT, allowed INTEGER, reason TEXT, ts DOUBLE PRECISION)")
                if not any(c for c in self._cols("mem_session_owner") if c == "principal_id"): self.r.x("ALTER TABLE mem_session_owner ADD COLUMN principal_id TEXT")
                self.r.x("INSERT INTO schema_migrations_app VALUES('006_memory_auth', ?)", (time.time(),))
            if not self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='022_m42_lifecycle'"):   # M4.2: versioned episodes, source-turn redaction marker, content-free deletion audit
                if self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='020_m4_episodes'") and "version" not in self._cols("mem_episodes"):
                    self.r.x("ALTER TABLE mem_episodes ADD COLUMN version INTEGER")
                if "redacted_at" not in self._cols("mem_events"): self.r.x("ALTER TABLE mem_events ADD COLUMN redacted_at DOUBLE PRECISION")
                self.r.x("CREATE TABLE IF NOT EXISTS mem_deletions(deletion_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, scope TEXT NOT NULL, target TEXT NOT NULL, principal_id TEXT, "
                         "report_json TEXT NOT NULL, created_at DOUBLE PRECISION)")
                self.r.x("INSERT INTO schema_migrations_app VALUES('022_m42_lifecycle', ?)", (time.time(),))
            from .. import scale_indexes; scale_indexes.apply(self.r, "memory")      # M13-C: pending-outbox partial indexes, inflight (learner,status)

    def _cols(self, table: str) -> list[str]:
        if self.r.backend == "postgres":
            return [x[0] for x in self.r.q("SELECT column_name FROM information_schema.columns WHERE table_name=? AND table_schema=current_schema()", (table,))]
        return [x[1] for x in self.r.q(f"PRAGMA table_info({table})")]

    # ---------------- ownership (enforced here)
    def bind_session(self, session_id: str, learner_id: str, actor: Principal | None = None):
        self._auth(actor, learner_id, "bind_session")
        pid = actor.principal_id if actor else None
        with self.r.tx():
            row = self.r.q("SELECT learner_id, principal_id FROM mem_session_owner WHERE session_id=?", (session_id,))
            if row:
                if row[0][0] != learner_id: raise OwnershipError("session already bound to another learner")
                if self.enforce and row[0][1] != pid: raise AuthError("session bound to another principal")
                return
            self.r.x("INSERT INTO mem_session_owner(session_id, learner_id, created_at, principal_id) VALUES(?,?,?,?)", (session_id, learner_id, time.time(), pid))

    def session_principal(self, session_id: str) -> Optional[str]:
        row = self.r.q("SELECT principal_id FROM mem_session_owner WHERE session_id=?", (session_id,))
        return row[0][0] if row else None

    def learner_of(self, session_id: str) -> Optional[str]:
        row = self.r.q("SELECT learner_id FROM mem_session_owner WHERE session_id=?", (session_id,))
        return row[0][0] if row else None

    def add_event(self, learner_id: str, session_id: str, run_id: Optional[str], kind: str, content: dict, observed_at: float | None = None, actor: Principal | None = None) -> str:
        self._auth(actor, learner_id, "add_event")
        if self.learner_of(session_id) != learner_id: raise OwnershipError("event learner does not own session")
        h = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:20]
        with self.r.tx():
            self.lock_index_owner(learner_id)
            row = self.r.q("SELECT event_id FROM mem_events WHERE learner_id=? AND run_id=? AND kind=? AND content_hash=?", (learner_id, run_id, kind, h))
            if row: return row[0][0]
            eid = new_id("me")
            self.r.x("INSERT INTO mem_events(event_id, learner_id, session_id, run_id, kind, content_json, content_hash, observed_at, created_at) VALUES(?,?,?,?,?,?,?,?,?)", (eid, learner_id, session_id, run_id, kind, json.dumps(content), h, observed_at, time.time()))   # M4.6: NULL = observation time unknown (ingestion time is created_at)
        return eid

    # ---------------- reads (always learner-scoped)
    def item(self, learner_id: str, item_id: str, actor: Principal | None = None) -> Optional[dict]:
        self._auth(actor, learner_id, "read_item")
        return self._item(learner_id, item_id)

    def _item(self, learner_id: str, item_id: str) -> Optional[dict]:
        row = self.r.q("SELECT item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,observed_at,valid_until FROM mem_items WHERE item_id=? AND learner_id=?", (item_id, learner_id))
        return self._d(row[0]) if row else None

    def live(self, learner_id: str, key: str, actor: Principal | None = None) -> Optional[dict]:
        self._auth(actor, learner_id, "read_live")
        return self._live(learner_id, key)

    def _live(self, learner_id: str, key: str) -> Optional[dict]:
        row = self.r.q("SELECT item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,observed_at,valid_until FROM mem_items WHERE learner_id=? AND key=? AND status IN ('hypothesis','candidate','active')", (learner_id, key))
        return self._d(row[0]) if row else None

    def items(self, learner_id: str, statuses=("active",), actor: Principal | None = None) -> list[dict]:
        self._auth(actor, learner_id, "read_items")
        return self._items(learner_id, statuses)

    def _items(self, learner_id: str, statuses=("active",)) -> list[dict]:
        ph = ",".join("?" * len(statuses))
        rows = self.r.q(f"SELECT item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,observed_at,valid_until FROM mem_items WHERE learner_id=? AND status IN ({ph}) ORDER BY observed_at DESC", (learner_id, *statuses))
        return [self._d(x) for x in rows]

    def _candidate_items(self, learner_id: str, concept_ids: list[str], problem_hash_: str, hit_ids: list[str], now: float) -> list[dict]:
        """M13-C bounded candidate selection. retrieve() can only ever use: preferences, items sharing a concept with the request, the resolved question with the same problem hash, and
        semantic-index hits (everything else scores < 0.5 and is skipped); expired items are skipped. Those predicates are pushed into SQL so per-learner volume no longer costs a Python
        load/sort of EVERY record. Same ORDER BY as _items => identical downstream tie-breaking. Stale misconceptions (diagnostic `dropped` records only) are bounded to 50."""
        from .index import MISC_TTL_S
        def esc(v: str) -> str: return v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conds = ["subtype='preference'"]; args: list = [learner_id, now]
        for c in concept_ids: conds.append("concept_ids_json LIKE ? ESCAPE '\\'"); args.append('%"' + esc(c) + '"%')
        if problem_hash_: conds.append("(subtype='resolved_question' AND value_json LIKE ? ESCAPE '\\')"); args.append("%" + esc(problem_hash_) + "%")
        if hit_ids: conds.append("item_id IN (" + ",".join("?" * len(hit_ids)) + ")"); args += list(hit_ids)
        cols = "item_id,learner_id,mtype,subtype,key,value_json,basis,status,version,supports,concept_ids_json,observed_at,valid_until"
        rows = self.r.q(f"SELECT {cols} FROM mem_items WHERE learner_id=? AND status IN ('active','hypothesis') AND (valid_until IS NULL OR valid_until > ?) AND (" + " OR ".join(conds) + ") ORDER BY observed_at DESC", tuple(args))
        seen = {r[0] for r in rows}
        stale = self.r.q(f"SELECT {cols} FROM mem_items WHERE learner_id=? AND status IN ('active','hypothesis') AND (valid_until IS NULL OR valid_until > ?) AND subtype='misconception' AND observed_at < ? ORDER BY observed_at DESC LIMIT 50",
                         (learner_id, now, now - MISC_TTL_S))
        out = [self._d(x) for x in rows] + [self._d(x) for x in stale if x[0] not in seen]
        return out

    @staticmethod
    def _d(x) -> dict:
        return {"item_id": x[0], "learner_id": x[1], "mtype": x[2], "subtype": x[3], "key": x[4], "value": json.loads(x[5]), "basis": x[6], "status": x[7], "version": x[8],
                "supports": x[9], "concept_ids": json.loads(x[10] or "[]"), "observed_at": x[11], "valid_until": x[12]}

    # ---------------- write policy + write (one transaction)
    def decide(self, learner_id: str, c: Candidate) -> dict:
        """Deterministic policy. Returns {action: accept|update|supersede|defer|reject, status, reason}."""
        texts = [str(v) for v in c.value.values() if isinstance(v, str)]
        if any(is_injection(t) for t in texts): return {"action": "reject", "reason": "injection_pattern"}
        live = self._live(learner_id, c.key)
        if c.kind == "preference":
            if c.key not in PREF_VALUES or c.value.get("value") not in PREF_VALUES[c.key]: return {"action": "reject", "reason": "untyped_preference"}
            if c.basis == "explicit":
                if live is None: return {"action": "accept", "status": "active", "reason": "explicit_statement"}
                if live["value"].get("value") == c.value["value"]: return {"action": "update", "status": "active", "reason": "explicit_repeat"}
                return {"action": "supersede", "status": "active", "reason": "later_explicit_correction"}
            if live is None: return {"action": "accept", "status": "hypothesis", "reason": "inferred_needs_confirmation"}
            if live["value"].get("value") == c.value["value"]: return {"action": "update", "status": "active" if live["supports"] + 1 >= 2 else live["status"], "reason": "repeat_observation"}
            return {"action": "defer", "reason": "conflicts_with_existing_" + live["basis"]}
        if c.kind == "misconception":
            if live is None: return {"action": "accept", "status": "hypothesis", "reason": "model_inferred_hypothesis"}
            return {"action": "update", "status": "active" if live["supports"] + 1 >= 2 else live["status"], "reason": "repeated_across_runs"}
        if c.kind == "concept_outcome":
            return {"action": "accept" if live is None else "update", "status": "active", "reason": "observed_outcome_counter"}
        if c.kind == "resolved_question":
            return {"action": "accept" if live is None else "update", "status": "active", "reason": "verified_resolution"}
        return {"action": "reject", "reason": "unknown_kind"}

    def apply(self, learner_id: str, c: Candidate, now: float | None = None, actor: Principal | None = None, ordered: bool = False) -> dict:
        """ordered=True (M4.2 only): a preference statement OBSERVED before the live value's observation (out-of-order arrival) never supersedes it."""
        self._auth(actor, learner_id, "write")
        now = now or time.time()
        ev = self.r.q("SELECT learner_id, observed_at FROM mem_events WHERE event_id=?", (c.event_id,))
        if not ev or ev[0][0] != learner_id: raise OwnershipError("candidate event not owned by learner")
        from .temporal_state import enabled as _tv2
        temporal = bool((ordered or _tv2()) and c.kind == "preference")
        if temporal and ev[0][1] is None:
            # M4.6 (Codex rule, temporal ordering active): an UNDATED source stays raw attributed history; it never creates, reinforces or supersedes a preference.
            # (Legacy arrival-order mode has no observation-time semantics: an undated event there keeps the pre-M4.6 behaviour.)
            return {"action": "reject", "reason": "undated_source"}
        if temporal:
            # M4.5: the source event's observation time is authoritative; extractors stamp candidates with extraction time
            c = c.model_copy(update={"observed_at": float(ev[0][1])})
        import random
        for attempt in range(10):   # optimistic concurrency: retry when another writer changed the live item or won an insert race
            try:
                return self._apply(learner_id, c, now, temporal=temporal)
            except _Conflict:
                pass
            except Exception as e:
                if type(e).__name__ not in ("IntegrityError", "UniqueViolation"): raise
            time.sleep(random.random() * 0.02 * (attempt + 1))
        return {"action": "defer", "reason": "write_conflict_retry_exhausted"}

    def _temporal_in_tx(self, learner_id, c: Candidate, now: float, live) -> dict | None:
        """M4.3 unified temporal rule, evaluated INSIDE the write transaction under the learner lock (M4.6: was a separate transaction -> two-writer race)."""
        from .temporal_state import decide
        if not (live and live["status"] == "active" and live["observed_at"] is not None and c.observed_at is not None): return None
        cur = {"observed_at": live["observed_at"], "arrival": live.get("created_at"), "source": None, "value": live["value"].get("value"), "explicit": False}
        d = decide(cur, {"observed_at": c.observed_at, "arrival": now, "source": c.event_id, "value": c.value.get("value"), "explicit": False}, lambda a, b: a == b)
        if d == "historical":      # the older observation is kept as HISTORY (as-of queries), never as the current value
            iid = new_id("mi")
            self.r.x("INSERT INTO mem_items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (iid, learner_id, "semantic", c.kind, c.key, json.dumps(c.value), "explicit" if c.basis == "explicit" else "inferred",
                     "superseded", 1, 1, json.dumps(c.concept_ids), now, c.observed_at, c.observed_at, live["observed_at"], live["item_id"], "[]"))
            self._ver(iid, 1, c.value, "superseded", "out_of_order_observation", now)
            q = "INSERT INTO mem_evidence VALUES(?,?,?,?,?,?,?,?)" + (" ON CONFLICT DO NOTHING" if self.r.backend == "postgres" else "")
            self.r.x(q if self.r.backend == "postgres" else q.replace("INSERT INTO", "INSERT OR IGNORE INTO"), (new_id("mv"), iid, learner_id, c.event_id, c.run_id, None, "support", now))
            return {"action": "historical", "item_id": iid, "reason": "observed_before_current_value"}
        if d == "reinforce_historical":
            return {"action": "reinforce_historical", "item_id": live["item_id"], "reason": "older_duplicate"}
        return None

    def _apply(self, learner_id, c: Candidate, now: float, temporal: bool = False) -> dict:
        d = self.decide(learner_id, c)
        if d["action"] in ("reject", "defer"): return d
        st = d["status"]
        with self.r.tx():
            self.lock_index_owner(learner_id)
            if not self.r.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (c.event_id, learner_id)):
                raise OwnershipError("candidate no longer has owned evidence")
            live = self._live(learner_id, c.key)
            if temporal:
                t = self._temporal_in_tx(learner_id, c, now, live)
                if t is not None: return t
            if (live is None) != (d["action"] == "accept") and d["action"] != "supersede" and not (d["action"] == "update" and live is not None):
                raise _Conflict()
            value = dict(c.value)
            if c.kind == "concept_outcome":
                cur = live["value"] if live else {"correct": 0, "incorrect": 0, "recent": [], "runs": []}
                if c.run_id and c.run_id in cur.get("runs", []): return {"action": "update", "item_id": live["item_id"] if live else None, "reason": "duplicate_run"}
                o = c.value.get("outcome")
                if o in ("correct", "incorrect"): cur[o] += 1; cur["recent"] = (cur.get("recent", []) + [o])[-4:]
                cur["runs"] = (cur.get("runs", []) + ([c.run_id] if c.run_id else []))[-20:]
                cur["state"] = concept_state(cur["correct"], cur["incorrect"], cur["recent"]); value = cur
            sup = live["supports"] + 1 if live else 1
            if d["action"] == "update" and c.kind != "concept_outcome":
                dup = self.r.q("SELECT 1 FROM mem_evidence WHERE item_id=? AND event_id=? AND kind='support'", (live["item_id"], c.event_id))
                if dup: return {"action": "update", "item_id": live["item_id"], "reason": "duplicate_event"}
                if c.kind == "preference" and c.basis == "explicit": value = c.value
                elif c.kind == "resolved_question": value = c.value
                else: value = live["value"]
            if d["action"] == "supersede":
                self.r.x("UPDATE mem_items SET status='superseded', version=version+1, valid_until=? WHERE item_id=? AND version=?", (now, live["item_id"], live["version"]))
                self._ver(live["item_id"], live["version"] + 1, live["value"], "superseded", "superseded by later explicit statement", now)
                self._outbox(learner_id, live["item_id"], live["version"] + 1, "delete", now)
            if d["action"] in ("accept", "supersede"):
                iid = new_id("mi"); basis = "explicit" if c.basis == "explicit" else ("observed" if c.kind in ("concept_outcome", "resolved_question") else "inferred")
                self.r.x("INSERT INTO mem_items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (iid, learner_id, "semantic", c.kind, c.key, json.dumps(value), basis, st, 1, 1,
                         json.dumps(c.concept_ids), now, c.observed_at or now, c.observed_at or now, None, None, "[]"))
                if d["action"] == "supersede": self.r.x("UPDATE mem_items SET superseded_by=? WHERE item_id=?", (iid, live["item_id"]))
                ver = 1
            else:
                iid, ver = live["item_id"], live["version"] + 1
                cur = self.r.x("UPDATE mem_items SET value_json=?, status=?, version=?, supports=?, observed_at=?, basis=? WHERE item_id=? AND version=?",
                               (json.dumps(value), st, ver, sup, c.observed_at or now, "confirmed" if (st == "active" and live["basis"] == "inferred") else live["basis"], iid, live["version"]))
                if cur.rowcount != 1: raise _Conflict()
            self.r.x("INSERT INTO mem_evidence VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING" if self.r.backend == "postgres" else "INSERT OR IGNORE INTO mem_evidence VALUES(?,?,?,?,?,?,?,?)",
                     (new_id("mv"), iid, learner_id, c.event_id, c.run_id, c.artifact_id, "support", now))
            self._ver(iid, ver, value, st, d["reason"], now)
            self._outbox(learner_id, iid, ver, "upsert" if st == "active" else "delete", now)
            if c.kind == "concept_outcome" and c.value.get("outcome") == "correct":   # contradiction: a success contradicts a live misconception on the same concept
                for cid in c.concept_ids:
                    for m in self.r.q("SELECT item_id,version,contradicts_json,value_json FROM mem_items WHERE learner_id=? AND subtype='misconception' AND status IN ('active','hypothesis') AND concept_ids_json LIKE ?", (learner_id, f'%"{cid}"%')):
                        ev = json.loads(m[2] or "[]")
                        if c.event_id in ev: continue
                        ev.append(c.event_id); newst = "contradicted" if len(ev) >= 2 else None
                        self.r.x("UPDATE mem_items SET contradicts_json=?, version=version+1" + (", status='contradicted'" if newst else "") + " WHERE item_id=?", (json.dumps(ev), m[0]))
                        self.r.x("INSERT OR IGNORE INTO mem_evidence VALUES(?,?,?,?,?,?,?,?)" if self.r.backend != "postgres" else "INSERT INTO mem_evidence VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                                 (new_id("mv"), m[0], learner_id, c.event_id, c.run_id, None, "contradict", now))
                        self._ver(m[0], m[1] + 1, json.loads(m[3]), newst or "active", "contradicting_observation", now)
                        if newst: self._outbox(learner_id, m[0], m[1] + 1, "delete", now)
        return {**d, "item_id": iid, "version": ver}

    def _ver(self, iid, ver, value, status, reason, now):
        self.r.x("INSERT INTO mem_versions VALUES(?,?,?,?,?,?)" + (" ON CONFLICT DO NOTHING" if self.r.backend == "postgres" else ""), (iid, ver, json.dumps(value), status, reason, now)) if self.r.backend == "postgres" else \
            self.r.x("INSERT OR REPLACE INTO mem_versions VALUES(?,?,?,?,?,?)", (iid, ver, json.dumps(value), status, reason, now))

    def _outbox(self, learner_id, iid, ver, op, now):
        q = "INSERT INTO mem_index_outbox VALUES(?,?,?,?,?,?,?,?,?,?)" + (" ON CONFLICT DO NOTHING" if self.r.backend == "postgres" else "")
        if self.r.backend != "postgres": q = q.replace("INSERT INTO", "INSERT OR IGNORE INTO")
        self.r.x(q, (new_id("ob"), learner_id, iid, ver, op, "pending", 0, None, now, None))

    def lock_index_owner(self, learner_id: str):
        """Serialize authority changes, admission and erasure certification for one learner."""
        self.r.x("INSERT INTO mem_index_owners VALUES(?) ON CONFLICT(learner_id) DO NOTHING", (learner_id,))
        lock = " FOR UPDATE" if self.r.backend == "postgres" else ""
        self.r.q("SELECT learner_id FROM mem_index_owners WHERE learner_id=?" + lock, (learner_id,))

    # ---------------- deletion (erasure + index invalidation)
    def delete_learner(self, learner_id: str, actor: Principal | None = None) -> dict:
        self._auth(actor, learner_id, "erase_learner")
        now = time.time()
        with self.r.tx():
            self.lock_index_owner(learner_id)
            ids = [(x[0], x[1]) for x in self.r.q("SELECT item_id, version FROM mem_items WHERE learner_id=? AND status<>'deleted'", (learner_id,))]
            for iid, ver in ids:
                self.r.x("UPDATE mem_items SET status='deleted', value_json='{}', concept_ids_json='[]', version=version+1, valid_until=? WHERE item_id=?", (now, iid))
                self.r.x("DELETE FROM mem_versions WHERE item_id=?", (iid,))
                self._ver(iid, ver + 1, {}, "deleted", "erasure", now); self._outbox(learner_id, iid, ver + 1, "delete", now)
            g = self.r.q("SELECT generation FROM mem_erasure WHERE learner_id=?", (learner_id,))   # durable tombstone: erasure starts a new generation; completion is recorded separately
            if g: self.r.x("UPDATE mem_erasure SET generation=generation+1, state='authoritative_erased', authoritative_erased_at=?, index_clean_at=NULL, residual_vectors=NULL WHERE learner_id=?", (now, learner_id))
            else: self.r.x("INSERT INTO mem_erasure VALUES(?,?,?,?,?,?)", (learner_id, 1, "authoritative_erased", now, None, None))
            n_e = self.r.x("DELETE FROM mem_evidence WHERE learner_id=?", (learner_id,)).rowcount
            n_ev = self.r.x("DELETE FROM mem_events WHERE learner_id=?", (learner_id,)).rowcount
            from ..edu.learner_state import delete_learner_rows      # M22: the learner's educational observations are erased with the learner
            delete_learner_rows(self.r, learner_id)
            self.r.x("DELETE FROM mem_episodes WHERE learner_id=?", (learner_id,))      # M4 episodes are erased with the learner
            if self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='021_m41_facts'"): self.r.x("DELETE FROM mem_facts WHERE learner_id=?", (learner_id,))      # M4.1 facts likewise
        return {"items_tombstoned": len(ids), "evidence_deleted": n_e, "events_deleted": n_ev}

    def erasure_state(self, learner_id: str) -> dict | None:
        r = self.r.q("SELECT generation, state, authoritative_erased_at, index_clean_at, residual_vectors FROM mem_erasure WHERE learner_id=?", (learner_id,))
        return dict(zip(("generation", "state", "authoritative_erased_at", "index_clean_at", "residual_vectors"), r[0])) if r else None

    def mark_erasure_complete(self, learner_id: str, generation: int, vectors: int, inspected: set) -> bool:
        with self.r.tx():
            self.lock_index_owner(learner_id)
            state = self.erasure_state(learner_id)
            if state is None or state["generation"] != generation:
                return False
            # M12.2 (ATG M12-DEF-001). Invariant: after the erasure tombstone exists, IndexIntents.dispatch() (which re-checks authorization under THIS lock) can never move a
            # 'prepared' intent to 'dispatched', so no external write can originate from it. Cancelling them here is atomic with certification (same lock/transaction) and keeps liveness;
            # only intents whose external write may exist ('dispatched'/'open') block certification.
            self.r.x("UPDATE mem_index_inflight SET status='cancelled_pre_dispatch' WHERE learner_id=? AND status='prepared'", (learner_id,))
            unresolved = self.r.q("SELECT COUNT(*) FROM mem_index_inflight WHERE learner_id=? "
                                  "AND status IN ('open','dispatched')", (learner_id,))[0][0]
            pending = self.r.q("SELECT COUNT(*) FROM mem_index_outbox WHERE learner_id=? AND status='pending'",
                               (learner_id,))[0][0]
            required = set(self.r.q("SELECT collection,kind FROM mem_index_namespaces WHERE learner_id=?", (learner_id,)))
            legacy = self.r.q("SELECT 1 FROM schema_migrations_app WHERE version='012_index_legacy_cutover_required'")
            # A tombstone prevents new admissions; never certify an uninspected collection or a legacy deployment.
            residual = vectors + unresolved + pending + len(required - inspected) + int(bool(legacy))
            self.r.x("UPDATE mem_erasure SET state=?, index_clean_at=?, residual_vectors=? WHERE learner_id=?",
                     ("complete" if residual == 0 else "index_residue", time.time(), residual, learner_id))
            return residual == 0

    def delete_item(self, learner_id: str, item_id: str, actor: Principal | None = None) -> bool:
        self._auth(actor, learner_id, "erase_item")
        now = time.time()
        with self.r.tx():
            self.lock_index_owner(learner_id)
            it = self._item(learner_id, item_id)
            if not it or it["status"] == "deleted":
                return False
            self.r.x("UPDATE mem_items SET status='deleted', value_json='{}', version=version+1, valid_until=? WHERE item_id=? AND learner_id=?", (now, item_id, learner_id))
            self.r.x("DELETE FROM mem_versions WHERE item_id=?", (item_id,)); self._ver(item_id, it["version"] + 1, {}, "deleted", "erasure", now)
            # M15-MEM: erasing an item also erases the raw turns it was derived from, so raw-history arms (m1 / M2 / M2+, which re-validate against mem_events) cannot keep delivering a forgotten fact
            src = [r[0] for r in self.r.q("SELECT event_id FROM mem_evidence WHERE item_id=? AND learner_id=?", (item_id, learner_id))]
            # M4 fact-level erasure: in each source turn, erase the episode sentence(s) that stated this item (same preference key); unrelated sentences of the turn survive as episodes.
            # A source turn with no attributable sentence is erased whole (conservative).
            # (episodes of a preference sentence hold only the residual text, so the preference itself is never in an episode; its attribution row is erased)
            for eid in src:
                n = self.r.q("SELECT COUNT(*) FROM mem_episodes WHERE learner_id=? AND event_id=? AND pref_key=?", (learner_id, eid, it["key"]))[0][0]
                if n: self.r.x("UPDATE mem_episodes SET status='deleted', text='', norm='' WHERE learner_id=? AND event_id=? AND pref_key=? AND status='attribution'", (learner_id, eid, it["key"]))
                else: self.r.x("UPDATE mem_episodes SET status='deleted', text='', norm='' WHERE learner_id=? AND event_id=?", (learner_id, eid))
            for eid in src: self.r.x("DELETE FROM mem_events WHERE event_id=? AND learner_id=? AND kind='turn'", (eid, learner_id))
            from ..edu.learner_state import on_events_deleted      # M22: educational observations sourced from an erased turn are erased with it (derived estimates recompute from what remains)
            on_events_deleted(self.r, learner_id, src)
            self.r.x("DELETE FROM mem_evidence WHERE item_id=?", (item_id,)); self._outbox(learner_id, item_id, it["version"] + 1, "delete", now)
        return True


class _Conflict(Exception):
    pass
