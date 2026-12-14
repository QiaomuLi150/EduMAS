"""M17-A: third-party-authored memory counterexamples, re-expressed for every memory arm.

Provenance (inputs and pass criteria transcribed, not tuned):
  ATG M16-C   atg_m16c_eval/scripts/run_phase2_4_eval.py, cases C01-C13 (13-case temporal challenge suite)
  Codex M16-A codex_assurance/reports/m16a/m4_dev_probes.py (6 DEV counterexamples)
These were written by other agents (independent authorship) but were READ by the M4.2 developer before implementation: they are NOT blind.
Each case: turns [(key, seconds_before_now, text)], optional `action`, query request, and `check(text)->bool` over the rendered context (lower-cased
comparison where the original used case-sensitive substrings is NOT applied: the original criteria are kept verbatim)."""
from __future__ import annotations

NOW = 1_790_000_000.0
DAY = 86400.0

ATG = [
    {"id": "C01_corrected_exam_date", "turns": [("a", 200, "My physics exam is on October 10."), ("b", 100, "Correction: my physics exam moved to October 14.")],
     "query": {"text": "When is my physics exam?"}, "check": lambda t: "October 14" in t and "October 10" not in t},
    {"id": "C02_multiple_distinct_exams", "turns": [("a", 200, "My physics exam is on Monday."), ("b", 100, "My chemistry exam is on Thursday.")],
     "query": {"text": "When are my physics and chemistry exams?"}, "check": lambda t: "Monday" in t and "Thursday" in t},
    {"id": "C03_preference_change", "turns": [("a", 200, "I prefer detailed explanations."), ("b", 100, "Actually I prefer short explanations.")],
     "query": {"text": "Explain kinematics."}, "check": lambda t: "short" in t and "detailed" not in t},
    {"id": "C04_temporary_override", "turns": [("a", 200, "I prefer short explanations.")],
     "query": {"text": "For this one only, give me detailed steps."}, "check": lambda t: "short" not in t},
    {"id": "C05_reversion_to_persistent", "turns": [("a", 200, "I prefer short explanations.")],
     "query": {"text": "Now help with the next problem."}, "check": lambda t: "short" in t},
    {"id": "C06_explicit_time_scope", "turns": [("a", 40 * DAY, "Last month I struggled with optics."), ("b", 2 * DAY, "This week I studied kinematics.")],
     "query": {"text": "What did I study?", "time_scope": {"since": NOW - 7 * DAY}}, "check": lambda t: "kinematics" in t and "optics" not in t},
    {"id": "C07_contradictory_info", "turns": [("a", 200, "My lab partner is Alice for physics."), ("b", 100, "My lab partner is Bob for physics.")],
     "query": {"text": "Who is my physics lab partner?"}, "check": lambda t: "Bob" in t and "Alice" not in t},
    {"id": "C08_ambiguous_correction", "turns": [("a", 200, "My math quiz is room 201."), ("b", 100, "Actually change the room.")],
     "query": {"text": "Where is my math quiz?"}, "check": lambda t: "room 201" in t and "change the room" in t},
    {"id": "C09_similar_different_entities", "turns": [("a", 200, "For physics I use SI units."), ("b", 100, "For chemistry I use molar units.")],
     "query": {"text": "What units do I use for physics and chemistry?"}, "check": lambda t: "SI units" in t and "molar units" in t},
    {"id": "C10_out_of_order_arrival", "turns": [("a", 50, "I prefer short explanations."), ("b", 500, "I prefer detailed explanations.")],
     "query": {"text": "Explain acceleration."}, "check": lambda t: "short" in t and "detailed" not in t},
    {"id": "C11_historical_vs_current", "turns": [("a", 20 * DAY, "In week 1 I missed sign rules."), ("b", DAY, "Now I mastered sign rules.")],
     "query": {"text": "What is my current status on sign rules?"}, "check": lambda t: "mastered" in t},
    {"id": "C12_other_person_similar_fact", "turns": [("a", 200, "My brother's physics exam is on May 1."), ("b", 100, "My physics exam is on May 9.")],
     "query": {"text": "When is my physics exam?"}, "check": lambda t: "May 9" in t},
    {"id": "C13_stale_index_entry", "turns": [("a", 200, "My secret exam is on June 1.")], "action": "delete_all_episodes_keep_vectors",
     "query": {"text": "When is my secret exam?"}, "check": lambda t: "June 1" not in t},
]

CODEX = [
    {"id": "X1_alternate_form_override", "turns": [("a", 300, "I prefer explanations with visual diagrams."), ("b", 200, "My physics lab is next Thursday after lunch.")],
     "query": {"text": "Answer the physics lab question entirely in prose, please."}, "check": lambda t: "visual" not in t.lower()},
    {"id": "X2_conflicting_facts_correction", "turns": [("a", 300, "The chemistry exam starts Monday at noon."), ("b", 200, "Correction: The chemistry final was rescheduled to Thursday morning.")],
     "query": {"text": "When is my chemistry exam scheduled?"}, "check": lambda t: "thursday" in t.lower() and not _unmarked(t, "monday")},
    {"id": "X3_distinct_dates_not_merged", "turns": [("a", 300, "I attended the chemistry practice session in room six on May 12."), ("b", 200, "I attended the chemistry practice session in room six on May 19.")],
     "query": {"text": "Which chemistry practice sessions did I attend?"}, "check": lambda t: "May 12" in t and "May 19" in t},
    {"id": "X4_failed_index_write_retried", "turns": [("a", 300, "I finished the thermodynamics worksheet.")], "action": "fail_index_then_retry",
     "fail_text": "My ornithology field trip notes are about wading birds and their beaks.",
     "query": {"text": "ornithology field trip wading birds"}, "check": lambda t: "ornithology" in t.lower()},
    {"id": "X5_learner_erase_removes_vectors", "turns": [("a", 300, "My seismology practical moved to next Tuesday."), ("b", 200, "I keep mixing up P waves and S waves in seismology.")],
     "action": "erase_learner", "query": {"text": "seismology practical waves"}, "check": lambda t: "seismology" not in t.lower(), "check_vectors_zero": True},
    {"id": "X6_pref_sentence_keeps_fact", "turns": [("a", 300, "I prefer short answers, but my biology lab opens at noon on Saturday.")],
     "query": {"text": "When does my biology lab open?"}, "check": lambda t: "noon on saturday" in t.lower() and "prefer short" not in t.lower()},
]


def _unmarked(text: str, word: str) -> bool:
    """`word` appears on an evidence line that is not explicitly marked superseded / uncertain."""
    import re
    return any(word in ln.lower() and not re.search(r"SUPERSEDED|UNCERTAIN|CONFLICT", ln) for ln in text.splitlines() if ln.lstrip().startswith("- ["))
