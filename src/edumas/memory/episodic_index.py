"""M4.2: episodic vectors through the SAME durable protocol as structured memory (transactional outbox + fenced dispatch intents, kind='episodic').

  write path   PostgreSQL commit of the episode rows AND their outbox rows (op 'ep_upsert', item=episode_id, version) in ONE transaction; no vector write
  sync         pending ep_upsert rows are grouped per source event (one encoder request per turn); per episode: prepare (owner lock, authorized at this exact
               version) -> dispatch (re-checked under the lock) -> upsert the VERSION-SPECIFIC point -> require a completed ack -> acknowledge (if the episode became
               unauthorized meanwhile the point is deleted before the intent is resolved). Failures leave the outbox row pending (attempts+1) -> retried.
  delete       ep_delete rows remove the version-specific point; reconcile_learner removes every point without an authorized twin (erasure, redaction).
  repair       re-arms ep_upsert for active episodes whose point is missing (lost acknowledgement, external loss).
Idempotent logical transitions; NOT exactly-once external execution: a dispatched write whose acknowledgement was lost can land late. That is safe because
(a) point ids are version-specific, (b) acknowledge()/reconcile() delete any point whose episode version is no longer authorized, and (c) retrieval re-validates
every hit against PostgreSQL (status + version + owner) and renders text only from PostgreSQL."""
from __future__ import annotations
import hashlib, os, time, uuid
from .index_intents import IndexIntents

STAGES = ("before_dispatch", "during_dispatch", "after_external_success")


def pid(episode_id: str, version: int) -> int:
    return int(hashlib.sha256(f"ep:v2:{episode_id}:{version}".encode()).hexdigest()[:15], 16)


class EpisodicIndex:
    def __init__(self, store, llm, client, collection: str):
        self.s, self.llm, self.c, self.col = store, llm, client, collection
        self.worker = f"epi-{os.getpid()}-{uuid.uuid4().hex[:6]}"; self.lease_s = 30.0; self._ready = False
        self.intents = IndexIntents(store, client, collection, "episodic", self.worker)
        self.fault = None      # test hook: callable(stage, episode_id) that may raise (simulates crashes at persistence boundaries)
        self.encoder_requests = 0

    async def ensure(self, dim_hint=None):
        if self._ready: return
        from qdrant_client.models import Distance, VectorParams, PayloadSchemaType
        if self.col not in {c.name for c in self.c.get_collections().collections}:
            dim = len(dim_hint) if dim_hint else len((await self.llm.embed(["dim probe"], purpose="episode_index"))[0])
            self.c.create_collection(self.col, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
            self.c.create_payload_index(self.col, "learner_id", PayloadSchemaType.KEYWORD); self.c.create_payload_index(self.col, "ts", PayloadSchemaType.FLOAT)
        self._ready = True

    def exists(self) -> bool:
        return self._ready or self.col in {c.name for c in self.c.get_collections().collections}

    @staticmethod
    def enqueue(repo, learner_id, episode_id, version, op, now):
        """Caller holds the transaction that wrote the authoritative row."""
        from ..contracts import new_id
        q = "INSERT INTO mem_index_outbox VALUES(?,?,?,?,?,?,?,?,?,?)" + (" ON CONFLICT DO NOTHING" if repo.backend == "postgres" else "")
        if repo.backend != "postgres": q = q.replace("INSERT INTO", "INSERT OR IGNORE INTO")
        repo.x(q, (new_id("ob"), learner_id, episode_id, version, op, "pending", 0, None, now, None))

    def _hit(self, stage, eid):
        if self.fault: self.fault(stage, eid)

    async def sync(self, max_batch: int = 200, max_attempts: int = 8, fail_once: bool = False) -> dict:
        from qdrant_client.models import PointStruct
        r = self.s.r; st = {"done": 0, "skipped_stale": 0, "failed": 0, "deleted": 0, "encoder_requests": 0}
        rows = r.q("SELECT outbox_id,learner_id,item_id,version,op,attempts FROM mem_index_outbox WHERE status='pending' AND op IN ('ep_upsert','ep_delete') ORDER BY created_at, item_id LIMIT ?", (max_batch,))
        if fail_once and rows:      # test hook: the next external dispatch fails once
            def _f(stage, eid, _state={"n": 0}):      # noqa: B006 (the shared default is the once-only counter)
                if stage == "during_dispatch" and _state["n"] == 0: _state["n"] += 1; raise RuntimeError("scripted external write failure")
            self.fault = _f
        groups: dict = {}
        up = sorted({eid for _, _, eid, _, op, _ in rows if op == "ep_upsert"}); meta = {}
        for i in range(0, len(up), 500):      # ONE authoritative lookup per batch (was one per outbox row)
            chunk = up[i:i + 500]; ph = ",".join("?" * len(chunk))
            meta.update({a: (b, c, d, l) for a, b, c, d, l in r.q(f"SELECT episode_id, event_id, text, observed_at, learner_id FROM mem_episodes WHERE episode_id IN ({ph})", tuple(chunk))})
        for oid, lid, eid, ver, op, att in rows:
            if op == "ep_delete":
                try:
                    if self.exists(): self.intents.delete_point(pid(eid, ver))
                    self._done(oid); st["deleted"] += 1
                except Exception as e: self._fail(oid, att, max_attempts, e); st["failed"] += 1
                continue
            m = meta.get(eid) if meta.get(eid, (None,) * 4)[3] == lid else None
            groups.setdefault((lid, m[0] if m else None), []).append((oid, eid, ver, att, m[1] if m else None, m[2] if m else None))
        for (lid, _ev), items in groups.items():
            live = []
            for oid, eid, ver, att, text, ts in items:
                token = self.intents.prepare(lid, eid, ver, pid(eid, ver), self.lease_s) if text else None
                if token is None: self._done(oid); st["skipped_stale"] += 1      # no longer authorized at this version: nothing to write, ever
                else: live.append((oid, eid, ver, att, text, token, ts))
            if not live: continue
            try:
                vecs = await self.llm.embed([x[4] for x in live], purpose="episode_index"); self.encoder_requests += 1; st["encoder_requests"] += 1
                await self.ensure(vecs[0])
            except Exception as e:
                for oid, eid, ver, att, text, token, ts in live: self._fail(oid, att, max_attempts, e); st["failed"] += 1
                continue
            for (oid, eid, ver, att, text, token, ts), vec in zip(live, vecs):
                try:
                    self._hit("before_dispatch", eid)
                    if not self.intents.dispatch(token, lid, eid, ver): self._done(oid); st["skipped_stale"] += 1; continue
                    self._hit("during_dispatch", eid)
                    ack = self.c.upsert(self.col, points=[PointStruct(id=pid(eid, ver), vector=vec, payload={"learner_id": lid, "episode_id": eid, "version": ver, "ts": ts})])
                    self.intents.require_ack(ack)
                    self._hit("after_external_success", eid)
                    self.intents.acknowledge(token, lid, eid, ver, pid(eid, ver))
                    self._done(oid); st["done"] += 1
                except Exception as e:
                    self._fail(oid, att, max_attempts, e); st["failed"] += 1
        if fail_once: self.fault = None
        st["pending_left"] = r.q("SELECT COUNT(*) FROM mem_index_outbox WHERE status='pending' AND op IN ('ep_upsert','ep_delete')")[0][0]
        return st

    def _done(self, oid):
        with self.s.r.tx(): self.s.r.x("UPDATE mem_index_outbox SET status='done', done_at=?, attempts=attempts+1 WHERE outbox_id=? AND status='pending'", (time.time(), oid))

    def _fail(self, oid, att, max_attempts, e):
        with self.s.r.tx():
            self.s.r.x("UPDATE mem_index_outbox SET attempts=attempts+1, last_error=?, status=? WHERE outbox_id=? AND status='pending'",
                       (f"{type(e).__name__}: {str(e)[:150]}", "failed" if att + 1 >= max_attempts else "pending", oid))

    def _points(self, learner_id):
        from qdrant_client.models import Filter, FieldCondition, MatchValue
        if not self.exists(): return []
        flt = Filter(must=[FieldCondition(key="learner_id", match=MatchValue(value=learner_id))]); out = []; off = None
        while True:
            pts, off = self.c.scroll(self.col, scroll_filter=flt, limit=256, with_payload=True, offset=off); out += pts
            if off is None: break
        return out

    def reconcile_learner(self, learner_id) -> dict:
        """Delete every point of this learner without an authorized (active, same version, owned, not erased) episode."""
        deleted = 0
        for p in self._points(learner_id):
            if not self.intents.authorized(learner_id, p.payload.get("episode_id"), p.payload.get("version")): self.intents.delete_point(p.id); deleted += 1
        return {"deleted": deleted, "residual_stale": sum(not self.intents.authorized(learner_id, p.payload.get("episode_id"), p.payload.get("version")) for p in self._points(learner_id))}

    def repair_missing(self, learner_id) -> int:
        """Re-arm indexing for authorized episodes that have no point (e.g. an outbox row that exhausted its attempts, or an external loss)."""
        have = {(p.payload.get("episode_id"), p.payload.get("version")) for p in self._points(learner_id)}
        n = 0
        rows = self.s.r.q("SELECT episode_id, COALESCE(version,1) FROM mem_episodes WHERE learner_id=? AND status='active' AND text<>''", (learner_id,))
        with self.s.r.tx():
            for eid, ver in rows:
                if (eid, ver) in have: continue
                pend = self.s.r.q("SELECT status FROM mem_index_outbox WHERE item_id=? AND version=? AND op='ep_upsert'", (eid, ver))
                if pend and pend[0][0] == "pending": continue
                if pend: self.s.r.x("UPDATE mem_index_outbox SET status='pending', attempts=0, last_error=NULL WHERE item_id=? AND version=? AND op='ep_upsert'", (eid, ver))
                else: self.enqueue(self.s.r, learner_id, eid, ver, "ep_upsert", time.time())
                n += 1
        return n

    def count_learner(self, learner_id) -> int:
        return len(self._points(learner_id))
