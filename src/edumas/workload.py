"""M21 workload characterisation (deterministic, no model call, no learned router). Observable features of a request decide whether work is DECOMPOSABLE into independent evidence units
(grade each of several student answers, assess each of several trials) or must stay single-agent (sequential dependency, cross-unit comparison, too few units, too little budget).
Rationale: independent fan-out without validation amplifies errors and sequential tasks degrade under coordination (Google Research 2026-01-28); simplest-solution-first (Anthropic 2024-12-19).
The result is always recorded; decomposed work ends in ONE centralized aggregation by the agent that holds the full task."""
from __future__ import annotations
import os, re

_LABEL = re.compile(r"(?im)^\s*((?:student|response|answer|solution|attempt|trial|candidate|source|document|report|claim|case|option|group|sample)\s*[A-Za-z0-9]{1,3})\s*[:.)\-]\s*(.+)$")
_EACH = re.compile(r"(?i)\b(?:for each|each (?:of|one)|evaluate each|check each|grade each|assess each|identify .{0,40} in each|every (?:one|answer|response|solution|trial))\b")
_SEQ = re.compile(r"(?i)\b(?:then use|using (?:the|that|this) (?:previous|result|answer|value)|based on (?:the|that|your) (?:previous|result|answer)|next,? (?:use|compute)|step by step from|feed (?:it|that) into|carry (?:it|that) forward)\b")
_CROSS = re.compile(r"(?i)\b(?:rank|compare (?:them|all|the)|which (?:one )?is (?:best|worst|most|least)|order them|reconcile|decide between|combine (?:them|all)|overall (?:winner|best))\b")
MAX_UNITS, MIN_UNITS = 5, 3
# M21.1 (independent assurance, ATG control): a 174-character, five-unit prompt was decomposed (5 unit calls + aggregation for work one pass handles). Decomposition never beat a single pass at any size measured
# (W1 one-line units; ABL1 units of ~350-450 characters: equal accuracy, +14% tokens, ~3x serial latency), so work is decomposed only when the AVERAGE unit is at least this many characters.
# 600 sits above every size measured; it is a conservative guard, not a measured optimum. EDUMAS_WORKLOAD_MIN_UNIT_CHARS=0 restores the unfloored M21 behaviour (used by the sealed W1/ABL1 packets).
def min_unit_chars() -> int:
    try: return max(0, int(os.environ.get("EDUMAS_WORKLOAD_MIN_UNIT_CHARS", "600")))
    except ValueError: return 600


def enabled() -> bool: return os.environ.get("EDUMAS_M421", "1") != "0"


def characterize(text: str) -> dict:
    text = text or ""; units = [(m.group(1).strip(), m.group(2).strip()) for m in _LABEL.finditer(text)]
    first = _LABEL.search(text); header = text[: first.start()].strip() if first else text.strip()
    last = list(_LABEL.finditer(text))[-1] if units else None; footer = text[last.end():].strip() if last else ""
    scope = header + " " + footer
    f = {"n_units": len(units), "per_unit_request": bool(_EACH.search(scope)), "sequential_cue": bool(_SEQ.search(scope)), "cross_unit_cue": bool(_CROSS.search(scope)), "chars": len(text),
         "unit_labels": [u[0] for u in units][:8], "est_tokens": len(text) // 4, "unit_chars_mean": (sum(len(u[1]) for u in units) // len(units)) if units else 0}
    f["decomposable"] = bool(MIN_UNITS <= f["n_units"] <= MAX_UNITS and f["per_unit_request"] and not f["sequential_cue"] and not f["cross_unit_cue"])
    f["_units"] = units; f["_header"] = header; f["_footer"] = footer
    return f


def decide(f: dict, calls_left: int) -> dict:
    """-> {path: single|decompose, reasons: [...]}. Decomposition needs one call per unit plus an aggregation (and margin); anything else stays single-agent."""
    why = []
    if not enabled(): return {"path": "single", "reasons": ["flag_off"]}
    if f["n_units"] < MIN_UNITS: why.append(f"units<{MIN_UNITS}")
    if f["n_units"] > MAX_UNITS: why.append(f"units>{MAX_UNITS}")
    if not f["per_unit_request"]: why.append("no_per_unit_request")
    if f["sequential_cue"]: why.append("sequential_dependency")
    if f["cross_unit_cue"]: why.append("cross_unit_comparison")
    floor = min_unit_chars()
    if f["decomposable"] and floor and f.get("unit_chars_mean", 0) < floor: why.append(f"unit_chars<{floor}")
    need = f["n_units"] + 3
    if f["decomposable"] and calls_left < need: why.append(f"call_budget<{need}")
    return {"path": "decompose" if not why else "single", "reasons": why or ["independent_units"]}
