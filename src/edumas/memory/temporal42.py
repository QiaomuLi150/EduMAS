"""M4.2 (EXPERIMENTAL, disabled unless EDUMAS_M42=1 and memory=m42): lifecycle-aware hybrid memory.

Differences from M4.1 (temporal41.TemporalEpisodic), each attributable:
  durability   episodes + outbox rows commit in ONE transaction; vectors only through EpisodicIndex (fenced intents, version-specific points, retry, repair)
  facts        facts42.FactStore42 (attribute-aware identity, same-subject type groups, out-of-order observations, later-statement supersession)
  directives   directives2 typed grammar (mood, clause-scoped negation, context-anchored lexicon)
  de-dup       near-duplicates collapse only when their DISTINGUISHING SIGNATURE (dates, numbers, capitalised names, weekdays, months) is equal
  reads        one batched authoritative query validates candidates (status, version, owner, fact status) instead of N+1
No model call; one encoder request per turn at sync time and one per episodic query, as M4/M4.1."""
from __future__ import annotations
import hashlib, os, re, time
from .episodic import norm, _jacc
from .temporal41 import TemporalEpisodic, split41, _cut, _content_words
from .facts42 import FactStore42, ROLE
from .episodic_index import EpisodicIndex, pid

_SIG = re.compile(r"\b(?:\d+(?:[.,:]\d+)*(?:st|nd|rd|th)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*|today|tomorrow|yesterday)\b", re.I)


def fenced(store, learner_id, event_id) -> bool:
    """True when a write derived from `event_id` must not commit: the source turn no longer exists for this learner (deleted interaction / session) or the
    learner has an erasure tombstone (erasure is terminal for the learner id, as in IndexIntents.authorized). Caller holds the owner lock in its transaction."""
    if store.erasure_state(learner_id) is not None: return True
    return not store.r.q("SELECT 1 FROM mem_events WHERE event_id=? AND learner_id=?", (event_id, learner_id))


_CLAUSE_SPLIT = re.compile(r"\s*(?:[,;]|\band\b|\bbut\b|\bwhile\b|\balso\b|\bplus\b)\s*", re.I)
_INDEPENDENT = re.compile(r"^(?:my|our|the|i|we|this|that|it|there)\b.*\b(?:is|are|was|were|am|has|have|had|will|starts?|opens?|closes?|moved|ends?|meets?|due|keep|get|got)\b", re.I)


def independent_residual(body: str) -> str:
    """What is left of a mixed sentence after the structured span(s) were cut: only clauses with their own subject and verb are kept ("my chemistry lab is on
    Thursday"); the preference's own complement ("when you explain things", "explanations with diagrams") is not an independent statement."""
    keep = [c.strip(" .") for c in _CLAUSE_SPLIT.split(body or "") if c and _INDEPENDENT.search(c.strip()) and _content_words(c) >= 2]
    return "; ".join(keep)


def signature(text: str) -> tuple:
    """Distinguishing tokens two statements must share before they may be treated as near-duplicates."""
    caps = re.findall(r"(?<!^)(?<![.!?]\s)\b[A-Z][a-z]+\b", text or "")
    return tuple(sorted({m.lower() for m in _SIG.findall(text or "")} | {c.lower() for c in caps}))


class TemporalEpisodic42(TemporalEpisodic):
    def __init__(self, store, llm, client=None, url: str = "", collection: str | None = None):
        super().__init__(store, llm, client=client, url=url, collection=collection or "edumas3_episodes42_v1")
        self.facts = FactStore42(store)
        self.index = EpisodicIndex(store, llm, self.c, self.col)

    def exists(self): return self.index.exists()

    async def add_turn(self, learner_id: str, event_id: str, text: str, ts: float, actor=None) -> int:
        from .extract import _PC
        from . import directives2 as D2
        self.s._auth(actor, learner_id, "write_episode")
        if ts is None: return 0      # M4.7: an UNDATED turn (observation time unknown) is never indexed; it stays raw attributed history in mem_events
        revoked = self.revoke(learner_id, D2.persistent_revocations(text), event_id, ts, fence=fenced)
        rows = []
        for e in split41(text, protect_abbrev=getattr(self, "protect_abbrev", False)):
            if e["cls"] == "temporary" and D2.turn_directive(e["sentence"]): continue
            eid = "ep_" + hashlib.sha256(f"{learner_id}|{event_id}|{e['i']}".encode()).hexdigest()[:16]
            if self.s.r.q("SELECT 1 FROM mem_episodes WHERE episode_id=?", (eid,)): continue      # idempotent: the outbox row committed with it carries the index work
            role_own = e["cls"] == "other_person" and bool(ROLE.match(e["sentence"].strip()))      # "My tutor is Ms Grant" is the learner's own fact (the shared guard flags 'tutor')
            fres = self.facts.ingest(learner_id, event_id, e["i"], e["sentence"], ts) if (e["fact_eligible"] or role_own) else []
            spans = [e["sentence"][a:b] for a, b in (f["span"] for f in fres) if b > a]
            body = e["sentence"]
            if e["pref_key"]:
                for rx, kk, _ in _PC:
                    if kk == e["pref_key"]: body = rx.sub(" ", body)
            body = _cut(body, spans) if (spans or e["pref_key"]) else body.strip()
            rev_here = [p for p in revoked if p in D2.persistent_revocations(e["sentence"])]
            if rev_here: body = ""; e["pref_key"], e["pref_value"] = rev_here[0][0], "revoked:" + rev_here[0][1]
            if spans or e["pref_key"]: body = independent_residual(body)      # M4.2: keep only INDEPENDENT clauses of a mixed sentence (ATG M17-C control 1)
            elif not (spans or e["pref_key"]) and len(e["sentence"].split()) < 3: continue
            fid = next((f["fact_id"] for f in fres if f["span"][1] > f["span"][0]), None)
            rows.append((eid, e["i"], body, e["pref_key"], e["pref_value"], fid))
        if not rows: return 0
        now = time.time()
        with self.s.r.tx():      # authoritative rows and their index work commit atomically (no vector write here)
            self.s.lock_index_owner(learner_id)
            if fenced(self.s, learner_id, event_id): return 0      # POST-ERASURE WRITE FENCE (re-checked under the owner lock, inside the writing transaction)
            for (eid, i, body, k, v, fid) in rows:
                self.s.r.x("INSERT INTO mem_episodes(episode_id, learner_id, event_id, sent_idx, text, observed_at, status, pref_key, pref_value, norm, created_at, fact_id, version) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (eid, learner_id, event_id, i, body, ts, "active" if body else "attribution", k, v, norm(body), now, fid, 1))
                if body: self.index.enqueue(self.s.r, learner_id, eid, 1, "ep_upsert", now)
        return len(rows)

    async def retrieve42(self, learner_id, query, k=6, over=24, time_scope=None, eff=None, constraint=None, historical=False, now=None, half_life_days=30.0):
        from qdrant_client.models import Filter, FieldCondition, MatchValue, Range
        from . import directives2 as D2
        from .directives import stored_overridden
        empty = {"candidates": [], "dropped": {}, "ranked": [], "sql": 0}
        if not self.index.exists(): return empty      # nothing indexed: no encoder call
        v = (await self.llm.embed([query], purpose="episode_query"))[0]; self.encoder_requests += 1; now = now or time.time()
        must = [FieldCondition(key="learner_id", match=MatchValue(value=learner_id))]; sc = time_scope or {}
        if sc.get("since") is not None or sc.get("until") is not None: must.append(FieldCondition(key="ts", range=Range(gte=sc.get("since"), lte=sc.get("until"))))
        hits = self.c.query_points(self.col, query=v, limit=over, with_payload=True, query_filter=Filter(must=must)).points
        score = {}
        for h in hits:
            if h.payload.get("learner_id") == learner_id: score[(h.payload["episode_id"], h.payload.get("version", 1))] = h.score
        if not score: return empty
        ids = sorted({e for e, _ in score}); ph = ",".join("?" * len(ids))
        rows = self.s.r.q(f"SELECT e.episode_id, COALESCE(e.version,1), e.event_id, e.sent_idx, e.text, e.observed_at, e.norm, f.status FROM mem_episodes e "
                          f"LEFT JOIN mem_facts f ON f.fact_id=e.fact_id AND f.learner_id=e.learner_id "
                          f"WHERE e.learner_id=? AND e.status='active' AND e.text<>'' AND e.episode_id IN ({ph})", (learner_id, *ids))      # ONE authoritative validation
        dropped = {"invalid_deleted_or_stale_version": len(score) - sum(1 for r in rows if (r[0], r[1]) in score), "near_duplicate": 0, "outside_time_scope": 0,
                   "fact_deleted": 0, "fact_superseded": 0, "present_turn_override": 0, "task_constraint": 0}
        cands = []
        for eid, ver, ev, i, text, ts, nm, fst in rows:
            if (eid, ver) not in score: continue
            if ts is None: dropped["undated"] = dropped.get("undated", 0) + 1; continue      # M4.8: legacy undated episode (pre-M4.7 import) is never served
            if sc and ((sc.get("since") is not None and ts < sc["since"]) or (sc.get("until") is not None and ts > sc["until"])): dropped["outside_time_scope"] += 1; continue
            if fst == "deleted": dropped["fact_deleted"] += 1; continue
            if fst == "superseded" and not historical and not sc: dropped["fact_superseded"] += 1; continue
            dims = D2.episode_dimensions(text)
            if eff and any(stored_overridden(eff, kk, vv) for kk, vv in dims): dropped["present_turn_override"] += 1; continue
            if constraint == "hint_only" and ("pref.answer_policy", "reveal") in dims: dropped["task_constraint"] += 1; continue
            age = max(0.0, (now - ts) / 86400.0)
            cands.append({"episode_id": eid, "event_id": ev, "idx": i, "text": text, "ts": ts, "norm": nm, "sig": signature(text), "repeats": 1,
                          "score": round(score[(eid, ver)] + 0.15 * 0.5 ** (age / half_life_days), 6)})
        cands.sort(key=lambda c: (-c["ts"], c["idx"], c["text"])); kept = []      # deterministic across backends (row order of IN-queries is unspecified)
        for c in cands:      # near-duplicates collapse onto the newest ONLY if their distinguishing signature is equal
            d = next((x for x in kept if x["sig"] == c["sig"] and (x["norm"] == c["norm"] or _jacc(x["norm"], c["norm"]) >= 0.8)), None)
            if d: d["repeats"] += 1; d["score"] = max(d["score"], c["score"]); dropped["near_duplicate"] += 1
            else: kept.append(c)
        kept.sort(key=lambda c: (-round(c["score"], 9), -c["ts"], c["idx"], c["text"]))      # content-based ties: ids are random per run
        return {"candidates": kept[:k], "dropped": dropped, "ranked": [c["episode_id"] for c in kept]}
