"""M4.2 unified memory lifecycle: ONE logical deletion contract for every context path, whatever memory strategy is (or later becomes) active.

Scopes:  delete_unit(learner, unit_id)       one structured item (mi_*), fact entity history (fa_*) or episode (ep_*)
         delete_interaction(learner, event)  one source turn and everything derived only from it
         delete_session(learner, session)    every turn, message and response of one session
         delete_learner(learner)             everything (existing tombstone/erasure generation + session content)
Every operation runs under the per-learner owner lock (the same lock index dispatch/acknowledge use), writes a content-free audit row (mem_deletions)
and returns a report that keeps three claims apart:
  logical_non_delivery  immediate: no context path (session history, M1, M2+, M3, M4/4.1/4.2, idempotent replay) can render the deleted content after commit
  index_removal         outbox / reconcile operations queued or done; vectors may exist until they complete (never rendered: authority is PostgreSQL)
  physical_erasure      only what was actually cleared in PostgreSQL rows; external stores, logs and backups are NOT claimed
Separation rule: a deleted span is removed from a mixed source turn only when it is found verbatim (reliable separation); otherwise the whole turn is
erased (conservative). Derived content: assistant messages of runs whose outbound evidence references a deleted unit or source turn are replaced; later
assistant sentences of the same session that restate a deleted fact (its value next to its entity word) are redacted."""
from __future__ import annotations
import json, re, time
from ..contracts import new_id

ERASED = "[erased]"
ERASED_REPLY = "[erased: this response used learner memory that was deleted]"
RETAINED = ["legacy outbound_evidence.body_json written BEFORE payload mode / migration (immutable); in payload mode (EDUMAS_AUDIT_PAYLOADS=1) bodies are erasable payloads",
            "outbound_evidence.request_sha256 (plain hash of the full wire request; per-message commitments are session-keyed HMACs in payload mode, unlinkable after session/learner erasure)",
            "run receipts (immutable, hash-bound)",
            "events.data_json (ids and counts)", "vector points until the outbox / reconcile completes", "inference-server logs, backups, external copies"]


class MemoryLifecycle:
    def __init__(self, store, episodic=None, raw_index=None):
        self.s, self.r, self.ep, self.raw = store, store.r, episodic, raw_index
        from .facts import migrate as _fm
        _fm(self.r)

    # ------------------------------------------------------------------ helpers
    def _has(self, table):
        c = self.__dict__.setdefault("_tables", {})
        if table not in c:      # catalog lookup (a failing probe would abort the surrounding transaction)
            if self.r.backend == "postgres": c[table] = bool(self.r.q("SELECT 1 FROM information_schema.tables WHERE table_name=? AND table_schema=current_schema()", (table,)))
            else: c[table] = bool(self.r.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)))
        return c[table]

    def _x(self, table, sql, args):
        """Statement on a session-store table that may be absent in memory-only deployments (no rows -> nothing to redact)."""
        return self.r.x(sql, args).rowcount if self._has(table) else 0

    def _q(self, table, sql, args=()):
        return self.r.q(sql, args) if self._has(table) else []

    def _sessions(self, learner):
        return [r[0] for r in self.r.q("SELECT session_id FROM mem_session_owner WHERE learner_id=?", (learner,))]

    def _runs(self, learner):
        ss = self._sessions(learner)
        if not ss: return []
        ph = ",".join("?" * len(ss))
        return self.r.q(f"SELECT run_id, session_id, created_at FROM runs WHERE session_id IN ({ph})", tuple(ss))

    def _redact_text(self, text, spans):
        new = text or ""
        for sp in sorted({x for x in spans if x}, key=len, reverse=True):
            new = re.sub(re.escape(sp), ERASED, new, flags=re.I)
        return new

    def _redact_run(self, run_id, spans, rep, whole=False):
        """Source run: user rows span-redacted when every span is found verbatim, else replaced; assistant rows and the replay cache replaced."""
        for mid, role, content in self._q("messages", "SELECT msg_id, role, content FROM messages WHERE run_id=?", (run_id,)):
            if role == "user":
                found = spans and all(re.search(re.escape(sp), content or "", re.I) for sp in spans if sp)
                new = ERASED if (whole or not found) else self._redact_text(content, spans)
            else: new = ERASED_REPLY
            if new != content: self.r.x("UPDATE messages SET content=? WHERE msg_id=?", (new, mid)); rep["messages_redacted"] += 1
        if self.r.x("UPDATE runs SET response_json=? WHERE run_id=?", (json.dumps({"answer": ERASED_REPLY, "erased": True}), run_id)).rowcount: rep["replay_cache_cleared"] += 1
        self._erase_run_content(run_id, rep)

    def _derived(self, learner, ids, exclude_runs, rep, spans=()):
        """Runs (of this learner) whose model input demonstrably contained deleted content: the outbound evidence references a deleted unit / source turn
        (memory provenance), or the recorded prompt body (immutable evidence, READ only) contains a deleted span verbatim (history provenance).
        Their assistant output is derived content and is replaced."""
        ids = {i for i in ids if i}; pats = [re.compile(re.escape(sp), re.I) for sp in spans if sp and len(sp) >= 8]
        if not ids and not pats: return
        runs = {r[0] for r in self._runs(learner)} - set(exclude_runs)
        if not runs: return
        ph = ",".join("?" * len(runs))
        hit = set()
        pbodies = {}
        if self._has("content_payloads"):
            from .. import audit_payloads as AP
            pbodies = AP.bodies_for_runs(self.r, sorted(runs))
        for run_id, refs, body in self._q("outbound_evidence", f"SELECT run_id, memory_refs_json, body_json FROM outbound_evidence WHERE run_id IN ({ph})", tuple(runs)):
            if {x.get("id") for x in json.loads(refs or "[]")} & ids: hit.add(run_id); continue
            texts = ([body] if body else []) + pbodies.get(run_id, [])
            if any(p.search(t) for p in pats for t in texts): hit.add(run_id); rep["derived_by_prompt_body"] = rep.get("derived_by_prompt_body", 0) + 1
        for run_id in hit:
            for mid, role, content in self._q("messages", "SELECT msg_id, role, content FROM messages WHERE run_id=? AND role<>'user'", (run_id,)):
                if content != ERASED_REPLY: self.r.x("UPDATE messages SET content=? WHERE msg_id=?", (ERASED_REPLY, mid)); rep["derived_replies_replaced"] += 1
            self.r.x("UPDATE runs SET response_json=? WHERE run_id=?", (json.dumps({"answer": ERASED_REPLY, "erased": True}), run_id))
            self._erase_run_content(run_id, rep)
        rep["derived_runs"] += len(hit)

    _STOP = set("about after again also because before being could does doing from have having into just more most only other over same should some such than that their them then there these they this those through very what when where which while will with would your yours".split())

    def _distinct(self, text):
        return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if (len(w) >= 5 and w not in self._STOP) or w.isdigit()}

    def _erase_run_content(self, run_id, rep):
        """EduMAS-wide audit lifecycle for ONE affected run: erasable payloads (prompt bodies) are deleted with an immutable erasure record; model-output
        artifacts of a TERMINAL run are replaced by an explicit erased marker (a running workflow's checkpoints are left untouched and reported)."""
        if self._has("content_payloads"):
            from .. import audit_payloads as AP
            rep["payloads_erased"] = rep.get("payloads_erased", 0) + AP.erase(self.r, run_ids=[run_id], deletion_ref=rep.get("target"))
        st = self.r.q("SELECT status FROM runs WHERE run_id=?", (run_id,))
        if st and st[0][0] == "running": rep["running_runs_deferred"] = rep.get("running_runs_deferred", 0) + 1; return
        if self._has("artifacts"):
            rep["artifacts_erased"] = rep.get("artifacts_erased", 0) + self.r.x("UPDATE artifacts SET payload_json=? WHERE run_id=? AND payload_json<>?",
                                                                               (json.dumps({"erased": True}), run_id, json.dumps({"erased": True}))).rowcount

    def _restatements(self, learner, session_ids, after_ts, facts, rep, spans=()):
        """Later ASSISTANT echoes in the same session(s) (history is model-accessible but not provenance-tracked per sentence). A sentence is redacted when it
        restates a deleted fact (its value next to an entity word) or carries most of a deleted span's distinctive tokens (>= 2 and >= 60%)."""
        pats = []
        for f in facts:      # any COMPONENT of the deleted value (weekday / month / day number in any ordinal form / named value) next to the fact's subject
            vt = (f.get("value_text") or "").strip()
            comps = [re.escape(w) for w in re.findall(r"[A-Za-z]{3,}", vt) if w.lower() not in ("the", "room", "of")] + [r"\d+" .replace("\\d+", n) + r"(?:st|nd|rd|th)?" for n in re.findall(r"\d+", vt)]
            subj = [w for w in (f.get("subject") or "").split() if len(w) > 2]
            ent = subj or [w for w in (f.get("ftype") or "").split() if len(w) > 2]
            if comps and ent:
                pats.append((re.compile(r"\b(?:" + "|".join(comps) + r")\b", re.I), [re.compile(r"\b" + re.escape(w[:max(3, min(len(w), 3))]), re.I) for w in ent]))
        toks = [t for t in (self._distinct(sp) for sp in spans if sp) if len(t) >= 2]
        if (not pats and not toks) or not session_ids: return
        ph = ",".join("?" * len(session_ids))
        for mid, content in self._q("messages", f"SELECT msg_id, content FROM messages WHERE session_id IN ({ph}) AND role<>'user' AND created_at>=?", (*session_ids, after_ts or 0)):
            sents = re.split(r"(?<=[.!?])\s+", content or ""); changed = False
            for i, snt in enumerate(sents):
                d = self._distinct(snt)
                if any(v.search(snt) and any(e.search(snt) for e in ents) for v, ents in pats) or any(len(t & d) >= 2 and len(t & d) >= 0.6 * len(t) for t in toks):
                    sents[i] = ERASED; changed = True
            if changed: self.r.x("UPDATE messages SET content=? WHERE msg_id=?", (" ".join(sents), mid)); rep["restatements_redacted"] += 1

    def _redact_event(self, learner, event_id, spans, rep, whole=False):
        """Source turn in mem_events: span redaction when every span is found verbatim, else the row is erased. Either way the raw vector source is revoked
        (redacted_at / row gone) because the M2+ payload holds the unredacted text."""
        row = self.r.q("SELECT content_json, run_id, session_id, observed_at FROM mem_events WHERE event_id=? AND learner_id=?", (event_id, learner))
        if not row: return None
        content = json.loads(row[0][0] or "{}"); text = content.get("text", "")
        found = (not whole) and spans and all(re.search(re.escape(sp), text, re.I) for sp in spans if sp)
        if found:
            content["text"] = self._redact_text(text, spans)
            if _content(content["text"]) == 0: found = False
        if found:
            self.r.x("UPDATE mem_events SET content_json=?, redacted_at=? WHERE event_id=?", (json.dumps(content), time.time(), event_id)); rep["source_turns_span_redacted"] += 1
        else:
            self.r.x("DELETE FROM mem_events WHERE event_id=? AND learner_id=?", (event_id, learner)); rep["source_turns_erased"] += 1
            from ..edu.learner_state import on_events_deleted      # M22.1: every public erasure of a source turn (interaction, session, unit) reaches here; educational observations sourced from the turn are tombstoned with it
            rep["edu_observations_erased"] = rep.get("edu_observations_erased", 0) + on_events_deleted(self.r, learner, [event_id])
        if row[0][1]: self._redact_run(row[0][1], spans, rep, whole=not found)
        return {"run_id": row[0][1], "session_id": row[0][2], "observed_at": row[0][3]}

    def _erase_episode(self, learner, eid, rep):
        r = self.r.q("SELECT COALESCE(version,1), status, text FROM mem_episodes WHERE episode_id=? AND learner_id=?", (eid, learner))
        if not r or r[0][1] == "deleted": return
        ver = r[0][0]
        self.r.x("UPDATE mem_episodes SET status='deleted', text='', norm='', version=? WHERE episode_id=?", (ver + 1, eid)); rep["episodes_erased"] += 1
        if r[0][2]:
            from .episodic_index import EpisodicIndex
            EpisodicIndex.enqueue(self.r, learner, eid, ver, "ep_delete", time.time()); rep["index_ops_queued"] += 1

    def _erase_item(self, learner, iid, rep):
        it = self.s._item(learner, iid)
        if not it or it["status"] == "deleted": return
        now = time.time()
        self.r.x("UPDATE mem_items SET status='deleted', value_json='{}', version=version+1, valid_until=? WHERE item_id=? AND learner_id=?", (now, iid, learner))
        self.r.x("DELETE FROM mem_versions WHERE item_id=?", (iid,)); self.s._ver(iid, it["version"] + 1, {}, "deleted", "erasure", now)
        self.r.x("DELETE FROM mem_evidence WHERE item_id=?", (iid,)); self.s._outbox(learner, iid, it["version"] + 1, "delete", now); rep["items_erased"] += 1; rep["index_ops_queued"] += 1
        for (eid,) in self.r.q("SELECT episode_id FROM mem_episodes WHERE learner_id=? AND pref_key=? AND status='attribution'", (learner, it["key"])):
            self.r.x("UPDATE mem_episodes SET status='deleted' WHERE episode_id=?", (eid,))

    def _fact_closure(self, learner, fact_id):
        rows = {r["fact_id"]: r for r in self.ep.facts._rows("WHERE learner_id=? AND status<>'deleted'", (learner,))} if self.ep is not None else {}
        if fact_id not in rows: return []
        todo, seen = [fact_id], set()
        while todo:
            f = rows.get(todo.pop())
            if not f or f["fact_id"] in seen: continue
            seen.add(f["fact_id"]); rel = json.loads(f["relation_json"] or "{}")
            for k in ("supersedes", "conflicts_with", "superseded_by_later"): todo += rel.get(k, [])
            if f["superseded_by"]: todo.append(f["superseded_by"])
            todo += [x["fact_id"] for x in rows.values() if x["ftype"] == f["ftype"] and (x["subject"] or "") == (f["subject"] or "") and x["attribute"] == f["attribute"]]
            todo += [x["fact_id"] for x in rows.values() if x["superseded_by"] == f["fact_id"]]
        return [rows[i] for i in seen]

    def _new_report(self, scope, target):
        return {"scope": scope, "target": target, "items_erased": 0, "facts_erased": 0, "episodes_erased": 0, "source_turns_span_redacted": 0, "source_turns_erased": 0,
                "messages_redacted": 0, "replay_cache_cleared": 0, "derived_runs": 0, "derived_replies_replaced": 0, "restatements_redacted": 0,
                "index_ops_queued": 0, "facts_reopened_uncertain": 0}

    def _finish(self, learner, rep, actor):
        rep["logical_non_delivery"] = "immediate (committed)"
        rep["index_removal"] = {"queued_ops": rep["index_ops_queued"], "pending_outbox": self.r.q("SELECT COUNT(*) FROM mem_index_outbox WHERE learner_id=? AND status='pending'", (learner,))[0][0],
                                "note": "vectors are removed by the outbox / reconcile; until then they are never rendered (PostgreSQL authority)"}
        rep["physical_erasure"] = {"cleared_in_postgres": ["session message / response text", "idempotent-replay response cache", "memory unit values and spans", "source-turn spans or rows"],
                                   "not_claimed": RETAINED}
        self.r.x("INSERT INTO mem_deletions VALUES(?,?,?,?,?,?,?)", (new_id("del"), learner, rep["scope"], rep["target"], getattr(actor, "principal_id", None), json.dumps(rep, sort_keys=True, default=str), time.time()))
        return rep

    # ------------------------------------------------------------------ scopes
    def delete_unit(self, learner, unit_id, actor=None) -> dict:
        self.s._auth(actor, learner, "erase_unit")
        rep = self._new_report("unit", unit_id)
        with self.r.tx():
            self.s.lock_index_owner(learner)
            if unit_id.startswith("fa_"):
                fs = self._fact_closure(learner, unit_id)
                by_event: dict = {}
                for f in fs: by_event.setdefault(f["source_event_id"], []).append(f["span_text"])
                for f in fs:
                    self.r.x("UPDATE mem_facts SET status='deleted', value=NULL, value_text=NULL, span_text=NULL, relation_json='{}', valid_until=? WHERE fact_id=? AND learner_id=?", (time.time(), f["fact_id"], learner)); rep["facts_erased"] += 1
                    for (eid,) in self.r.q("SELECT episode_id FROM mem_episodes WHERE learner_id=? AND fact_id=? AND status<>'deleted'", (learner, f["fact_id"])):
                        if not self.r.q("SELECT 1 FROM mem_episodes WHERE episode_id=? AND text<>''", (eid,)): self._erase_episode(learner, eid, rep)
                srcs = {}
                for ev, spans in by_event.items():
                    info = self._redact_event(learner, ev, [s for s in spans if s], rep, whole=not all(spans))
                    if info: srcs[ev] = info
                allspans = [sp for v in by_event.values() for sp in v if sp]
                self._derived(learner, {f["fact_id"] for f in fs} | set(by_event), [i["run_id"] for i in srcs.values()], rep, spans=allspans)
                sessions = sorted({i["session_id"] for i in srcs.values() if i["session_id"]})
                self._restatements(learner, sessions, min([i["observed_at"] or 0 for i in srcs.values()] or [0]), fs, rep, spans=allspans)
            elif unit_id.startswith("ep_"):
                r = self.r.q("SELECT event_id, text FROM mem_episodes WHERE episode_id=? AND learner_id=?", (unit_id, learner))
                if r:
                    self._erase_episode(learner, unit_id, rep)
                    info = self._redact_event(learner, r[0][0], [r[0][1]] if r[0][1] else [], rep, whole=not r[0][1])
                    self._derived(learner, {unit_id, r[0][0]}, [info["run_id"]] if info else [], rep, spans=[r[0][1]] if r[0][1] else [])
                    if info and info["session_id"]: self._restatements(learner, [info["session_id"]], info["observed_at"], [], rep, spans=[r[0][1]] if r[0][1] else [])
            else:
                it = self.s._item(learner, unit_id)
                if it:
                    from .extract import _PC
                    srcs = [x[0] for x in self.r.q("SELECT event_id FROM mem_evidence WHERE item_id=? AND learner_id=?", (unit_id, learner))]
                    self._erase_item(learner, unit_id, rep)
                    runs = []; allspans = []; sess = {}
                    for ev in srcs:
                        row = self.r.q("SELECT content_json FROM mem_events WHERE event_id=?", (ev,))
                        text = json.loads(row[0][0] or "{}").get("text", "") if row else ""
                        spans = [m.group(0) for rx, k, _ in _PC if k == it["key"] for m in rx.finditer(text)]
                        info = self._redact_event(learner, ev, spans, rep, whole=not spans); allspans += spans
                        if info: runs.append(info["run_id"]); sess[info["session_id"]] = min(sess.get(info["session_id"], info["observed_at"] or 0), info["observed_at"] or 0)
                    self._derived(learner, {unit_id} | set(srcs), runs, rep, spans=allspans)
                    for sid_, t0 in sess.items():
                        if sid_: self._restatements(learner, [sid_], t0, [], rep, spans=allspans)
        return self._finish(learner, rep, actor)

    def delete_interaction(self, learner, event_id, actor=None, _rep=None) -> dict:
        self.s._auth(actor, learner, "erase_interaction")
        rep = _rep or self._new_report("interaction", event_id)
        with self.r.tx():
            self.s.lock_index_owner(learner)
            facts = self.ep.facts._rows("WHERE learner_id=? AND source_event_id=? AND status<>'deleted'", (learner, event_id)) if self.ep is not None else []
            for f in facts:
                for x in self.ep.facts._rows("WHERE learner_id=? AND superseded_by=? AND status='superseded'", (learner, f["fact_id"])):      # what this turn superseded is current again, but uncertain
                    self.r.x("UPDATE mem_facts SET status='uncertain', valid_until=NULL, superseded_by=NULL, relation_json=? WHERE fact_id=?",
                             (json.dumps({**json.loads(x["relation_json"] or "{}"), "possibly_updated_by": ["(deleted statement)"]}, sort_keys=True), x["fact_id"])); rep["facts_reopened_uncertain"] += 1
                self.r.x("UPDATE mem_facts SET status='deleted', value=NULL, value_text=NULL, span_text=NULL, relation_json='{}', valid_until=? WHERE fact_id=?", (time.time(), f["fact_id"])); rep["facts_erased"] += 1
            for (eid,) in self.r.q("SELECT episode_id FROM mem_episodes WHERE learner_id=? AND event_id=? AND status<>'deleted'", (learner, event_id)): self._erase_episode(learner, eid, rep)
            units = set()
            for (iid,) in self.r.q("SELECT DISTINCT item_id FROM mem_evidence WHERE event_id=? AND learner_id=?", (event_id, learner)):
                units.add(iid)
                others = self.r.q("SELECT COUNT(DISTINCT event_id) FROM mem_evidence WHERE item_id=? AND event_id<>?", (iid, event_id))[0][0]
                if others == 0: self._erase_item(learner, iid, rep)
                else:      # the item survives on other evidence; if THIS turn set its current value, the value is no longer evidenced -> erase conservatively
                    it = self.s._item(learner, iid)
                    last = self.r.q("SELECT MAX(observed_at) FROM mem_events WHERE event_id IN (SELECT event_id FROM mem_evidence WHERE item_id=?)", (iid,))[0][0]
                    this = self.r.q("SELECT observed_at FROM mem_events WHERE event_id=?", (event_id,))
                    if it and this and (this[0][0] is None or last is None or this[0][0] >= last): self._erase_item(learner, iid, rep)   # M4.6: unknown time -> erase conservatively
                    else: self.r.x("DELETE FROM mem_evidence WHERE item_id=? AND event_id=?", (iid, event_id))
            row = self.r.q("SELECT content_json FROM mem_events WHERE event_id=? AND learner_id=?", (event_id, learner))
            turn_text = json.loads(row[0][0] or "{}").get("text", "") if row else ""
            sents = [x for x in re.split(r"(?<=[.!?;])\s+", turn_text) if x.strip()]
            info = self._redact_event(learner, event_id, [], rep, whole=True)
            self._derived(learner, {event_id} | units | {f["fact_id"] for f in facts}, [info["run_id"]] if info else [], rep, spans=sents)
            if info and info["session_id"]: self._restatements(learner, [info["session_id"]], info["observed_at"], facts, rep, spans=sents)
        if self.raw is not None and hasattr(self.raw, "delete_event") and __import__("os").environ.get("EDUMAS_M420", "1") != "0":      # M20: remove the raw-index point (vector + text excerpt) of this interaction
            try: rep["raw_points_deleted"] = rep.get("raw_points_deleted", 0) + self.raw.delete_event(learner, event_id)
            except Exception as e: rep["raw_point_delete_error"] = type(e).__name__      # never fails the erasure; learner-level erasure and read-time validation remain the backstops
        return rep if _rep else self._finish(learner, rep, actor)

    def delete_session(self, learner, session_id, actor=None) -> dict:
        self.s._auth(actor, learner, "erase_session")
        if self.s.learner_of(session_id) != learner: raise PermissionError("session does not belong to learner")
        rep = self._new_report("session", session_id)
        for (ev,) in self.r.q("SELECT event_id FROM mem_events WHERE learner_id=? AND session_id=?", (learner, session_id)):
            self.delete_interaction(learner, ev, actor=actor, _rep=rep)
        with self.r.tx():
            self.s.lock_index_owner(learner)
            rep["messages_redacted"] += self.r.x("UPDATE messages SET content=? WHERE session_id=? AND content<>? AND content<>?", (ERASED, session_id, ERASED, ERASED_REPLY)).rowcount
            for (run_id,) in self.r.q("SELECT run_id FROM runs WHERE session_id=?", (session_id,)):
                self.r.x("UPDATE runs SET response_json=? WHERE run_id=?", (json.dumps({"answer": ERASED_REPLY, "erased": True}), run_id)); rep["replay_cache_cleared"] += 1
                self._erase_run_content(run_id, rep)
            if self._has("content_payloads"):
                from .. import audit_payloads as AP
                rep["payloads_erased"] = rep.get("payloads_erased", 0) + AP.erase(self.r, session_ids=[session_id], deletion_ref=session_id, reason="session_erasure")
        return self._finish(learner, rep, actor)

    def delete_learner(self, learner, actor=None) -> dict:
        if self.s.enforce and not (actor is not None and actor.may(learner)): self.s._auth(actor, learner, "erase_learner")      # denial: audited + raised; an allowed call is audited ONCE by store.delete_learner
        rep = self._new_report("learner", learner)
        with self.r.tx():
            self.s.lock_index_owner(learner)
            for eid, ver in self.r.q("SELECT episode_id, COALESCE(version,1) FROM mem_episodes WHERE learner_id=? AND status='active' AND text<>''", (learner,)):
                from .episodic_index import EpisodicIndex
                EpisodicIndex.enqueue(self.r, learner, eid, ver, "ep_delete", time.time()); rep["index_ops_queued"] += 1
            for sid in self._sessions(learner):
                rep["messages_redacted"] += self.r.x("UPDATE messages SET content=? WHERE session_id=? AND content<>?", (ERASED, sid, ERASED)).rowcount
                for (run_id,) in self.r.q("SELECT run_id FROM runs WHERE session_id=?", (sid,)):
                    self.r.x("UPDATE runs SET response_json=? WHERE run_id=?", (json.dumps({"answer": ERASED, "erased": True}), run_id)); rep["replay_cache_cleared"] += 1
                    self._erase_run_content(run_id, rep)
            if self._has("content_payloads"):
                from .. import audit_payloads as AP
                rep["payloads_erased"] = rep.get("payloads_erased", 0) + AP.erase(self.r, session_ids=self._sessions(learner), deletion_ref=learner, reason="learner_erasure")
        base = self.s.delete_learner(learner, actor=actor)      # existing tombstones + erasure generation (also deletes facts / episodes / events / evidence)
        rep.update({k: v for k, v in base.items()})
        with self.r.tx(): return self._finish(learner, rep, actor)

    async def complete_index_erasure(self, learner, mem_index=None) -> dict:
        """Drive index removal for an erased learner through the existing certification path, including the episodic namespace."""
        epi = self.ep.index if self.ep is not None else None
        if mem_index is None:
            if epi is not None: await epi.sync(); epi.intents.reconcile(learner); return {"episodic": epi.reconcile_learner(learner), "complete": None}
            return {"complete": None}
        return await mem_index.complete_erasure(learner, raw_index=self.raw, episodic_index=epi)


def _content(text):
    return len([w for w in re.findall(r"[a-z0-9]+", (text or "").replace(ERASED, " ").lower()) if len(w) >= 3])
