"""M4.1 (EXPERIMENTAL, disabled unless EDUMAS_M41=1 and memory=m41): temporal-aware hybrid memory = M4 + three attributed corrections.

  facts       (memory/facts.py)       mutable dated commitments get identity, provenance, validity time and supersession; their span is cut out of the episode
                                      (the structured fact owns it), so a superseded value cannot come back as an episode.
  precedence  (memory/directives.py)  present-turn instructions suppress stored preferences / historical form statements on the SAME dimension; persistent
                                      negations revoke the stored preference.
  deletion    (delete_fact + redact)  fact-level erasure; the source raw turn (payload-rendered by raw arms) is erased; with EDUMAS_M41_REDACT=1 the session
                                      transcript row of the source run is span-redacted (user) / replaced (assistant).
No model call and no additional encoder request: facts and directives are deterministic; episodes are embedded once per turn exactly as in M4."""
from __future__ import annotations
import hashlib, json, os, re, time
from .episodic import EpisodicMemory, SKIP, norm, _pid
from .facts import FactStore


def _content_words(s: str) -> int: return len([w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) >= 4 or w.isdigit()])


def _turn_directive(s: str) -> bool:
    from .directives import parse
    return any(d["scope"] == "turn" for d in parse(s))


def split41(text: str, facts_ok=True, protect_abbrev: bool = False) -> list[dict]:
    """Per storable sentence: {i, body (residual after removing preference AND fact spans), sentence, pref_key, pref_value, fact_eligible, scope}."""
    from .extract import _PC, current_preferences, explicit_preferences_ex
    from .scope import classify, sentences
    from .store import is_injection
    if is_injection(text or ""): return []
    out = []
    for i, s in enumerate(sentences(text or "", protect_abbrev=protect_abbrev)):
        c = classify(s)
        if c == "quoted":
            from .episodic import _own_record      # M4.17: the learner's own record ("my ... log says ...") is not third-party quoted text
            if _own_record(s) and not any(rx.search(s) for rx, _, _ in _PC): c = "ok"
        if c in SKIP: continue
        if c == "temporary" and (current_preferences(s) or (_turn_directive(s) and os.environ.get("EDUMAS_M41_ABLATE") != "directives")): continue      # a this-turn instruction (recognised by either parser) is not history
        if c == "other_person" and any(rx.search(s) for rx, _, _ in _PC): continue
        p = explicit_preferences_ex(s); k, v = (p[-1][0], p[-1][1]) if p else (None, None)
        out.append({"i": i, "sentence": s, "pref_key": k, "pref_value": v, "fact_eligible": facts_ok and c in ("ok", "temporary", "hedged"), "cls": c})
    return out


def _cut(body: str, spans: list[str]) -> str:
    for sp in spans:
        if sp: body = body.replace(sp, " ")
    return re.sub(r"^[\s,;:.]*(?:and|but|also|so|update|heads up)?[\s,;:.!]*", "", re.sub(r"\s+", " ", body), flags=re.I).strip(" ,;:.")


class TemporalEpisodic(EpisodicMemory):
    """M4 episodic memory + the fact layer. add_turn makes exactly ONE encoder request per turn (as M4) and none for facts."""
    def __init__(self, store, llm, client=None, url: str = "", collection: str | None = None):
        super().__init__(store, llm, client=client, url=url, **({"collection": collection} if collection else {}))
        self.facts = FactStore(store)

    async def add_turn(self, learner_id: str, event_id: str, text: str, ts: float, actor=None) -> int:
        from qdrant_client.models import PointStruct
        from .extract import _PC
        from .directives import persistent_revocations
        self.s._auth(actor, learner_id, "write_episode")
        if ts is None: return 0      # M4.7: an UNDATED turn (observation time unknown) is never indexed; it stays raw attributed history in mem_events
        revoked = self.revoke(learner_id, persistent_revocations(text), event_id, ts) if os.environ.get("EDUMAS_M41_ABLATE") != "directives" else []
        rows = []
        for e in split41(text):
            eid = "ep_" + hashlib.sha256(f"{learner_id}|{event_id}|{e['i']}".encode()).hexdigest()[:16]
            if self.s.r.q("SELECT 1 FROM mem_episodes WHERE episode_id=?", (eid,)): continue
            fres = self.facts.ingest(learner_id, event_id, e["i"], e["sentence"], ts) if (e["fact_eligible"] and os.environ.get("EDUMAS_M41_ABLATE") != "facts") else []      # ablation: no fact layer
            spans = [e["sentence"][a:b] for a, b in (f["span"] for f in fres)]
            body = e["sentence"]
            if e["pref_key"]:
                for rx, kk, _ in _PC:
                    if kk == e["pref_key"]: body = rx.sub(" ", body)
            body = _cut(body, spans) if (spans or e["pref_key"]) else body.strip()
            rev_here = [p for p in revoked if p in persistent_revocations(e["sentence"])]
            if rev_here: body = ""; e["pref_key"], e["pref_value"] = rev_here[0][0], "revoked:" + rev_here[0][1]      # the revoking sentence is owned by the structured revocation
            if (spans or e["pref_key"]) and _content_words(body) < 4: body = ""
            elif not (spans or e["pref_key"]) and len(e["sentence"].split()) < 3: continue
            fid = fres[0]["fact_id"] if fres else None
            rows.append((eid, e["i"], body, e["pref_key"], e["pref_value"], fid))
        if not rows: return 0
        emb = [r for r in rows if r[2]]
        vecs = (await self.llm.embed([r[2] for r in emb], purpose="episode_index")) if emb else []
        if emb: self.encoder_requests += 1; await self.ensure(vecs[0])
        with self.s.r.tx():
            for (eid, i, sent, k, v, fid) in rows:
                self.s.r.x("INSERT INTO mem_episodes(episode_id, learner_id, event_id, sent_idx, text, observed_at, status, pref_key, pref_value, norm, created_at, fact_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (eid, learner_id, event_id, i, sent, ts, "active" if sent else "attribution", k, v, norm(sent), time.time(), fid))
        if emb: self.c.upsert(self.col, points=[PointStruct(id=_pid(r[0]), vector=vec, payload={"learner_id": learner_id, "episode_id": r[0], "ts": ts}) for r, vec in zip(emb, vecs)])
        return len(rows)

    def revoke(self, learner_id, pairs, event_id, ts, fence=None) -> list[tuple[str, str]]:
        """Persistent negation of a stored preference value: the live item is superseded (versioned, outboxed for index removal), with the revoking turn as evidence.
        fence (M4.2): callable(store, learner, event) -> True when the source turn may no longer write (checked under the owner lock)."""
        done = []
        for k, v in pairs:
            with self.s.r.tx():
                self.s.lock_index_owner(learner_id)
                if fence is not None and fence(self.s, learner_id, event_id): continue
                live = self.s._live(learner_id, k)
                if not live or live["status"] != "active" or (live["value"] or {}).get("value") != v: continue
                self.s.r.x("UPDATE mem_items SET status='superseded', version=version+1, valid_until=? WHERE item_id=? AND version=?", (ts, live["item_id"], live["version"]))
                self.s._ver(live["item_id"], live["version"] + 1, live["value"], "superseded", "revoked_by_learner", ts)
                self.s._outbox(learner_id, live["item_id"], live["version"] + 1, "delete", ts)
                from ..contracts import new_id
                q = "INSERT INTO mem_evidence VALUES(?,?,?,?,?,?,?,?)" + (" ON CONFLICT DO NOTHING" if self.s.r.backend == "postgres" else "")
                if self.s.r.backend != "postgres": q = q.replace("INSERT INTO", "INSERT OR IGNORE INTO")
                if self.s.r.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (event_id, learner_id)): self.s.r.x(q, (new_id("mv"), live["item_id"], learner_id, event_id, None, None, "revoke", ts))
                done.append((k, v))
        return done

    async def retrieve41(self, learner_id, query, k=6, time_scope=None, eff=None, constraint=None, historical=False):
        """Episodic candidates for M4.1: M4 retrieval, then (a) episodes attributed to a non-active fact are dropped for current-state queries, (b) episodes on a
        dimension the present turn overrides are withheld, (c) under HINT ONLY episodes about getting the answer are withheld."""
        from .directives import episode_dimensions, stored_overridden
        ep = await self.retrieve(learner_id, query, k=max(k, 12), time_scope=time_scope)
        ids = [c["episode_id"] for c in ep["candidates"]]
        fact_of = {}
        if ids:
            ph = ",".join("?" * len(ids))
            fact_of = {a: b for a, b in self.s.r.q(f"SELECT episode_id, fact_id FROM mem_episodes WHERE learner_id=? AND episode_id IN ({ph})", (learner_id, *ids)) if b}
        st = {}
        if fact_of:
            fs = sorted(set(fact_of.values())); ph = ",".join("?" * len(fs))
            st = dict(self.s.r.q(f"SELECT fact_id, status FROM mem_facts WHERE learner_id=? AND fact_id IN ({ph})", (learner_id, *fs)))
        keep = []
        for c in ep["candidates"]:
            f = fact_of.get(c["episode_id"])
            if f and st.get(f) == "deleted": ep["dropped"]["fact_deleted"] = ep["dropped"].get("fact_deleted", 0) + 1; continue
            if f and st.get(f) == "superseded" and not historical and not time_scope: ep["dropped"]["fact_superseded"] = ep["dropped"].get("fact_superseded", 0) + 1; continue
            dims = episode_dimensions(c["text"])
            if eff and any(stored_overridden(eff, kk, vv) for kk, vv in dims): ep["dropped"]["present_turn_override"] = ep["dropped"].get("present_turn_override", 0) + 1; continue
            if constraint == "hint_only" and ("pref.answer_policy", "reveal") in dims: ep["dropped"]["task_constraint"] = ep["dropped"].get("task_constraint", 0) + 1; continue
            keep.append(c)
        ep["candidates"] = keep[:k]
        return ep

    def delete_fact(self, learner_id, fact_id, actor=None, redact: bool | None = None) -> dict:
        """Fact-level erasure (facts + attributed episodes), then the SOURCE RAW TURN is erased (raw arms render the full turn from the vector payload, so a
        span cannot be separated there; structured items and other episodes of that turn survive). Optional transcript redaction (EDUMAS_M41_REDACT=1)."""
        self.s._auth(actor, learner_id, "erase_fact")
        spans = [r[0] for r in self.s.r.q("SELECT span_text FROM mem_facts WHERE learner_id=? AND fact_id=?", (learner_id, fact_id)) if r[0]]
        f = self.facts._rows("WHERE learner_id=? AND fact_id=?", (learner_id, fact_id))
        if f:
            spans += [r["span_text"] for r in self.facts._rows("WHERE learner_id=? AND ftype=? AND status<>'deleted' AND COALESCE(subject,'')=?",
                                                                (learner_id, f[0]["ftype"], f[0]["subject"] or "")) if r["span_text"]]
        out = self.facts.delete_fact(learner_id, fact_id)
        with self.s.r.tx():
            self.s.lock_index_owner(learner_id)
            runs = []
            for eid in out.get("source_events", []):
                r = self.s.r.q("SELECT run_id, session_id FROM mem_events WHERE event_id=? AND learner_id=?", (eid, learner_id))
                if r: runs.append(r[0])
                self.s.r.x("DELETE FROM mem_events WHERE event_id=? AND learner_id=? AND kind='turn'", (eid, learner_id))
            out["raw_turns_erased"] = len(out.get("source_events", []))
            if (redact if redact is not None else os.environ.get("EDUMAS_M41_REDACT") == "1"):
                out["transcript_rows_redacted"] = self._redact(learner_id, runs, spans)
        return out

    def _redact(self, learner_id, runs, spans) -> int:
        n = 0
        for run_id, sid in runs:
            if not run_id or self.s.learner_of(sid) != learner_id: continue
            for mid, role, content in self.s.r.q("SELECT msg_id, role, content FROM messages WHERE session_id=? AND run_id=?", (sid, run_id)):
                if role == "user":
                    new = content
                    for sp in spans: new = new.replace(sp, "[erased]")
                    if new == content and spans: new = "[erased]"      # span not found verbatim (cleaned text): conservative whole-row redaction
                else: new = "[erased: response referred to erased learner memory]"
                self.s.r.x("UPDATE messages SET content=? WHERE msg_id=?", (new, mid)); n += 1
            self.s.r.x("UPDATE runs SET response_json=? WHERE run_id=? AND session_id=?", (json.dumps({"answer": "[erased]", "erased": True}), run_id, sid))
        return n
