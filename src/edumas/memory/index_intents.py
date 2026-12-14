"""Track external writes whose execution can outlive an application worker."""
import time
import uuid


class IndexIntents:
    def __init__(self, store, client, collection, kind, worker):
        self.store, self.repo = store, store.r
        self.client, self.collection, self.kind, self.worker = client, collection, kind, worker

    def authorized(self, learner, item, version):
        if self.store.erasure_state(learner):
            return False
        if self.kind == "raw":      # M4.2: a redacted source turn is no longer an authorized raw vector source
            return bool(self.repo.q("SELECT 1 FROM mem_events WHERE learner_id=? AND event_id=? AND redacted_at IS NULL", (learner, item)))
        if self.kind == "episodic":      # M4.2: an episode vector is authorized only for the exact ACTIVE version with text
            return bool(self.repo.q("SELECT 1 FROM mem_episodes WHERE learner_id=? AND episode_id=? AND status='active' AND COALESCE(version,1)=? AND text<>''", (learner, item, version)))
        row = self.store._item(learner, item)
        return bool(row and row["status"] == "active" and row["version"] == version
                    and (row["valid_until"] is None or row["valid_until"] > time.time()))

    def prepare(self, learner, item, version, point_id, lease_s):
        token = "fl_" + uuid.uuid4().hex
        with self.repo.tx():
            self.store.lock_index_owner(learner)
            if not self.authorized(learner, item, version):
                return None
            now = time.time()
            self.repo.x("INSERT INTO mem_index_namespaces VALUES(?,?,?) ON CONFLICT DO NOTHING",
                        (learner, self.collection, self.kind))
            self.repo.x("INSERT INTO mem_index_inflight VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (token, learner, item, version, self.worker, now, now + lease_s, "prepared",
                         self.collection, str(point_id), self.kind))
        return token

    def dispatch(self, token, learner, item, version):
        with self.repo.tx():
            self.store.lock_index_owner(learner)
            row = self.repo.q("SELECT status,lease_until FROM mem_index_inflight WHERE token=? AND learner_id=? AND "
                              "worker=? AND item_id=? AND version=? AND collection=? AND kind=?",
                              (token, learner, self.worker, item, version, self.collection, self.kind))
            if not row or row[0][0] != "prepared":
                return False
            allowed = row[0][1] > time.time() and self.authorized(learner, item, version)
            self.repo.x("UPDATE mem_index_inflight SET status=? WHERE token=?",
                        ("dispatched" if allowed else "resolved", token))
            return allowed

    def acknowledge(self, token, learner, item, version, point_id):
        # The caller has a completed external upsert acknowledgement. The only
        # mutable point at this ID is the exact immutable item version.
        bound = self.repo.q("SELECT 1 FROM mem_index_inflight WHERE token=? AND worker=? AND learner_id=? "
                            "AND item_id=? AND version=? AND collection=? AND point_id=? AND status='dispatched'",
                            (token, self.worker, learner, item, version, self.collection, str(point_id)))
        if not bound:
            raise ValueError("External acknowledgement does not match an outstanding dispatch")
        # M12.2 (ATG M12-RISK-001): the authorization decision and the resolution of an AUTHORIZED intent are one atomic step under the per-learner owner lock, so an
        # erasure/supersession cannot slip between the check and the resolution. Authorization is monotone (erased / superseded / expired never becomes valid again for this
        # immutable version), so the unauthorized path may delete the point outside the lock and resolve afterwards.
        where = ("token=? AND worker=? AND learner_id=? AND item_id=? AND version=? AND collection=? AND point_id=? AND status='dispatched'",
                 (token, self.worker, learner, item, version, self.collection, str(point_id)))
        with self.repo.tx():
            self.store.lock_index_owner(learner)
            if self.authorized(learner, item, version):
                if self.repo.x("UPDATE mem_index_inflight SET status='resolved' WHERE " + where[0], where[1]).rowcount != 1:
                    raise ValueError("External acknowledgement does not match an outstanding dispatch")
                return
        self.delete_point(point_id)          # unauthorized: remove the visible point first; the intent stays 'dispatched' (blocks certification) until the delete is acknowledged
        with self.repo.tx():
            self.store.lock_index_owner(learner)
            if self.repo.x("UPDATE mem_index_inflight SET status='resolved' WHERE " + where[0], where[1]).rowcount != 1:
                raise ValueError("External acknowledgement does not match an outstanding dispatch")

    @staticmethod
    def require_ack(result):
        if result is not None and getattr(getattr(result, "status", None), "value", None) != "completed":
            raise RuntimeError("Vector operation did not return a completed acknowledgement")

    def delete_point(self, point_id):
        from qdrant_client.models import PointIdsList
        self.require_ack(self.client.delete(self.collection, points_selector=PointIdsList(points=[point_id])))

    def unresolved(self, learner=None):
        """Observability: every intent that is not resolved/cancelled, INCLUDING 'prepared' (no external write has happened for those; see `unresolved_external`)."""
        sql = "SELECT COUNT(*) FROM mem_index_inflight WHERE status IN ('prepared','open','dispatched')"
        if learner is None:
            return self.repo.q(sql)[0][0]
        return self.repo.q(sql + " AND learner_id=?", (learner,))[0][0]

    def unresolved_external(self, learner=None):
        """Intents whose external write may exist or land ('dispatched' / legacy 'open'). A 'prepared' intent is NOT one: dispatch() re-checks authorization under the owner lock."""
        sql = "SELECT COUNT(*) FROM mem_index_inflight WHERE status IN ('open','dispatched')"
        if learner is None:
            return self.repo.q(sql)[0][0]
        return self.repo.q(sql + " AND learner_id=?", (learner,))[0][0]

    def reconcile(self, learner=None, now=None):
        now = time.time() if now is None else now
        condition = ""
        args = [self.collection]
        if learner is not None:
            condition = " AND learner_id=?"
            args.append(learner)
        rows = self.repo.q(
            "SELECT token,learner_id,item_id,version,lease_until,status,point_id FROM mem_index_inflight "
            "WHERE collection=? AND status IN ('prepared','dispatched')" + condition, tuple(args))
        result = {"expired": 0, "deleted": 0, "kept_valid": 0, "still_open": 0, "cancelled_pre_dispatch": 0}
        for token, lid, item, version, lease, status, point in rows:
            valid = self.authorized(lid, item, version)
            if status == "prepared":
                if lease <= now or not valid:
                    with self.repo.tx():
                        self.store.lock_index_owner(lid)
                        n = self.repo.x("UPDATE mem_index_inflight SET status='resolved' WHERE token=? AND status='prepared'",
                                        (token,)).rowcount
                    result["cancelled_pre_dispatch"] += n
                continue
            if lease > now:
                continue
            result["expired"] += 1
            if valid:
                result["kept_valid"] += 1
            else:
                self.delete_point(int(point))
                result["deleted"] += 1
            # No worker or storage acknowledgement exists. Expiry does not
            # exclude a paused worker or a provider-side delayed write.
        result["still_open"] = self.unresolved(learner)
        return result

    # ---- M24: dead-writer liveness (INDEX_WRITER_RECONCILIATION_CONTRACT.md) ----
    QUIET_S = 25.0      # >= qdrant client timeout (20 s) + clock-skew allowance: an upsert dispatched before lease expiry cannot land after lease_until + QUIET_S

    def point_present(self, point_id) -> bool:
        """Verification read. Raises on any index error: an uncertain read must never be taken as absence."""
        if hasattr(self.client, "retrieve"):
            return bool(self.client.retrieve(self.collection, ids=[int(point_id)], with_payload=False))
        raise RuntimeError("index client cannot verify absence")

    def settle(self, learner=None, now=None, quiet_s=None):
        """Resolve 'dispatched' intents whose owner died, safely. Per intent: (1) not before lease_until + quiet horizon (no live or delayed write from that
        worker can still land); (2) if the item is no longer authorized: delete the point, then VERIFY absence by a read; (3) resolve only when the verification
        succeeded, under the owner lock and only if the row is still 'dispatched' (compare-and-set: a concurrent settler or a late acknowledgement wins at most once).
        Any index error or a still-present point leaves the intent open (never certifies on absence of error). Authorized items need no deletion: resolved after the horizon."""
        now = time.time() if now is None else now; quiet = self.QUIET_S if quiet_s is None else quiet_s
        sql = ("SELECT token,learner_id,item_id,version,lease_until,point_id FROM mem_index_inflight WHERE collection=? AND kind=? AND status='dispatched'")
        args = [self.collection, self.kind]
        if learner is not None: sql += " AND learner_id=?"; args.append(learner)
        out = {"settled": 0, "waiting_quiet_horizon": 0, "uncertain": 0, "deleted": 0}
        for token, lid, item, version, lease, point in self.repo.q(sql, tuple(args)):
            if lease + quiet > now: out["waiting_quiet_horizon"] += 1; continue
            try:
                was_authorized = self.authorized(lid, item, version)
                if not was_authorized:
                    self.delete_point(int(point))
                    if self.point_present(point): out["uncertain"] += 1; continue
                    out["deleted"] += 1
            except Exception:
                out["uncertain"] += 1; continue
            with self.repo.tx():
                self.store.lock_index_owner(lid)
                if was_authorized and not self.authorized(lid, item, version):   # ATG M24-C hardening: erased between check and lock -> stay open; next settle deletes + verifies
                    out["uncertain"] += 1; continue
                n = self.repo.x("UPDATE mem_index_inflight SET status='resolved' WHERE token=? AND status='dispatched'", (token,)).rowcount
            out["settled"] += n
        return out
