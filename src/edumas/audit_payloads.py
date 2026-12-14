"""M4.3 / M18-B (EXPERIMENTAL, EDUMAS_AUDIT_PAYLOADS=1): EduMAS-wide separation of IMMUTABLE audit metadata from ERASABLE content payloads.

Immutable (unchanged tables + triggers): outbound_evidence (attempt, run, node, role, request hash, bytes, memory refs, timestamps), receipts, and the new
content_erasures log (what content was erased, when, by which deletion; never the content itself).
Erasable: content_payloads(payload_id, kind, session_id, run_id, ref_table, ref_id, content, created_at)
  kinds: outbound_body (prompt bodies, previously outbound_evidence.body_json), session_hmac_key (per-session secret), and any sensitive trace artifact.
Privacy of integrity commitments: per-message hashes in outbound_evidence.message_sha256_json were PLAIN truncated SHA-256 of message text: short user text is
dictionary-recoverable. In payload mode they are HMAC-SHA256 under a per-session key stored as an erasable payload; erasing the key (learner / session
erasure) makes the stored commitments unlinkable to any content (crypto-shredding). request_sha256 stays a plain hash of the FULL wire request (system prompt,
history, memory; high entropy) because receipts bind it; residual risk documented.
Scope boundaries: application-managed rows only. External backups, exported traces, WAL / storage-level physical erasure are NOT covered."""
from __future__ import annotations
import hashlib, hmac, json, os, secrets, time

DDL = [
    "CREATE TABLE IF NOT EXISTS content_payloads(payload_id TEXT PRIMARY KEY, kind TEXT NOT NULL, session_id TEXT, run_id TEXT, ref_table TEXT, ref_id TEXT, content TEXT, created_at DOUBLE PRECISION)",
    "CREATE INDEX IF NOT EXISTS content_payloads_run ON content_payloads(run_id, kind)",
    "CREATE INDEX IF NOT EXISTS content_payloads_session ON content_payloads(session_id, kind)",
    "CREATE TABLE IF NOT EXISTS content_erasures(erasure_id TEXT PRIMARY KEY, payload_id TEXT, kind TEXT, ref_table TEXT, ref_id TEXT, run_id TEXT, session_id TEXT, deletion_ref TEXT, reason TEXT, erased_at DOUBLE PRECISION)",
]


def enabled() -> bool: return os.environ.get("EDUMAS_AUDIT_PAYLOADS", "1") != "0"      # M4.4: DEFAULT ON (owner decision 2026-12-05); opt out with EDUMAS_AUDIT_PAYLOADS=0


def migrate(repo):
    with repo.tx():
        if repo.q("SELECT 1 FROM schema_migrations_app WHERE version='023_audit_payloads'"): return
        for d in DDL: repo.x(d)
        if repo.backend == "sqlite":
            repo.x("CREATE TRIGGER IF NOT EXISTS content_erasures_no_update BEFORE UPDATE ON content_erasures BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
            repo.x("CREATE TRIGGER IF NOT EXISTS content_erasures_no_delete BEFORE DELETE ON content_erasures BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
        else:
            repo.x("CREATE OR REPLACE FUNCTION edumas_immutable() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'immutable evidence'; END; $$ LANGUAGE plpgsql")
            repo.x("DROP TRIGGER IF EXISTS content_erasures_imm ON content_erasures"); repo.x("CREATE TRIGGER content_erasures_imm BEFORE UPDATE OR DELETE ON content_erasures FOR EACH ROW EXECUTE FUNCTION edumas_immutable()")
        repo.x("INSERT INTO schema_migrations_app VALUES('023_audit_payloads', ?)", (time.time(),))


def _pid(): return "pl_" + secrets.token_hex(8)


def session_key(repo, session_id) -> bytes:
    """Per-session HMAC key (erasable payload). Created on first use inside the caller's transaction."""
    r = repo.q("SELECT content FROM content_payloads WHERE kind='session_hmac_key' AND session_id=?", (session_id,))
    if r: return bytes.fromhex(r[0][0])
    k = secrets.token_hex(32)
    repo.x("INSERT INTO content_payloads VALUES(?,?,?,?,?,?,?,?)", (_pid(), "session_hmac_key", session_id, None, "sessions", session_id, k, time.time()))
    return bytes.fromhex(k)


def commit(key: bytes, text: str) -> str: return hmac.new(key, (text or "").encode(), hashlib.sha256).hexdigest()[:16]


def record_outbound(repo, run_id, attempt: dict) -> tuple:
    """Payload-mode outbound evidence: returns (message_commitments_json, body_json_for_immutable_row=None). Caller holds the transaction."""
    o = attempt["outbound"]; sid = repo.q("SELECT session_id FROM runs WHERE run_id=?", (run_id,)); sid = sid[0][0] if sid else None
    msgs = o.pop("_messages", None)
    if msgs is not None and sid is not None:
        key = session_key(repo, sid); com = json.dumps({"hmac_session": [commit(key, m) for m in msgs]})
    else: com = json.dumps(o["message_sha256"])
    if "body" in o:
        repo.x("INSERT INTO content_payloads VALUES(?,?,?,?,?,?,?,?)", (_pid(), "outbound_body", sid, run_id, "outbound_evidence", attempt["attempt_id"], json.dumps(o["body"]), time.time()))
    return com, None


def erase(repo, *, run_ids=(), session_ids=(), kinds=("outbound_body",), deletion_ref=None, reason="memory_deletion") -> int:
    """Delete payloads of the given runs / sessions (all kinds for whole sessions incl. their HMAC keys); log each erasure immutably. Caller holds the transaction."""
    rows = []
    if run_ids:
        ph = ",".join("?" * len(run_ids)); kp = ",".join("?" * len(kinds))
        rows += repo.q(f"SELECT payload_id, kind, ref_table, ref_id, run_id, session_id FROM content_payloads WHERE run_id IN ({ph}) AND kind IN ({kp})", (*run_ids, *kinds))
    if session_ids:
        ph = ",".join("?" * len(session_ids))
        rows += repo.q(f"SELECT payload_id, kind, ref_table, ref_id, run_id, session_id FROM content_payloads WHERE session_id IN ({ph})", tuple(session_ids))
    seen = set()
    for pid, kind, rt, rid, run, sess in rows:
        if pid in seen: continue
        seen.add(pid)
        repo.x("DELETE FROM content_payloads WHERE payload_id=?", (pid,))
        repo.x("INSERT INTO content_erasures VALUES(?,?,?,?,?,?,?,?,?,?)", ("er_" + secrets.token_hex(8), pid, kind, rt, rid, run, sess, deletion_ref, reason, time.time()))
    return len(seen)


def bodies_for_runs(repo, run_ids) -> dict:
    if not run_ids: return {}
    ph = ",".join("?" * len(run_ids))
    out: dict = {}
    for run, c in repo.q(f"SELECT run_id, content FROM content_payloads WHERE kind='outbound_body' AND run_id IN ({ph})", tuple(run_ids)): out.setdefault(run, []).append(c)
    return out


def _set_immutability(repo, on: bool):
    if repo.backend == "sqlite":
        if on:
            repo.x("CREATE TRIGGER IF NOT EXISTS outbound_evidence_no_update BEFORE UPDATE ON outbound_evidence BEGIN SELECT RAISE(ABORT, 'immutable evidence'); END")
        else: repo.x("DROP TRIGGER IF EXISTS outbound_evidence_no_update")
    else:
        if on: repo.x("DROP TRIGGER IF EXISTS outbound_evidence_imm ON outbound_evidence"); repo.x("CREATE TRIGGER outbound_evidence_imm BEFORE UPDATE OR DELETE ON outbound_evidence FOR EACH ROW EXECUTE FUNCTION edumas_immutable()")
        else: repo.x("DROP TRIGGER IF EXISTS outbound_evidence_imm ON outbound_evidence")


def migrate_existing_bodies(repo, rollback: bool = False) -> dict:
    """Backward-compatible one-shot migration of legacy outbound_evidence.body_json into erasable payloads (and its exact rollback). ONE transaction: the
    immutability trigger is lifted ONLY for the body_json column move and restored before commit; any failure rolls everything back (trigger included)."""
    migrate(repo); moved = 0
    with repo.tx():
        _set_immutability(repo, False)
        if not rollback:
            for att, run, body in repo.q("SELECT attempt_id, run_id, body_json FROM outbound_evidence WHERE body_json IS NOT NULL"):
                sid = repo.q("SELECT session_id FROM runs WHERE run_id=?", (run,)); sid = sid[0][0] if sid else None
                repo.x("INSERT INTO content_payloads VALUES(?,?,?,?,?,?,?,?)", (_pid(), "outbound_body", sid, run, "outbound_evidence", att, body, time.time()))
                repo.x("UPDATE outbound_evidence SET body_json=NULL WHERE attempt_id=?", (att,)); moved += 1
        else:
            for att, body in repo.q("SELECT ref_id, content FROM content_payloads WHERE kind='outbound_body' AND ref_table='outbound_evidence'"):
                repo.x("UPDATE outbound_evidence SET body_json=? WHERE attempt_id=? AND body_json IS NULL", (body, att))
                repo.x("DELETE FROM content_payloads WHERE kind='outbound_body' AND ref_id=?", (att,)); moved += 1
        _set_immutability(repo, True)
    return {"moved": moved, "direction": "rollback" if rollback else "forward"}
