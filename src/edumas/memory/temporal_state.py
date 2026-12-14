"""M4.3 (EXPERIMENTAL): ONE temporal-ordering rule for every mutable memory representation (structured preference items AND facts).

Times kept separately on every unit
  observed_at  when the learner SAID it (source turn time)            arrival     when it reached memory (created_at)
  valid_from   when it became the learner's current account          valid_until when a later observation replaced it
  source       event id (provenance)                                 version     logical version (items) / row identity (facts)
Rule (deterministic; same for preferences and facts):
  1. currentness is decided by OBSERVATION time: the latest observation of an identity is the current value. An observation that arrives AFTER a newer one
     (out-of-order) never replaces it: it is recorded as HISTORICAL (superseded, valid_until = the next observation) -> available to as-of / historical queries.
  2. same identity, same value: reinforcement (no new version); an older duplicate only adds support.
  3. equal observation time, different value: an explicit correction cue wins; otherwise the later ARRIVAL wins; then the larger source id (total order).
  4. retrospective statements ("from last week my tutor has been Dr Kim") do not get special max-time treatment: they are ordinary observations; their
     effective time is kept as valid_from only when stated explicitly (not parsed in M4.3), so 'latest statement wins' stays the single currentness rule.
  5. deletion / invalidation is never re-ordered: a deleted unit is not a candidate, and a statement whose source turn was deleted is fenced (temporal42.fenced).
Identity ambiguity is NOT decided here: callers pass the identity they established; unresolved identity stays UNCERTAIN in the caller."""
from __future__ import annotations


def decide(current: dict | None, cand: dict, same_value) -> str:
    """current/cand: {observed_at, arrival, source, value, explicit}. Returns new | reinforce | reinforce_historical | supersede | historical."""
    if current is None: return "new"
    co, no = current.get("observed_at") or 0.0, cand.get("observed_at") or 0.0
    if current.get("value") is not None and cand.get("value") is not None and same_value(current["value"], cand["value"]):
        return "reinforce" if no >= co else "reinforce_historical"
    if no > co: return "supersede"
    if no < co: return "historical"
    if bool(cand.get("explicit")) != bool(current.get("explicit")): return "supersede" if cand.get("explicit") else "historical"
    ca, na = current.get("arrival") or 0.0, cand.get("arrival") or 0.0
    if na != ca: return "supersede" if na > ca else "historical"
    return "supersede" if str(cand.get("source") or "") > str(current.get("source") or "") else "historical"


def enabled() -> bool:
    """M4.9: ON BY DEFAULT for structured preferences. Rollback: EDUMAS_TEMPORAL_V2=0 (restores arrival-order behaviour exactly); the experimental m43 arm
    (EDUMAS_M43=1) always keeps it on. Precondition (Codex M4.8): observation time = API acceptance time on a common serving clock."""
    import os
    if os.environ.get("EDUMAS_M43") == "1": return True
    return os.environ.get("EDUMAS_TEMPORAL_V2", "1") != "0"
