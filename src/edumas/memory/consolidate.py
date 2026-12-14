"""Bounded, idempotent, deterministic consolidation (no LLM, no free-form rewriting): dedupe equivalent observations, expire stale hypotheses,
suppress stale misconceptions, then drain the vector-index outbox. Duplicate jobs for the same watermark are no-ops."""
from __future__ import annotations
import json, re, time
from .store import MemoryStore, new_id, LIVE
from .index import MemoryIndex, MISC_TTL_S

HYP_TTL_S = 30 * 86400


_STOP = set("the and with that this for from into over under are was were been being is it its a an of to in on or as by at".split())


def _toks(s): return {t for t in re.findall(r"[a-z]+", s.lower()) if len(t) > 2 and t not in _STOP}


def _claim(store: MemoryStore, learner_id: str, idem: str, now: float):
    r = store.r
    with r.tx():
        row = r.q("SELECT job_id, status, lease_until FROM mem_consolidation_jobs WHERE idem_key=?", (idem,))
        if row:
            jid, st, lease = row[0]
            if st == "done" or (st == "running" and (lease or 0) > now): return None   # duplicate / concurrently running
            r.x("UPDATE mem_consolidation_jobs SET status='running', lease_until=?, attempts=attempts+1 WHERE job_id=?", (now + 120, jid)); return jid
        jid = new_id("mj"); r.x("INSERT INTO mem_consolidation_jobs VALUES(?,?,?,?,?,?,?,?,?)", (jid, learner_id, idem, "running", now + 120, 1, now, None, None)); return jid


def _set(store, item, status, reason, now):
    r = store.r; ver = item["version"] + 1
    cur = r.x("UPDATE mem_items SET status=?, version=?, valid_until=? WHERE item_id=? AND version=?", (status, ver, now, item["item_id"], item["version"]))
    if cur.rowcount == 1:
        store._ver(item["item_id"], ver, item["value"], status, reason, now); store._outbox(item["learner_id"], item["item_id"], ver, "delete", now); return True
    return False


async def consolidate(store: MemoryStore, index: MemoryIndex | None, learner_id: str, watermark: str | None = None, now: float | None = None, max_items: int = 200, actor=None) -> dict:
    store._auth(actor, learner_id, "consolidate")
    now = now or time.time(); r = store.r
    wm = watermark or str(r.q("SELECT COALESCE(MAX(version),0), COUNT(*) FROM mem_items WHERE learner_id=?", (learner_id,))[0])
    jid = _claim(store, learner_id, f"consolidate:{learner_id}:{wm}", now)
    res = {"job": jid, "duplicate_job": jid is None, "merged": 0, "expired_hypotheses": 0, "stale_suppressed": 0}
    if jid is None:
        if index is not None: res["index"] = await index.sync()
        return res
    items = store._items(learner_id, LIVE)[:max_items]
    with r.tx():
        for it in items:   # expiry / staleness
            age = now - (it["observed_at"] or now)
            if it["status"] == "hypothesis" and age > HYP_TTL_S and _set(store, it, "expired", "hypothesis_ttl", now): res["expired_hypotheses"] += 1
            elif it["subtype"] == "misconception" and age > MISC_TTL_S and _set(store, it, "stale", "misconception_ttl", now): res["stale_suppressed"] += 1
        live = [i for i in store._items(learner_id, LIVE) if i["subtype"] == "misconception"]   # merge semantically equivalent misconceptions (same concept, high token overlap)
        live.sort(key=lambda i: (i["supports"], i["observed_at"] or 0), reverse=True); seen = []
        for it in live:
            lab = _toks(it["value"].get("label", ""))
            dup = next((s for s in seen if set(s["concept_ids"]) == set(it["concept_ids"]) and lab and len(lab & _toks(s["value"].get("label", ""))) / max(1, len(lab | _toks(s["value"].get("label", "")))) >= 0.7), None)
            if dup is None: seen.append(it); continue
            cur = r.x("UPDATE mem_items SET supports=supports+?, version=version+1, status=?, observed_at=MAX(observed_at, ?) WHERE item_id=? AND version=?" if r.backend == "sqlite" else
                      "UPDATE mem_items SET supports=supports+?, version=version+1, status=?, observed_at=GREATEST(observed_at, ?) WHERE item_id=? AND version=?",
                      (it["supports"], "active" if dup["supports"] + it["supports"] >= 2 else dup["status"], it["observed_at"] or now, dup["item_id"], dup["version"]))
            if cur.rowcount == 1:
                nd = store._item(learner_id, dup["item_id"]); store._ver(nd["item_id"], nd["version"], nd["value"], nd["status"], "merged_equivalent", now)
                store._outbox(learner_id, nd["item_id"], nd["version"], "upsert" if nd["status"] == "active" else "delete", now)
                r.x("UPDATE mem_evidence SET item_id=? WHERE item_id=? AND NOT EXISTS (SELECT 1 FROM mem_evidence e2 WHERE e2.item_id=? AND e2.event_id=mem_evidence.event_id AND e2.kind=mem_evidence.kind)", (dup["item_id"], it["item_id"], dup["item_id"]))
                r.x("UPDATE mem_items SET superseded_by=? WHERE item_id=?", (dup["item_id"], it["item_id"])); _set(store, store._item(learner_id, it["item_id"]), "superseded", "duplicate_merged", now)
                res["merged"] += 1
    if index is not None: res["index"] = await index.sync()
    r.x("UPDATE mem_consolidation_jobs SET status='done', finished_at=?, result_json=? WHERE job_id=?", (time.time(), json.dumps(res, default=str), jid))
    return res
