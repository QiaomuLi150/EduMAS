"""M20 selective episode delivery (interpretable, no model, no calibration claim). Two failure modes of always filling the hybrid block with the top-k episodes:
  (1) request echo: an episode that merely repeats a sentence of the CURRENT request (the learner re-asks the same task) is not evidence about the past, and it consumes budget;
  (2) negative transfer: on an ordinary task that does not ask about the learner's own history, episodes unrelated to the request are noise.
Rule: drop (1) always; keep an episode on an ordinary task only when it shares at least one content word with the request or is a standing instruction about responses ('please keep every explanation under 35 words'); when the request asks about the learner's own remembered state
(context.asks_learner_state) or carries an explicit past cue, keep the ranked episodes (the encoder, not lexical overlap, decides paraphrase relevance). EDUMAS_M420=0 restores the previous behaviour."""
from __future__ import annotations
import os, re

_STOP = set("this that with from have what when which your about would could should there their then than them they were been into only also some more most such does did done just like want need make made take over under between after before while each other these those here very much many".split())
_PAST_CUE = re.compile(r"\b(earlier|before|previous(?:ly)?|last (?:time|week|session)|again|remember|recall|remind|as i (?:said|told|mentioned)|i (?:told|said|mentioned|named|gave|logged|measured)|my (?:original|first|second|old|current|latest)|used to|originally)\b", re.I)
# M21.3 (OC1 finding): "the temperature I just mentioned" was not recognised as a reference to earlier statements (the pattern needed the verb right after "I"), so the ordinary-task gate dropped every
# remembered episode and the answer was "no temperature was mentioned" in all four OC1 cells. v2 admits an adverb between "I" and the verb, more reporting verbs, and "a moment ago / just now".
# EDUMAS_CUE_V2=0 restores the sealed M21 cues (used to reproduce the sealed campaigns).
_PAST_CUE_V2 = re.compile(r"\b(earlier|before|previous(?:ly)?|last (?:time|week|session)|again|remember|recall|remind|as i (?:just |already )?(?:said|told|mentioned)|i (?:(?:just|already|also|previously|recently) )?(?:told|said|mentioned|named|gave|logged|measured|wrote|noted|reported|recorded|stated|shared|entered|typed)|(?:a|one) (?:moment|minute|second|while) ago|moments ago|just now|my (?:original|first|second|old|current|latest)|used to|originally)\b", re.I)


def _past_cue(text: str) -> bool:
    import os
    return bool((_PAST_CUE_V2 if os.environ.get("EDUMAS_CUE_V2", "1") != "0" else _PAST_CUE).search(text or ""))



_POSSESSIVE_Q = re.compile(r"\b(?:where|when|who|whom|whose|what|which|how)\b[^?.!]{0,80}\b(?:my|our|mine)\b|\b(?:my|our)\b[^?.!]{0,80}\?|\bwhat did i\b|\bdid i\b", re.I)


_STANDING = re.compile(r"\b(?:every|each|all|any)\s+(?:explanations?|answers?|responses?|repl(?:y|ies)|solutions?|steps?)\b|\b(?:i|we)\s+(?:prefer|like|want|need)\b|\bfrom now on\b|\balways\b|\bnever\b|\bkeep (?:it|them|your|the|every|all)\b", re.I)


def _norm(s: str) -> str: return " ".join(re.findall(r"[a-z0-9']+", (s or "").lower()))
def _content(s: str) -> set: return {w for w in re.findall(r"[a-z][a-z0-9]{3,}", (s or "").lower()) if w not in _STOP}


def enabled() -> bool: return os.environ.get("EDUMAS_M420", "1") != "0"


def select_episodes(cands: list[dict], request_text: str, attempt: str = "") -> tuple[list[dict], dict]:
    from ..context import asks_learner_state
    if not enabled() or not cands: return cands, {}
    req_all = _norm((request_text or "") + " . " + (attempt or ""))
    state_q = asks_learner_state(request_text or "") or _past_cue(request_text or "") or bool(_POSSESSIVE_Q.search(request_text or ""))
    rc = _content(request_text)
    kept, echo, unrelated = [], 0, 0
    for c in cands:
        n = _norm(c["text"])
        if n and n in req_all: echo += 1; continue                       # (1) the current request repeats it
        if not state_q and not (_content(c["text"]) & rc) and not _STANDING.search(c["text"]): unrelated += 1; continue      # (2) ordinary task, no lexical relation; a STANDING instruction about responses applies to any task
        kept.append(c)
    return kept, {"request_echo": echo, "unrelated_to_ordinary_task": unrelated, "state_question": state_q}


_RECENT = re.compile(r"(?i)\b(?:above|previous(?:ly)? (?:answer|message|question|step|problem)|(?:the )?(?:last|previous) (?:one|answer|problem|question)|that (?:answer|result|problem|step)|as (?:i|you) (?:just|said)|i just (?:said|told|mentioned|gave|wrote|noted|entered)|(?:a|one) (?:moment|minute) ago|moments ago|just now|you just|continue|keep going|same (?:problem|question|thing)|and (?:then|now) (?:what|how))\b")


def cues(text: str, attempt: str = "") -> dict:
    """M21 MA activation cues (deterministic, regex only; the only decision cost). remote = the request asks about the learner's own earlier statements/state or carries an explicit past cue;
    recent = an immediate conversational dependency (anaphora to the previous exchange). Neither => self-contained: only authoritative typed state and standing instructions are delivered."""
    from ..context import asks_learner_state
    t = text or ""
    remote = bool(asks_learner_state(t) or _past_cue(t) or _POSSESSIVE_Q.search(t))
    return {"remote": remote, "recent": bool(_RECENT.search(t)), "self_contained": not remote and not _RECENT.search(t)}


def standing_episodes(store, learner_id: str, limit: int = 3) -> list[dict]:
    """Standing instructions about responses, read straight from the authoritative episode rows (no vector search, no encoder): newest first."""
    rows = store.r.q("SELECT episode_id, event_id, text, observed_at FROM mem_episodes WHERE learner_id=? AND status='active' AND text<>'' AND observed_at IS NOT NULL ORDER BY observed_at DESC LIMIT 80", (learner_id,))
    out, seen = [], set()
    for eid, ev, text, ts in rows:
        n = _norm(text)
        if _STANDING.search(text) and n not in seen: seen.add(n); out.append({"event_id": ev, "text": text, "ts": ts, "repeats": 1, "episode_id": eid})
        if len(out) >= limit: break
    return out
