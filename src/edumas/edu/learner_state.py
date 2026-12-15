"""Educational learner state (M22). One authoritative table of OBSERVATIONS in the existing application database; every estimate is a pure function of the active observations, computed at read time.
Consequences by construction: retries are idempotent (unique idem key), out-of-order arrival changes nothing (ordering is by observation time), deleting a source event or an observation changes every
derived estimate immediately (nothing is cached), and a learner's data never mixes with another learner's (every query is learner-scoped and authorised through the memory store).

What counts as evidence (eligible): a graded ATTEMPT on a curriculum item (outcome correct|incorrect) with an explicit assistance level. What does not: a self-report ("I understand this"), a request for a hint,
an assistant-generated explanation, or a conversational turn. Assisted success is recorded and reported but never counts toward demonstrated mastery. Probabilities are deliberately absent: the states are
ordinal categories with explicit counts and a confidence label.

Rules (RULES documents every parameter; none is fitted to data, all are assumptions):
  unassessed            no eligible attempt
  insufficient_evidence exactly one eligible attempt
  assisted_only         >= 2 eligible attempts but none independent
  struggling            among the last 3 independent attempts at least 2 are incorrect
  demonstrated          the last 2 independent attempts are correct and the correct ones cover >= 2 distinct items
  developing            anything else with at least one independent attempt
  needs_review          overlay on 'demonstrated' when the last independent attempt is older than REVIEW_AFTER_S (a reassessment condition)
Misconceptions: 'hypothesis' = one distinct item supports it; 'supported' = >= 2 distinct items; 'contradicted' = a later independent correct attempt on an item that could have revealed it; 'resolved' = two such
contradictions on distinct items. A wrong answer that matches no known distractor creates NO misconception evidence (it is an unclassified error).
"""
from __future__ import annotations
import hashlib, json, time
from typing import Optional
from ..contracts import new_id
from ..memory.store import OwnershipError

GRADER_VERSION = "edu-grader-1"
RULES = {"last_n_independent": 3, "struggling_incorrect_of_last_n": 2, "demonstrated_last_correct": 2, "demonstrated_min_distinct_items": 2, "REVIEW_AFTER_S": 7 * 86400,
         "confidence_high": {"distinct_items": 4, "independent": 5}, "confidence_medium": {"distinct_items": 2}}
ASSISTANCE = ("independent", "hinted", "explained")
DDL = ["CREATE TABLE IF NOT EXISTS edu_observations(obs_id TEXT PRIMARY KEY, learner_id TEXT NOT NULL, concept_id TEXT NOT NULL, item_id TEXT, kind TEXT NOT NULL, outcome TEXT, assistance TEXT, "
       "misconception_id TEXT, error_type TEXT, answer DOUBLE PRECISION, observed_at DOUBLE PRECISION, source_event_id TEXT, run_id TEXT, idem_key TEXT NOT NULL, supersedes TEXT, status TEXT NOT NULL, "
       "grader_version TEXT, created_at DOUBLE PRECISION, UNIQUE(learner_id, idem_key))",
       "CREATE INDEX IF NOT EXISTS edu_obs_learner ON edu_observations(learner_id, concept_id)",
       "CREATE UNIQUE INDEX IF NOT EXISTS edu_obs_one_successor ON edu_observations(learner_id, supersedes) WHERE supersedes IS NOT NULL"]      # M23: an observation has at most ONE correction (authoritative constraint, not a process-local lock)
COLS = "obs_id, learner_id, concept_id, item_id, kind, outcome, assistance, misconception_id, error_type, answer, observed_at, source_event_id, run_id, idem_key, supersedes, status, grader_version, created_at"
KEYS = [c.strip() for c in COLS.split(",")]


def table_exists(repo, name: str = "edu_observations") -> bool:
    """Side-effect free (a failed SELECT inside a Postgres transaction would abort the caller's erasure transaction)."""
    try:
        if getattr(repo, "backend", "sqlite") == "postgres": return bool(repo.q("SELECT to_regclass(?) IS NOT NULL", (name,))[0][0])
        return bool(repo.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)))
    except Exception: return False


def on_events_deleted(repo, learner_id: str, event_ids) -> int:
    """Called by the memory store / lifecycle inside its erasure transaction: observations sourced from an erased event are erased with it (the answer text is removed; the row stays as a tombstone so a
    replayed idem key cannot recreate it). Estimates recompute from the remaining observations automatically. M23: profile rows (preferences, goals, hypotheses) and strategy rows sourced from the
    same turn are tombstoned too, and a preference this turn superseded becomes the active one again."""
    ids = list(event_ids)
    if not ids: return 0
    n = 0
    if table_exists(repo):
        for eid in ids:
            n += repo.x("UPDATE edu_observations SET status='deleted', answer=NULL, outcome=NULL, misconception_id=NULL, error_type=NULL WHERE learner_id=? AND source_event_id=? AND status<>'deleted'", (learner_id, eid)).rowcount
    if table_exists(repo, "edu_profile_obs"):
        for eid in ids:
            for oid, sup, st in repo.q("SELECT obs_id, supersedes, status FROM edu_profile_obs WHERE learner_id=? AND source_event_id=? AND status<>'deleted'", (learner_id, eid)):
                repo.x("UPDATE edu_profile_obs SET status='deleted', value_json='null', span=NULL WHERE obs_id=? AND learner_id=?", (oid, learner_id)); n += 1
                if sup and st == "active": repo.x("UPDATE edu_profile_obs SET status='active' WHERE obs_id=? AND learner_id=? AND status='superseded'", (sup, learner_id))
    if table_exists(repo, "edu_strategy"):
        for eid in ids:
            n += repo.x("UPDATE edu_strategy SET status='deleted', reasons_json='[]', evidence_json='[]' WHERE learner_id=? AND source_event_id=? AND status<>'deleted'", (learner_id, eid)).rowcount
    from .accept import erase_for_events
    n += erase_for_events(repo, learner_id, ids)      # M23: the accepted durable turn and the request copies held by the durable runtime
    return n


def delete_learner_rows(repo, learner_id: str) -> int:
    from .accept import erase_for_learner
    n = erase_for_learner(repo, learner_id)      # durable request copies first (they are found through the accept rows deleted below)
    n = 0 if False else n
    for t in ("edu_observations", "edu_profile_obs", "edu_strategy", "edu_accept"):
        if table_exists(repo, t): n += repo.x(f"DELETE FROM {t} WHERE learner_id=?", (learner_id,)).rowcount
    return n


class EduStore:
    def __init__(self, memory, curriculum):
        self.m, self.r, self.cur = memory, memory.r, curriculum; self.exclude = frozenset(); self.course = None; self.migrate()

    def for_course(self, course: str) -> "EduStore":
        """The same learner records seen through one course: reads return only that course's concepts. Writes and erasure are unaffected."""
        import copy
        v = copy.copy(self); v.cur = self.cur.view(course); v.course = course; return v

    def view_excluding(self, obs_ids) -> "EduStore":
        """A read-only counterfactual view of the same learner state without the given observations (used by the utility selector: would the instructional decision change without this evidence?)."""
        import copy
        v = copy.copy(self); v.exclude = frozenset(obs_ids); return v

    def migrate(self):
        with self.r.tx():
            for d in DDL: self.r.x(d)

    # ------------------------------------------------------------------ writes
    def observe(self, learner_id: str, *, concept_id: str, kind: str = "attempt", item_id: str | None = None, outcome: str | None = None, assistance: str = "independent", misconception_id: str | None = None,
                error_type: str | None = None, answer: float | None = None, observed_at: float | None = None, source_event_id: str | None = None, run_id: str | None = None, idem_key: str, supersedes: str | None = None,
                actor=None) -> dict:
        self.m._auth(actor, learner_id, "write")
        if concept_id not in self.cur.scope: return {"action": "rejected", "reason": "concept_not_in_scope"}
        if kind not in ("attempt", "self_report", "correction"): return {"action": "rejected", "reason": "unknown_kind"}
        if kind != "self_report" and outcome not in ("correct", "incorrect"): return {"action": "rejected", "reason": "outcome_required"}
        if assistance not in ASSISTANCE: return {"action": "rejected", "reason": "unknown_assistance"}
        if source_event_id is not None:
            ev = self.r.q("SELECT learner_id FROM mem_events WHERE event_id=?", (source_event_id,))
            if not ev or ev[0][0] != learner_id: raise OwnershipError("source event not owned by learner")
        if kind == "self_report": outcome = None      # recorded as a claim, never as evidence
        with self.r.tx():
            self.m.lock_index_owner(learner_id)      # the publication check holds the same row lock: a write is either seen by that check or waits until the reply is committed
            old = self.r.q("SELECT obs_id, status FROM edu_observations WHERE learner_id=? AND idem_key=?", (learner_id, idem_key))
            if old: return {"action": "duplicate", "obs_id": old[0][0], "status": old[0][1]}
            if supersedes:
                tgt = self.r.q("SELECT 1 FROM edu_observations WHERE obs_id=? AND learner_id=? AND status='active'" + (" FOR UPDATE" if self.r.backend == "postgres" else ""), (supersedes, learner_id))      # M23: concurrent corrections serialise on the target row
                if not tgt:
                    old = self.r.q("SELECT obs_id, status FROM edu_observations WHERE learner_id=? AND idem_key=?", (learner_id, idem_key))      # the same correction delivered twice: the loser sees the winner
                    if old: return {"action": "duplicate", "obs_id": old[0][0], "status": old[0][1]}
                    return {"action": "rejected", "reason": "supersedes_target_not_active"}
                self.r.x("UPDATE edu_observations SET status='superseded' WHERE obs_id=? AND learner_id=?", (supersedes, learner_id))
            oid = new_id("eo")
            n = self.r.x(f"INSERT INTO edu_observations({COLS}) VALUES({','.join('?' * len(KEYS))}) ON CONFLICT (learner_id, idem_key) DO NOTHING", (oid, learner_id, concept_id, item_id, kind, outcome, assistance, misconception_id, error_type, answer, observed_at, source_event_id, run_id, idem_key, supersedes, "active", GRADER_VERSION, time.time())).rowcount
            if n == 0:      # a concurrent delivery of the same assessment won the insert: report it as the duplicate it is
                old = self.r.q("SELECT obs_id, status FROM edu_observations WHERE learner_id=? AND idem_key=?", (learner_id, idem_key)); return {"action": "duplicate", "obs_id": old[0][0], "status": old[0][1]}
        return {"action": "recorded", "obs_id": oid}

    def delete_observation(self, learner_id: str, obs_id: str, actor=None) -> bool:
        self.m._auth(actor, learner_id, "erase_item")
        with self.r.tx():
            self.m.lock_index_owner(learner_id)
            n = self.r.x("UPDATE edu_observations SET status='deleted', answer=NULL, outcome=NULL, misconception_id=NULL, error_type=NULL WHERE obs_id=? AND learner_id=? AND status<>'deleted'", (obs_id, learner_id)).rowcount
        return bool(n)

    # ------------------------------------------------------------------ reads
    def observations(self, learner_id: str, concept_id: str | None = None, actor=None, statuses=("active",)) -> list[dict]:
        self.m._auth(actor, learner_id, "read")
        q = f"SELECT {COLS} FROM edu_observations WHERE learner_id=? AND status IN ({','.join('?' * len(statuses))})" + (" AND concept_id=?" if concept_id else "")
        rows = self.r.q(q, (learner_id, *statuses, *([concept_id] if concept_id else [])))
        out = [dict(zip(KEYS, r)) for r in rows]
        inside = None if self.course is None else set(self.cur.scope)
        out = [o for o in out if o["obs_id"] not in self.exclude and (inside is None or o["concept_id"] in inside)]
        return sorted(out, key=lambda o: (o["observed_at"] if o["observed_at"] is not None else 0.0, o["created_at"] or 0.0, o["obs_id"]))

    def estimate(self, learner_id: str, concept_id: str, now: float | None = None, actor=None) -> dict:
        obs = [o for o in self.observations(learner_id, concept_id, actor) if o["kind"] in ("attempt", "correction") and o["outcome"] in ("correct", "incorrect")]
        return derive_state(concept_id, obs, now)

    def misconceptions(self, learner_id: str, concept_id: str | None = None, actor=None) -> list[dict]:
        return derive_misconceptions(self.cur, self.observations(learner_id, concept_id, actor), concept_id)

    def prerequisite_gaps(self, learner_id: str, concept_id: str, now: float | None = None, actor=None, states: dict | None = None) -> list[dict]:
        """`states` (from a snapshot of the same learner and time) avoids reading each prerequisite again."""
        out = []
        for p in self.cur.prerequisites(concept_id, depth=2):
            st = states[p] if states and p in states else self.estimate(learner_id, p, now, actor)
            out.append({"concept": p, "state": st["state"], "gap": "evidenced" if st["state"] == "struggling" else ("unassessed" if st["state"] in ("unassessed", "insufficient_evidence") else "none")})
        return out

    def snapshot(self, learner_id: str, concepts: list[str] | None = None, now: float | None = None, actor=None) -> dict:
        cs = concepts or self.cur.scope
        obs = self.observations(learner_id, None, actor)      # ONE read (one audit row). It was one per concept: 6.9 s per turn at 10,000 concepts (M26-F scale run)
        graded: dict = {}
        for o in obs:
            if o["kind"] in ("attempt", "correction") and o["outcome"] in ("correct", "incorrect"): graded.setdefault(o["concept_id"], []).append(o)
        snap = {"states": {c: derive_state(c, graded.get(c, []), now) for c in cs}, "misconceptions": derive_misconceptions(self.cur, obs, None)}
        snap["digest"] = hashlib.sha256(json.dumps({k: v for k, v in snap.items()}, sort_keys=True, default=str).encode()).hexdigest()[:16]
        return snap


# ---------------------------------------------------------------------- pure derivation functions (unit-testable without a database)
def derive_state(concept_id: str, obs: list[dict], now: float | None = None) -> dict:
    elig = [o for o in obs if o["outcome"] in ("correct", "incorrect")]
    ind = [o for o in elig if o["assistance"] == "independent"]; asst_ok = [o for o in elig if o["assistance"] != "independent" and o["outcome"] == "correct"]
    last3 = ind[-RULES["last_n_independent"]:]
    ok_items = {o["item_id"] for o in ind if o["outcome"] == "correct"}
    if not elig: state, rule = "unassessed", "no eligible attempt"
    elif len(elig) == 1: state, rule = "insufficient_evidence", "exactly one eligible attempt"
    elif not ind: state, rule = "assisted_only", "no independent attempt (assisted attempts never establish mastery)"
    elif sum(1 for o in last3 if o["outcome"] == "incorrect") >= RULES["struggling_incorrect_of_last_n"]: state, rule = "struggling", "at least 2 of the last 3 independent attempts incorrect"
    elif len(ind) >= RULES["demonstrated_last_correct"] and all(o["outcome"] == "correct" for o in ind[-RULES["demonstrated_last_correct"]:]) and len(ok_items) >= RULES["demonstrated_min_distinct_items"]:
        state, rule = "demonstrated", "last 2 independent attempts correct on >= 2 distinct items"
    else: state, rule = "developing", "independent evidence is mixed or too thin"
    last_ind = ind[-1]["observed_at"] if ind else None
    needs_review = bool(state == "demonstrated" and now is not None and last_ind is not None and now - last_ind > RULES["REVIEW_AFTER_S"])
    d_items = len({o["item_id"] for o in ind}); conf = "high" if (d_items >= RULES["confidence_high"]["distinct_items"] and len(ind) >= RULES["confidence_high"]["independent"]) else ("medium" if d_items >= RULES["confidence_medium"]["distinct_items"] else "low")
    return {"concept": concept_id, "state": state, "confidence": conf, "n_eligible": len(elig), "n_independent": len(ind), "n_independent_correct": sum(1 for o in ind if o["outcome"] == "correct"), "n_assisted_correct": len(asst_ok),
            "distinct_independent_items": d_items, "hint_dependence": round(sum(1 for o in elig[-6:] if o["assistance"] != "independent") / max(1, len(elig[-6:])), 2), "last_independent_at": last_ind, "needs_review": needs_review,
            "rule": rule, "evidence": [o["obs_id"] for o in elig[-6:]]}


def derive_misconceptions(cur, obs: list[dict], concept_id: str | None = None) -> list[dict]:
    attempts = [o for o in obs if o["kind"] in ("attempt", "correction") and o["outcome"] in ("correct", "incorrect")]
    out = []
    for mid, m in cur.misconceptions.items():
        if concept_id and m["concept"] != concept_id: continue
        sup = [o for o in attempts if o["outcome"] == "incorrect" and o["misconception_id"] == mid]
        if not sup: continue
        revealing = {i.id for i in cur.items.values() if any(d.get("misconception") == mid for d in i.distractors)}
        last = max((o["observed_at"] or 0.0, o["created_at"] or 0.0) for o in sup)
        contra = [o for o in attempts if o["outcome"] == "correct" and o["assistance"] == "independent" and o["item_id"] in revealing and (o["observed_at"] or 0.0, o["created_at"] or 0.0) > last]
        d_sup, d_con = len({o["item_id"] for o in sup}), len({o["item_id"] for o in contra})
        status = "resolved" if d_con >= 2 else ("contradicted" if d_con == 1 else ("supported" if d_sup >= 2 else "hypothesis"))
        out.append({"id": mid, "concept": m["concept"], "name": m["name"], "status": status, "supporting": [o["obs_id"] for o in sup], "distinct_supporting_items": d_sup, "contradicting": [o["obs_id"] for o in contra], "source": m["source"]})
    return out
