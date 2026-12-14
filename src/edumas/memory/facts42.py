"""M4.2 (EXPERIMENTAL): temporal fact resolution v2 on the same authoritative table (mem_facts). M4.1 behaviour (facts.FactStore) is unchanged.

Identity = learner + entity + ATTRIBUTE, with three closed, testable fact grammars (no general knowledge extraction):
  commitment date      "my physics exam is on Monday", "the essay is due Thursday"          (entity = type + subject; attribute 'date')
  commitment location  "my math quiz is room 201", "the lab is in room 4B"                    (attribute 'location')
  named role           "my lab partner is Alice for physics", "my tutor is Ms Park"         (entity = role + subject; attribute 'person')
Entity matching: same type + subject; or, when the TYPE differs but the subject is the same and exactly one live fact of the same type GROUP and attribute
exists for that subject ("chemistry exam" -> "chemistry final"), the same entity (resolution 'same_subject_group'). Never by text similarity.

Resolution policy (M4.2):
  same value                                   -> reinforcement
  different value, explicit correction cue     -> older SUPERSEDED ('explicit_correction')
  different value, no cue, observed LATER      -> older SUPERSEDED ('later_statement'; the note says no explicit correction was given)
  different value, observed EARLIER than the current fact (out-of-order arrival) -> stored as already SUPERSEDED with valid_until = the next observation
  subject-less correction, one candidate       -> 'single_candidate';  several candidates -> UNCERTAIN 'ambiguous', nothing merged
  attribute-only correction without a value ("actually change the room") -> the single matching fact becomes UNCERTAIN; a note row records the request
"""
from __future__ import annotations
import json, re, time
from .facts import (FactStore, extract_facts, CUE, GROUP, GROUP_WORDS, _fid, _same_value, _day, MARK_SUP, MARK_UNC, MARK_CONF, _SUBJ_STOP)

ROLES = ["lab partner", "study partner", "project partner", "tutor", "teacher", "advisor", "adviser", "coach", "mentor", "supervisor", "instructor"]
_ROLE_RX = "|".join(re.escape(r) for r in ROLES)
ROLE = re.compile(r"\b(?i:my)\s+(?:(?P<s0>[a-z]+)\s+)?(?P<role>(?i:" + _ROLE_RX + r"))(?:\s+for\s+(?P<s1>[a-z]+))?\s+(?i:is|will be|is now|has become)\s+(?P<name>(?:Mr|Ms|Mrs|Dr|Prof)\.?\s+[A-Z][a-z]+|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)(?:\s+(?i:for)\s+(?P<s2>[a-z]+))?")
LOCATION = re.compile(r"\b(?:is\s+)?(?:in\s+|at\s+)?(?P<kw>(?i:lecture hall|room|hall|lab|building))(?:\s+(?i:is\s+now|is|number|no\.?)\s+|\s*#\s*|\s+)"
                      r"(?P<id>[A-Za-z]{0,3}-?\d[A-Za-z0-9-]*|[A-Za-z](?![A-Za-z0-9]))(?![A-Za-z0-9])")   # M4.6: id = holds a digit, or ONE letter; linkers any case, longest first
_loc = lambda lm: f"{lm.group('kw')} {lm.group('id')}"
ATTR_CHANGE = re.compile(r"\b(?:change|changed|move|moved|switch|switched)\s+(?:the\s+)?(?P<attr>room|location|date|day|time)\b", re.I)
ATTR_OF = {"room": "location", "location": "location", "date": "date", "day": "date", "time": "date"}


def _subj(*xs):
    for x in xs:
        if x and x.lower() not in _SUBJ_STOP: return x.lower()
    return None


def extract_facts42(sentence: str) -> list[dict]:
    out = []
    for f in extract_facts(sentence):
        out.append({**f, "attribute": "date"})
    from .facts import ENTITY
    for m in ENTITY.finditer(sentence):      # location attribute of a commitment
        rest = sentence[m.end():]; nxt = ENTITY.search(rest); window = rest[:nxt.start()] if nxt else rest
        lm = LOCATION.search(window)
        if lm and not re.search(r"\b(?:who|what)\b", window, re.I):
            from .facts import _subj as fsubj
            out.append({"type": m.group("type").lower(), "subject": fsubj(m.group("np")), "attribute": "location", "value": _loc(lm).lower(), "value_text": _loc(lm),
                        "cue": bool(CUE.search(sentence)), "span": (m.start(), m.end() + lm.end()), "prior": None, "relative": False, "retract": False})
    for m in ROLE.finditer(sentence):
        out.append({"type": m.group("role").lower(), "subject": _subj(m.group("s0"), m.group("s1"), m.group("s2")), "attribute": "person", "value": m.group("name").lower(),
                    "value_text": m.group("name"), "cue": bool(CUE.search(sentence)), "span": (m.start(), m.end()), "prior": None, "relative": False, "retract": False})
    if not out:
        a = ATTR_CHANGE.search(sentence)
        if a and CUE.search(sentence) or (a and re.match(r"^\s*(?:please\s+)?(?:actually\s+)?change\b", sentence, re.I)):
            out.append({"type": None, "subject": None, "attribute": ATTR_OF[a.group("attr").lower()], "value": None, "value_text": None, "cue": True, "span": (0, 0), "prior": None,
                        "relative": False, "retract": False, "attr_change": True})
    return out


class FactStore42(FactStore):
    _extract = staticmethod(extract_facts42)      # grammar set (extended by subclasses; resolution is shared)
    HISTORY_PER_ENTITY = 3      # historical queries render at most this many superseded values per entity (newest first); the rest stay queryable by as-of

    def __init__(self, store):
        super().__init__(store)
        with self.s.r.tx(): self.s.r.x("CREATE INDEX IF NOT EXISTS mem_facts_entity ON mem_facts(learner_id, attribute, ftype, subject, status, observed_at)")

    def ingest(self, learner_id, event_id, idx, sentence, ts) -> list[dict]:
        res = []
        for j, f in enumerate(self._extract(sentence)):
            fid = _fid(learner_id, event_id, idx, j)
            if self.s.r.q("SELECT 1 FROM mem_facts WHERE fact_id=?", (fid,)): res.append({"fact_id": fid, "span": f["span"], "action": "exists"}); continue
            with self.s.r.tx():
                self.s.lock_index_owner(learner_id)      # serialise fact resolution with deletion / correction for this learner
                from .temporal42 import fenced
                if fenced(self.s, learner_id, event_id): res.append({"fact_id": fid, "span": (0, 0), "action": "fenced"}); continue
                act = self._resolve42(learner_id, fid, f, event_id, idx, sentence, ts)
            res.append({"fact_id": fid, "span": f["span"], "action": act})
        return res

    def _insert(self, fid, learner_id, f, event_id, idx, sentence, ts, status, resolution, relation, valid_until=None, superseded_by=None):
        from .facts import COLS
        a, b = f["span"]
        self.s.r.x(f"INSERT INTO mem_facts({','.join(COLS)}) VALUES({','.join('?' * len(COLS))})",
                   (fid, learner_id, f["type"] or "?", GROUP.get(f["type"] or "", "role" if f.get("attribute") == "person" else None), f["subject"], f.get("attribute", "date"), f["value"], f["value_text"],
                    event_id, idx, sentence[a:b] if b > a else None, ts, ts, valid_until, status, superseded_by, resolution, json.dumps(relation, sort_keys=True), 1, time.time()))

    def _entity(self, learner_id, f, ts):
        """Bounded, learner- and fact-key-specific reads (indexed): the LIVE rows of this entity+attribute, plus the single earliest LATER observation
        (out-of-order check). Never the whole history: per-write cost does not grow with the number of past corrections."""
        attr = f.get("attribute", "date"); subj = f["subject"] or ""
        live = self._rows("WHERE learner_id=? AND attribute=? AND ftype=? AND COALESCE(subject,'')=? AND status IN ('active','uncertain') ORDER BY observed_at", (learner_id, attr, f["type"], subj))
        if not live and f["subject"] and f["type"]:      # same subject, same type group, a different type word ("exam" vs "final")
            grp = GROUP.get(f["type"]) or ("role" if attr == "person" else None)
            cand = self._rows("WHERE learner_id=? AND attribute=? AND subject=? AND fgroup=? AND status IN ('active','uncertain') ORDER BY observed_at", (learner_id, attr, f["subject"], grp)) if grp else []
            if len({x["ftype"] for x in cand}) == 1: live = cand; f["_group_match"] = True; f["_type_for_later"] = cand[0]["ftype"]
        later = self._rows("WHERE learner_id=? AND attribute=? AND ftype=? AND COALESCE(subject,'')=? AND status IN ('active','uncertain','superseded') AND observed_at>? ORDER BY observed_at LIMIT 1",
                           (learner_id, attr, f.get("_type_for_later", f["type"]), subj, ts))
        return live, later

    def _resolve42(self, learner_id, fid, f, event_id, idx, sentence, ts) -> str:
        if f.get("attr_change"):
            rows = self._rows("WHERE learner_id=? AND attribute=? AND status IN ('active','uncertain') AND observed_at<=?", (learner_id, f["attribute"], ts))
            for x in rows: self._mark(x["fact_id"], "uncertain", None, None, ambiguous=fid)
            self._insert(fid, learner_id, {**f, "type": rows[0]["ftype"] if len(rows) == 1 else None, "subject": rows[0]["subject"] if len(rows) == 1 else None},
                         event_id, idx, sentence, ts, "uncertain", "change_requested_no_value" if len(rows) == 1 else "change_requested_ambiguous", {"targets": [x["fact_id"] for x in rows]})
            return "change_requested"
        if f.get("retract"):
            return self._resolve(learner_id, fid, f, event_id, idx, sentence, ts)      # M4.1 rules for date retractions
        if not f["subject"] and f.get("cue"):      # subject-less correction: resolve against live facts of the same type AND attribute only
            live = self._rows("WHERE learner_id=? AND ftype=? AND attribute=? AND status IN ('active','uncertain') AND observed_at<=? ORDER BY observed_at", (learner_id, f["type"], f.get("attribute", "date"), ts))
            if not live: self._insert(fid, learner_id, f, event_id, idx, sentence, ts, "active", "new_no_subject", {}); return "new"
            if len(live) == 1:
                self._mark(live[0]["fact_id"], "superseded", ts, fid)
                self._insert(fid, learner_id, {**f, "subject": live[0]["subject"]}, event_id, idx, sentence, ts, "active", "single_candidate", {"supersedes": [live[0]["fact_id"]]}); return "superseded"
            for x in live: self._mark(x["fact_id"], "uncertain", None, None, ambiguous=fid)
            self._insert(fid, learner_id, f, event_id, idx, sentence, ts, "uncertain", "ambiguous", {"candidates": [x["fact_id"] for x in live]}); return "ambiguous"
        live, later = self._entity(learner_id, f, ts)
        if not live and not later:
            self._insert(fid, learner_id, f, event_id, idx, sentence, ts, "uncertain" if f.get("relative") else "active", "new" + ("_relative_date" if f.get("relative") else ""), {})
            return "new"
        cur = [x for x in live if (x["observed_at"] or 0) <= ts]
        if later:      # out-of-order arrival: this statement was made BEFORE an already-known one
            nxt = later[0]
            if nxt["value"] and f["value"] and _same_value(nxt["value"], f["value"]): self.s.r.x("UPDATE mem_facts SET supports=supports+1 WHERE fact_id=?", (nxt["fact_id"],)); return "reinforced_out_of_order"
            for x in cur: self._mark(x["fact_id"], "superseded", ts, fid)      # an even older current value is superseded by this (older-than-latest) statement
            self._insert(fid, learner_id, f, event_id, idx, sentence, ts, "superseded", "out_of_order", {"superseded_by_later": [nxt["fact_id"]]}, valid_until=nxt["observed_at"], superseded_by=nxt["fact_id"])
            return "out_of_order"
        same = live
        last = cur[-1] if cur else same[-1]
        if last["value"] and f["value"] and _same_value(last["value"], f["value"]) and not f.get("cue"):
            self.s.r.x("UPDATE mem_facts SET supports=supports+1 WHERE fact_id=?", (last["fact_id"],)); return "reinforced"
        why = "explicit_correction" if (f.get("cue") or (f.get("prior") and last["value"] and _same_value(last["value"], f["prior"]))) else "later_statement"
        if f.get("_group_match"): why += "+same_subject_group"
        for x in cur: self._mark(x["fact_id"], "superseded", ts, fid)
        self._insert(fid, learner_id, f, event_id, idx, sentence, ts, "active", why, {"supersedes": [x["fact_id"] for x in cur]}); return "superseded"

    def select(self, learner_id, query: str, as_of=None, historical=False, since=None) -> dict:
        """As M4.1, with the status predicate pushed into SQL (indexed) for current-state queries."""
        sts = ("active", "uncertain") if (as_of is None and not historical) else ("active", "uncertain", "superseded")
        ph = ",".join("?" * len(sts))
        rows = self._rows(f"WHERE learner_id=? AND status IN ({ph}) ORDER BY observed_at, fact_id", (learner_id, *sts))
        if as_of is not None: rows = [r for r in rows if (r["valid_from"] or 0) <= as_of and (r["valid_until"] is None or r["valid_until"] > as_of) and (since is None or (r["observed_at"] or 0) >= since)]
        elif since is not None: rows = [r for r in rows if (r["observed_at"] or 0) >= since]
        if as_of is None and historical:      # bounded history per entity
            keep, seen = [], {}
            for r in sorted(rows, key=lambda r: -(r["observed_at"] or 0)):
                if r["status"] != "superseded": keep.append(r); continue
                k = (r["ftype"], r["subject"], r["attribute"]); seen[k] = seen.get(k, 0) + 1
                if seen[k] <= self.HISTORY_PER_ENTITY: keep.append(r)
            rows = sorted(keep, key=lambda r: r["observed_at"] or 0)
        q = set(re.findall(r"[a-z]+", (query or "").lower()))
        subj_hit = {r["fact_id"] for r in rows if r["subject"] and set(r["subject"].split()) <= q}
        def rel(r):
            if r["fact_id"] in subj_hit: return 2
            if subj_hit and r["subject"]: return 0
            t = r["ftype"]; tw = {t, t + "s", *t.split()}
            if tw & q: return 1
            if r["attribute"] == "value" and r["subject"] and {w for w in r["subject"].split() if len(w) >= 4} & q: return 1      # generic attribute (M4.3)
            if r["attribute"] == "location" and q & {"where", "room", "location"} and (tw & q or not subj_hit): return 1
            if q & GROUP_WORDS.get(r["fgroup"] or "", set()): return 1
            return 0
        sel = [r for r in rows if rel(r) > 0]
        return {"facts": sel, "considered": len(rows), "dropped_irrelevant": len(rows) - len(sel)}


def render_facts42(rows: list[dict]) -> list[str]:
    out = []
    for r in sorted(rows, key=lambda r: r["observed_at"] or 0):
        ent = r["subject"] if r["ftype"] == "attribute" else f"{r['subject'] + ' ' if r['subject'] else ''}{r['ftype'] if r['ftype'] != '?' else 'commitment'}"
        attr = {"date": "", "location": " location", "person": "", "value": ""}.get(r["attribute"] or "date", "")
        val = r["value_text"] or "?"; res = r["resolution"] or ""
        if r["status"] == "superseded":
            note = f" ({MARK_SUP} on {_day(r['valid_until'])}: not current)" if r["valid_until"] else f" ({MARK_SUP}: not current)"
            out.append(f"- [{_day(r['observed_at'])} F:{r['fact_id']}] {ent}{attr} was stated as {val}{note}"); continue
        if res.startswith("change_requested"):
            out.append(f"- [{_day(r['observed_at'])} F:{r['fact_id']}] {ent}{' ' + r['attribute'] if r['attribute'] else ''}: learner asked to change it; new value not given ({MARK_UNC})"); continue
        if res.startswith("retraction"):
            out.append(f"- [{_day(r['observed_at'])} F:{r['fact_id']}] {ent}: learner said it is no longer on the stated date" + ("" if r["status"] == "active" else f" ({MARK_UNC}: which one is unclear)")); continue
        rel = json.loads(r["relation_json"] or "{}"); notes = []
        if r["status"] == "uncertain":
            if res == "ambiguous": notes.append(f"{MARK_UNC}: the learner did not say which {r['ftype']} this refers to")
            elif rel.get("possibly_updated_by"): notes.append(f"{MARK_UNC}: a later statement may have changed this; ask the learner to confirm")
            elif res.endswith("relative_date"): notes.append(f"{MARK_UNC}: relative date as stated on {_day(r['observed_at'])}")
            else: notes.append(MARK_UNC)
        if res.startswith("later_statement"): notes.append("latest statement; an earlier one differed and no explicit correction was given")
        elif res.startswith("explicit_correction") or res == "single_candidate": notes.append("updated by the learner" + ("; identity inferred: the only one on record" if res == "single_candidate" else ""))
        if r["supports"] > 1: notes.append(f"stated {r['supports']} times")
        sep = " is " if r["attribute"] == "person" else ": "
        out.append(f"- [{_day(r['observed_at'])} F:{r['fact_id']}] {ent}{attr}{sep}{val}" + (f" ({'; '.join(notes)})" if notes else ""))
    return out
