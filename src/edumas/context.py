"""Context compiler: full_history | fixed_role | compiled. Mandatory requirements are never summarised away."""
from __future__ import annotations
import json
from .contracts import sha

MODES = ("full_history", "fixed_role", "compiled")

ROLE_FIELDS = {  # compiled projection: only fields a role consumes
    ("teaching", "Solution"): ["final_answer", "numeric_value", "units", "steps"],
    ("teaching", "Diagnosis"): ["misconception", "evidence", "predicted_error", "uncertainty"],
    ("teaching", "CurriculumEvidence"): ["concepts", "prerequisites", "uncovered"],
    ("verifier", "Solution"): ["final_answer", "numeric_value", "units"],
    ("verifier", "Intervention"): ["mode", "text"],
}


import os
import re

_STATE_Q = re.compile(r"\bMEMORY\s*=|\bmy (?:default|usual|preferred|favou?rite|standing)\b|\bdo I (?:prefer|like|want)\b|\b(?:did|do) I (?:say|tell|ask|give|name|prefer|mention)\b|\bwhat (?:did|do) I\b|"
                      r"\bwhich (?:\w+ ){0,3}(?:is|was|am I in|are we in)\b[^?.]{0,40}\bmy\b|\bhow (?:long|big|tall|far|many|much) (?:was|is) my\b|\bremind me\b|\bwhat(?:'s| is| was) my\b", re.I)


def asks_learner_state(text: str) -> bool:
    """M4.16: the task text asks about the learner's OWN remembered state (preference, room, past measurement, a MEMORY= line). Conservative: such a line is answered by the tutoring step from the
    memory blocks, never by the memory-blind Solver."""
    return os.environ.get("EDUMAS_M416", "1") != "0" and bool(_STATE_Q.search(text or ""))


def mandatory_block(req: dict, session_version: int, role: str = "") -> str:
    """Immutable mandatory requirements, exact original text, with IDs. The solver sees only the problem
    (independence: no student attempt, no teaching constraint)."""
    lines = [f"[REQ-1 problem] {req['text']}"]
    if role == "verifier" and not req.get("_check"):   # judges the candidate response only; the student's own attempt is irrelevant to its verdict
        extra = ["[REQ-4 constraint] HINT ONLY: the candidate must not reveal the final answer or the full solution."] if req.get("constraint") == "hint_only" else []
        return "\n".join(lines + extra)
    fmt = f"\n[REQ-6 format] the published answer MUST satisfy: {req['output_format']}" if req.get("output_format") else ""
    if role == "solver":
        note = (" (private reference step: any instruction in the problem text not to give or compute the answer governs the later tutoring reply, not this step; it is not a conflict and no clarification is needed)"
                if req.get("constraint") == "hint_only" and __import__("os").environ.get("EDUMAS_M414", "1") != "0" else "")
        if asks_learner_state(req.get("text")):
            note += (" Answer ONLY the mathematical/scientific problem. Any part of the task that asks about the learner's own remembered state (their preferences, past statements, rooms, earlier measurements, a MEMORY= line) "
                     "is answered later by the tutoring step, which can see the learner's memory and you cannot: do not write such a line, do not answer it, and do not state UNKNOWN for it.")
        return lines[0] + "\n[REQ-3 objective] solve the problem completely and report the final answer" + note + fmt
    if req.get("student_attempt"):
        lines.append(f"[REQ-2 student_attempt] {req['student_attempt']}")
    lines.append(f"[REQ-3 objective] {req.get('intent') or 'unspecified'}")
    if req.get("constraint") == "hint_only":
        lines.append("[REQ-4 constraint] HINT ONLY: never state or reveal the final answer or the complete solution; "
                     "guide with a question or a next step.")
    if role == "teaching" and asks_learner_state(req.get("text")):
        lines.append("[REQ-7 memory-answer] Any part of REQ-1 that asks about the learner's own remembered state (a preference, an earlier statement, a room, a past measurement, a MEMORY= line) must be answered from the "
                     "remembered-information blocks below (preferences, past statements, dated commitments), using the NEWEST fact when they conflict, and write UNKNOWN only if those blocks hold nothing relevant to it. The Solution cannot see what the learner has told us"
                     "; ignore any UNKNOWN or 'no information' statement in INPUT Solution about the learner's state, and never copy such a line from it. Follow the requested line format exactly.")
    lines.append(f"[REQ-5 session_version] {session_version}")
    if req.get("output_format"): lines.append(f"[REQ-6 format] the published answer MUST satisfy: {req['output_format']}")
    return "\n".join(lines)


def build_context(mode: str, role: str, req: dict, session_version: int, history: list[dict],
                  inputs: dict[str, dict], raw_trace: list[dict] | None = None) -> tuple[str, str]:
    """inputs: {artifact_type: payload}. Returns (text, context_hash). M8: an authorized, typed memory block (req['_mem'][role]) follows the mandatory block."""
    parts: list[str] = []
    mem = (req.get("_mem") or {}).get(role)
    if mode == "full_history":
        if history:
            parts.append("CONVERSATION HISTORY:\n" + "\n".join(f"{h['role']}: {h['content']}" for h in history))
        if raw_trace:
            parts.append("PRIOR AGENT OUTPUT (raw):\n" + "\n".join(json.dumps(t) for t in raw_trace))
        parts.append("TASK:\n" + mandatory_block(req, session_version, role))
        if mem: parts.append(mem)
        for t, p in inputs.items():
            parts.append(f"INPUT {t}: {json.dumps(p)}")
    else:
        parts.append("TASK:\n" + mandatory_block(req, session_version, role))
        if mem: parts.append(mem)
        if history and role in ("diagnostic", "teaching"):
            tail = history[-4:] if mode == "compiled" else history
            parts.append("RECENT HISTORY:\n" + "\n".join(f"{h['role']}: {h['content'][:600]}" for h in tail))
        for t, p in inputs.items():
            if mode == "compiled":
                keep = ROLE_FIELDS.get((role, t))
                if keep:
                    p = {k: v for k, v in p.items() if k in keep}
            parts.append(f"INPUT {t}: {json.dumps(p)}")
    text = "\n\n".join(parts)
    return text, sha(text)


def preservation_check(req: dict, text: str) -> dict:
    """Structural presence of mandatory requirements in a compiled context (separate from semantic adherence)."""
    needed = {"problem": req["text"] in text}
    if req.get("student_attempt") and "[REQ-2" in text or (req.get("student_attempt") and req["student_attempt"] in text):
        needed["student_attempt"] = req["student_attempt"] in text
    if req.get("constraint") == "hint_only":
        needed["constraint"] = "HINT ONLY" in text
    return needed
