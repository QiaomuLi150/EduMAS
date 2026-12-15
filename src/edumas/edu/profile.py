"""Dynamic learner profile (M23): the typed, governable personalization layer on top of the M22 evidence log. Five dimensions, five different update rules, one database.

  A cognitive state     edu_observations (M22): graded ATTEMPTS only; state is derived at read time.
  B misconception state edu_observations.misconception_id (verified by distractor-matching attempts) + edu_profile_obs dim='hypothesis' (claimed in an explanation; never verified by itself).
  C preference state    edu_profile_obs dim='preference': explicit learner statements; persistent or turn-scoped; a newer persistent statement supersedes an older one (history kept).
  D goal state          edu_profile_obs dim='goal': target concept, exam with optional deadline; expires, never counts as evidence.
  E interaction state   edu_strategy: what the tutor DELIVERED (action, offered item, hint level, style). 'planned' rows are not interaction state; only 'delivered' rows are. The pending
                        exercise, the help already exposed on it (hints / worked solution) and the strategy history are DERIVED from these rows, never stored separately.

Authority: a row is 'learner_stated' (the learner's own explicit words, source-grounded by a verbatim span), 'candidate' (extracted but not applied), or 'derived'. Preferences are never evidence of
mastery; a preference for a style is never evidence that the style helps. Every row has provenance (source event, run, span), an idempotency key (UNIQUE per learner), a status
(active | superseded | deleted) and joins the M22.1 erasure hooks (source-turn erasure tombstones the row; learner erasure deletes it)."""
from __future__ import annotations
import json, time
from ..contracts import new_id
from ..memory.store import OwnershipError

DIMS = ("preference", "goal", "hypothesis")
PREF_KEYS = {"pref.style": ("mathematical", "analogy", "example", "visual", "conceptual"), "pref.depth": ("brief", "detailed"), "pref.answer_policy": ("hint_only", "reveal")}
GOAL_KEYS = ("goal.target", "goal.exam")
HINT_FAMILY = ("progressive_hint", "socratic_question", "misconception_correction", "prerequisite_review")
SOLUTION_ACTIONS = ("worked_example",)
DDL = ["CREATE TABLE IF NOT EXISTS edu_profile_obs(obs_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, dim TEXT NOT NULL, key TEXT NOT NULL, value_json TEXT NOT NULL, scope TEXT NOT NULL, authority TEXT NOT NULL, "
       "concept_id TEXT, item_id TEXT, span TEXT, observed_at DOUBLE PRECISION, valid_until DOUBLE PRECISION, source_event_id TEXT, run_id TEXT, idem_key TEXT NOT NULL, supersedes TEXT, "
       "status TEXT NOT NULL, created_at DOUBLE PRECISION, UNIQUE(learner_id, idem_key))",
       "CREATE INDEX IF NOT EXISTS edu_pobs_learner ON edu_profile_obs(learner_id, dim, key)",
       "CREATE UNIQUE INDEX IF NOT EXISTS edu_pobs_one_active ON edu_profile_obs(learner_id, dim, key) WHERE status='active' AND scope='persistent' AND dim IN ('preference','goal')",      # M23: one active persistent preference / goal per key
       "CREATE TABLE IF NOT EXISTS edu_strategy(strat_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, session_id TEXT, run_id TEXT, observed_at DOUBLE PRECISION, action TEXT NOT NULL, concept_id TEXT, item_id TEXT, "
       "offered_item TEXT, hint_level INTEGER, style TEXT, reasons_json TEXT, evidence_json TEXT, state_digest TEXT, source_event_id TEXT, idem_key TEXT NOT NULL, status TEXT NOT NULL, created_at DOUBLE PRECISION, "
       "UNIQUE(learner_id, idem_key))",
       "CREATE INDEX IF NOT EXISTS edu_strat_learner ON edu_strategy(learner_id, session_id, observed_at)"]
PCOLS = "obs_id, learner_id, dim, key, value_json, scope, authority, concept_id, item_id, span, observed_at, valid_until, source_event_id, run_id, idem_key, supersedes, status, created_at"
PKEYS = [c.strip() for c in PCOLS.split(",")]
SCOLS = "strat_id, learner_id, session_id, run_id, observed_at, action, concept_id, item_id, offered_item, hint_level, style, reasons_json, evidence_json, state_digest, source_event_id, idem_key, status, created_at"
SKEYS = [c.strip() for c in SCOLS.split(",")]


def _prow(r) -> dict:
    d = dict(zip(PKEYS, r)); d["value"] = json.loads(d.pop("value_json") or "null"); return d


def _srow(r) -> dict:
    d = dict(zip(SKEYS, r)); d["reasons"] = json.loads(d.pop("reasons_json") or "[]"); d["evidence"] = json.loads(d.pop("evidence_json") or "[]"); return d


class ProfileStore:
    def __init__(self, edu):
        self.e, self.m, self.r, self.cur = edu, edu.m, edu.r, edu.cur; self.course = None; self.migrate()

    def for_course(self, course: str) -> "ProfileStore":
        """Course-bound reads. Preferences: this turn > this course ('pref.style@<course>') > global ('pref.style') > none. Goals, claims, strategies and the pending exercise are limited to the course."""
        import copy
        v = copy.copy(self); v.e = self.e.for_course(course); v.cur = v.e.cur; v.course = course; return v

    def migrate(self):
        with self.r.tx():
            for d in DDL: self.r.x(d)

    # ------------------------------------------------------------------ writes
    def record(self, learner_id: str, *, dim: str, key: str, value, scope: str = "persistent", authority: str = "learner_stated", concept_id: str | None = None, item_id: str | None = None, span: str | None = None,
               observed_at: float | None = None, valid_until: float | None = None, source_event_id: str | None = None, run_id: str | None = None, idem_key: str, actor=None) -> dict:
        """Idempotent. A persistent preference / goal with the same key supersedes the active one (the older row stays, status 'superseded'). Turn-scoped rows never supersede anything."""
        self.m._auth(actor, learner_id, "write")
        if dim not in DIMS: return {"action": "rejected", "reason": "unknown_dimension"}
        if dim == "preference":
            v = (value or {}).get("value"); av = (value or {}).get("avoid") or []
            base, at, crs = key.partition("@")
            if at and crs not in self.cur.courses: return {"action": "rejected", "reason": "unknown_course"}
            if base not in PREF_KEYS or (v is None and not av) or (v is not None and v not in PREF_KEYS[base]) or any(a not in PREF_KEYS[base] for a in av): return {"action": "rejected", "reason": "unknown_preference"}
        if dim == "goal" and key not in GOAL_KEYS: return {"action": "rejected", "reason": "unknown_goal"}
        if scope not in ("persistent", "turn", "session"): return {"action": "rejected", "reason": "unknown_scope"}
        if authority not in ("learner_stated", "candidate", "derived"): return {"action": "rejected", "reason": "unknown_authority"}
        if dim in ("preference", "goal") and authority != "learner_stated": return {"action": "rejected", "reason": "preferences_and_goals_need_the_learners_own_statement"}
        if not span: return {"action": "rejected", "reason": "source_span_required"}      # source-grounded: a profile row without a verbatim span cannot be inspected or defended
        if source_event_id is not None:
            ev = self.r.q("SELECT learner_id FROM mem_events WHERE event_id=?", (source_event_id,))
            if not ev or ev[0][0] != learner_id: raise OwnershipError("source event not owned by learner")
        with self.r.tx():
            self.m.lock_index_owner(learner_id)      # same lock, same order (learner first) as publication and erasure
            old = self.r.q("SELECT obs_id, status FROM edu_profile_obs WHERE learner_id=? AND idem_key=?", (learner_id, idem_key))
            if old: return {"action": "duplicate", "obs_id": old[0][0], "status": old[0][1]}
            sup = None
            if scope == "persistent" and dim in ("preference", "goal"):
                if self.r.backend == "postgres": self.r.x("SELECT pg_advisory_xact_lock(hashtext(?))", (f"{learner_id}:{dim}:{key}",))      # concurrent updates of the same key serialise; the unique index is the backstop
                prev = self.r.q("SELECT obs_id FROM edu_profile_obs WHERE learner_id=? AND dim=? AND key=? AND scope='persistent' AND status='active' ORDER BY observed_at DESC, created_at DESC", (learner_id, dim, key))
                for (pid,) in prev: self.r.x("UPDATE edu_profile_obs SET status='superseded' WHERE obs_id=? AND learner_id=?", (pid, learner_id)); sup = sup or pid
            oid = new_id("ep")
            n = self.r.x(f"INSERT INTO edu_profile_obs({PCOLS}) VALUES({','.join('?' * len(PKEYS))}) ON CONFLICT (learner_id, idem_key) DO NOTHING", (oid, learner_id, dim, key, json.dumps(value, sort_keys=True), scope, authority, concept_id, item_id, (span or "")[:240], observed_at, valid_until,
                                                                                                  source_event_id, run_id, idem_key, sup, "active", time.time())).rowcount
            if n == 0: old = self.r.q("SELECT obs_id, status FROM edu_profile_obs WHERE learner_id=? AND idem_key=?", (learner_id, idem_key)); return {"action": "duplicate", "obs_id": old[0][0], "status": old[0][1]}
        return {"action": "recorded", "obs_id": oid, "supersedes": sup}

    def remove(self, learner_id: str, obs_id: str, actor=None) -> bool:
        """Learner-initiated removal of a profile row; if it superseded an older persistent row, that older row becomes the active one again (the learner removed the correction, not the history)."""
        self.m._auth(actor, learner_id, "erase_item")
        with self.r.tx():
            self.m.lock_index_owner(learner_id)
            row = self.r.q("SELECT supersedes, status, dim, key, scope FROM edu_profile_obs WHERE obs_id=? AND learner_id=?", (obs_id, learner_id))
            if not row or row[0][1] == "deleted": return False
            self.r.x("UPDATE edu_profile_obs SET status='deleted', value_json='null', span=NULL WHERE obs_id=? AND learner_id=?", (obs_id, learner_id))
            if row[0][1] == "active" and row[0][0]:
                self.r.x("UPDATE edu_profile_obs SET status='active' WHERE obs_id=? AND learner_id=? AND status='superseded'", (row[0][0], learner_id))
        return True

    def correct_preference(self, learner_id: str, key: str, value: str, now: float, actor=None) -> dict:
        """Explicit inspection-UI correction: records a new persistent learner-stated row (span = the correction itself)."""
        return self.record(learner_id, dim="preference", key=key, value={"value": value}, scope="persistent", span=f"(corrected in profile) {key}={value}", observed_at=now, idem_key=f"ui:{key}:{value}:{now}", actor=actor)

    def log_strategy(self, learner_id: str, *, session_id: str | None, run_id: str | None, observed_at: float, action: str, concept_id: str | None, item_id: str | None, offered_item: str | None,
                     hint_level: int | None, style: str | None, reasons: list, evidence: list, state_digest: str | None, idem_key: str, source_event_id: str | None = None, actor=None) -> dict:
        self.m._auth(actor, learner_id, "write")
        with self.r.tx():
            old = self.r.q("SELECT strat_id, status FROM edu_strategy WHERE learner_id=? AND idem_key=?", (learner_id, idem_key))
            if old: return {"action": "duplicate", "strat_id": old[0][0], "status": old[0][1]}
            sid = new_id("es")
            n = self.r.x(f"INSERT INTO edu_strategy({SCOLS}) VALUES({','.join('?' * len(SKEYS))}) ON CONFLICT (learner_id, idem_key) DO NOTHING", (sid, learner_id, session_id, run_id, observed_at + 1e-3, action, concept_id, item_id, offered_item, hint_level, style, json.dumps(reasons), json.dumps(evidence),
                                                                                                  state_digest, source_event_id, idem_key, "planned", time.time())).rowcount
            if n == 0: old = self.r.q("SELECT strat_id, status FROM edu_strategy WHERE learner_id=? AND idem_key=?", (learner_id, idem_key)); return {"action": "duplicate", "strat_id": old[0][0], "status": old[0][1]}
        return {"action": "recorded", "strat_id": sid}

    def mark_delivered(self, learner_id: str, run_id: str, in_tx: bool = False) -> int:
        """Called when the reply is PUBLISHED (same transaction as the publication in the durable path). A planned strategy whose reply never reached the learner is not interaction state."""
        def go(): return self.r.x("UPDATE edu_strategy SET status='delivered' WHERE learner_id=? AND run_id=? AND status='planned'", (learner_id, run_id)).rowcount
        if in_tx: return go()
        with self.r.tx(): return go()

    # ------------------------------------------------------------------ reads
    def rows(self, learner_id: str, dim: str | None = None, statuses=("active",), actor=None) -> list[dict]:
        self.m._auth(actor, learner_id, "read")
        q = f"SELECT {PCOLS} FROM edu_profile_obs WHERE learner_id=? AND status IN ({','.join('?' * len(statuses))})" + (" AND dim=?" if dim else "")
        out = [_prow(r) for r in self.r.q(q, (learner_id, *statuses, *([dim] if dim else [])))]
        return sorted(out, key=lambda o: (o["observed_at"] if o["observed_at"] is not None else 0.0, o["created_at"] or 0.0, o["obs_id"]))

    def preferences(self, learner_id: str, now: float | None = None, run_id: str | None = None, actor=None) -> dict:
        """Effective preferences. Precedence: this turn's explicit statement (scope 'turn' with run_id == this run) > the newest active persistent statement > nothing. Never inferred from outcomes."""
        eff, hist = {}, []
        for o in self.rows(learner_id, "preference", ("active", "superseded"), actor):
            hist.append({k: o[k] for k in ("obs_id", "key", "value", "scope", "status", "observed_at", "span", "run_id", "source_event_id")})
        for o in self.rows(learner_id, "preference", ("active",), actor):
            if o["valid_until"] is not None and now is not None and now > o["valid_until"]: continue
            if o["scope"] == "turn" and (run_id is None or o["run_id"] != run_id): continue
            key, at, crs = o["key"].partition("@")
            if at and crs != self.course: continue      # another course's preference never applies here
            cur = eff.get(key); rank = (1 if o["scope"] == "turn" else 0, 1 if at else 0, o["observed_at"] or 0.0, o["created_at"] or 0.0)
            if cur is None or rank >= cur["_rank"]: eff[key] = {"value": o["value"].get("value"), "avoid": o["value"].get("avoid", []), "scope": o["scope"], "course": crs or None, "obs_id": o["obs_id"], "span": o["span"], "_rank": rank}
        for v in eff.values(): v.pop("_rank")
        return {"effective": eff, "history": hist}

    def goals(self, learner_id: str, now: float | None = None, actor=None) -> list[dict]:
        out = []
        for o in self.rows(learner_id, "goal", ("active",), actor):
            if self.course is not None and o["concept_id"] is not None and o["concept_id"] not in self.cur.scope: continue
            expired = bool(o["valid_until"] is not None and now is not None and now > o["valid_until"])
            out.append({"obs_id": o["obs_id"], "key": o["key"], "value": o["value"], "concept": o["concept_id"], "deadline": o["valid_until"], "expired": expired, "span": o["span"]})
        return out

    def hypotheses(self, learner_id: str, actor=None) -> list[dict]:
        """Misconceptions CLAIMED in the learner's own explanations. Never mastery evidence, never 'supported' by themselves; verified only if graded attempts show the same misconception."""
        verified = {m["id"]: m for m in self.e.misconceptions(learner_id, None, actor)}
        by: dict = {}
        for o in self.rows(learner_id, "hypothesis", ("active",), actor):
            mid = o["value"].get("misconception"); d = by.setdefault(mid, {"id": mid, "claims": [], "distinct_turns": set()})
            d["claims"].append({"obs_id": o["obs_id"], "span": o["span"]}); d["distinct_turns"].add(o["source_event_id"] or o["run_id"] or o["obs_id"])
        return [{"id": k, "name": self.cur.misconceptions[k]["name"], "claims": v["claims"], "distinct_turns": len(v["distinct_turns"]), "verified_by_attempts": (verified.get(k) or {}).get("status"),
                 "status": "claimed_in_explanation" if k not in verified else "verified:" + verified[k]["status"]} for k, v in sorted(by.items()) if k in self.cur.misconceptions]

    def strategies(self, learner_id: str, session_id: str | None = None, delivered_only: bool = True, actor=None) -> list[dict]:
        self.m._auth(actor, learner_id, "read")
        q = f"SELECT {SCOLS} FROM edu_strategy WHERE learner_id=? AND status IN ({'?,?' if not delivered_only else '?'})" + (" AND session_id=?" if session_id else "")
        st = ("delivered",) if delivered_only else ("delivered", "planned")
        out = [_srow(r) for r in self.r.q(q, (learner_id, *st, *([session_id] if session_id else [])))]
        if self.course is not None:
            inside = set(self.cur.scope); out = [s for s in out if s["concept_id"] is None or s["concept_id"] in inside]
        return sorted(out, key=lambda s: (s["observed_at"] or 0.0, s["created_at"] or 0.0, s["strat_id"]))

    def pending(self, learner_id: str, session_id: str | None, actor=None) -> dict | None:
        """The exercise the tutor most recently DELIVERED for the learner to answer and that has no attempt recorded since: {item_id, concept, offered_at, hints_used, solution_shown, since_run}.
        Exposure counts delivered hint-family replies (and worked examples) on that item since it was first offered in this session."""
        rows = self.strategies(learner_id, session_id, True, actor)
        if not rows: return None
        obs = [o for o in self.e.observations(learner_id, None, actor) if o["kind"] in ("attempt", "correction") and o["item_id"]]
        for s in reversed(rows):
            item = s["offered_item"] if s["offered_item"] in self.cur.items else (s["item_id"] if s["action"] in HINT_FAMILY + SOLUTION_ACTIONS and s["item_id"] in self.cur.items else None)
            if item is None: continue      # an explanation or acknowledgement with no exercise attached does not change what is pending
            if any(o["item_id"] == item and (o["observed_at"] or 0.0) > (s["observed_at"] or 0.0) for o in obs): return None      # the newest exercise already has an attempt: nothing is pending
            return {"item_id": item, "concept": self.cur.items[item].concept, "offered_at": s["observed_at"], **self.exposure(learner_id, session_id, item, actor), "since_run": s["run_id"]}
        return None

    def exposure(self, learner_id: str, session_id: str | None, item_id: str, actor=None) -> dict:
        rows = [s for s in self.strategies(learner_id, session_id, True, actor) if s["item_id"] == item_id or s["offered_item"] == item_id]
        hints = sum(1 for s in rows if s["action"] in HINT_FAMILY and s["item_id"] == item_id); shown = any(s["action"] in SOLUTION_ACTIONS and s["item_id"] == item_id for s in rows)
        return {"hints_used": hints, "solution_shown": shown, "assistance": "explained" if shown else ("hinted" if hints else "independent")}

    # ------------------------------------------------------------------ inspection (Phase I 4.5)
    def profile(self, learner_id: str, now: float | None = None, run_id: str | None = None, session_id: str | None = None, actor=None) -> dict:
        """Everything the system 'believes' about the learner, with its evidence, uncertainty and the control each belief offers. Structured and source-grounded; contains no model reasoning."""
        e = self.e; snap = e.snapshot(learner_id, None, now, actor); obs = e.observations(learner_id, None, actor, ("active", "superseded")); by_id = {o["obs_id"]: o for o in obs}
        concepts = []
        for c in self.cur.scope:
            st = snap["states"][c]
            if st["n_eligible"] == 0 and c not in ("phy.kinematics",): pass
            concepts.append({"concept": c, "name": self.cur.names[c], "state": st["state"], "confidence": st["confidence"], "rule": st["rule"], "needs_review": st["needs_review"], "n_independent": st["n_independent"],
                             "n_independent_correct": st["n_independent_correct"], "n_assisted_correct": st["n_assisted_correct"], "hint_dependence": st["hint_dependence"],
                             "evidence": [{"obs_id": i, "item": by_id[i]["item_id"], "outcome": by_id[i]["outcome"], "assistance": by_id[i]["assistance"], "answer": by_id[i]["answer"], "observed_at": by_id[i]["observed_at"], "kind": by_id[i]["kind"]} for i in st["evidence"] if i in by_id],
                             "prerequisite_gaps": [g for g in e.prerequisite_gaps(learner_id, c, now, actor, snap["states"]) if g["gap"] != "none"] if st["n_eligible"] else []})
        prefs = self.preferences(learner_id, now, run_id, actor); pend = self.pending(learner_id, session_id, actor) if session_id else None
        strat = self.strategies(learner_id, None, True, actor)
        return {"learner": learner_id, "state_digest": snap["digest"], "concepts": [c for c in concepts if c["state"] != "unassessed" or c["evidence"]], "misconceptions": [{k: m[k] for k in ("id", "name", "status", "distinct_supporting_items", "supporting", "contradicting")} for m in snap["misconceptions"]],
                "hypotheses_from_explanations": self.hypotheses(learner_id, actor), "preferences": prefs, "goals": self.goals(learner_id, now, actor), "pending_exercise": pend,
                "recent_strategies": [{k: s[k] for k in ("strat_id", "observed_at", "action", "concept_id", "item_id", "offered_item", "hint_level", "style", "reasons", "run_id")} for s in strat[-8:]],
                "controls": {"remove_observation": "EduStore.delete_observation(obs_id)", "correct_observation": "ProfileStore.correct_attempt(obs_id, new_answer)", "set_preference": "ProfileStore.correct_preference(key, value)", "remove_profile_row": "ProfileStore.remove(obs_id)"},
                "notes": ["Self-reports, preferences, goals and explanation-claims never count as mastery.", "Assisted attempts are listed but never establish mastery.", "States are derived from the listed observations at read time."]}

    def correct_attempt(self, learner_id: str, obs_id: str, new_answer: float, now: float, actor=None) -> dict:
        """The learner says an earlier graded attempt was mistyped. The old observation is superseded (kept for history, excluded from state); a 'correction' row carries the regraded answer with the SAME
        assistance. It is not a fresh independent attempt: a correction made after feedback keeps the old row's assistance level, so it cannot manufacture independent mastery."""
        from .assess import grade_attempt, observation_args
        self.m._auth(actor, learner_id, "write")
        old = [o for o in self.e.observations(learner_id, None, actor) if o["obs_id"] == obs_id]
        if not old or not old[0]["item_id"]: return {"action": "rejected", "reason": "no_such_active_attempt"}
        o = old[0]; g = grade_attempt(self.cur, {"item_id": o["item_id"], "answer": float(new_answer), "assistance": o["assistance"], "hints_used": 0, "reasoning": "", "key": None})
        a = observation_args(g, o["observed_at"] if o["observed_at"] is not None else now, o["run_id"], f"corr:{obs_id}:{new_answer}")
        a.update(kind="correction", supersedes=obs_id, source_event_id=o["source_event_id"])
        return self.e.observe(learner_id, actor=actor, **a)

    # ------------------------------------------------------------------ why was this action chosen
    def explain(self, learner_id: str, run_id: str, actor=None) -> dict | None:
        """Concise, source-grounded policy explanation for one tutoring turn. Structured reason codes + the evidence rows that the controller cited; no hidden model reasoning."""
        self.m._auth(actor, learner_id, "read")
        row = self.r.q(f"SELECT {SCOLS} FROM edu_strategy WHERE learner_id=? AND run_id=? AND status<>'deleted'", (learner_id, run_id))
        if not row: return None
        s = _srow(row[0]); obs = {o["obs_id"]: o for o in self.e.observations(learner_id, None, actor, ("active", "superseded", "deleted"))}
        ev = []
        for i in s["evidence"]:
            o = obs.get(i)
            ev.append({"obs_id": i, "status": (o or {}).get("status", "unknown"), "item": (o or {}).get("item_id"), "outcome": (o or {}).get("outcome"), "assistance": (o or {}).get("assistance")} if o else {"obs_id": i, "status": "not_found"})
        return {"run_id": run_id, "action": s["action"], "concept": s["concept_id"], "offered_item": s["offered_item"], "hint_level": s["hint_level"], "style": s["style"], "reasons": s["reasons"], "evidence": ev,
                "stale_evidence": [e["obs_id"] for e in ev if e["status"] in ("deleted", "superseded", "not_found")], "state_digest_at_decision": s["state_digest"]}
