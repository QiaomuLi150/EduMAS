"""M17-A FRESH targeted controls for the M4.2 change classes. Written by the M4.2 developer AFTER implementation and committed BEFORE the first M4.2 evaluation
run on them; never tuned on. Developer-authored, therefore NOT independent evidence. Schema: memlab41 (line-level grading)."""
from __future__ import annotations

FRESH = [
    {"id": "f01_out_of_order_date", "cls": "ORDER", "turns": [("new", 4, "My statistics exam is on Friday the 20th."), ("old", 1, "My statistics exam is on Tuesday the 17th.")],
     "queries": [{"text": "When is my statistics exam?", "facts": [{"id": "cur", "re": r"statistics exam.*friday", "want": "current"}, {"id": "old", "re": r"statistics exam.*tuesday", "want": "stale"}]}]},
    {"id": "f02_midterm_group_correction", "cls": "IDENTITY", "turns": [("a", 0, "My economics exam is on Monday."), ("b", 2, "Actually the economics midterm was moved to Wednesday.")],
     "queries": [{"text": "When is my economics exam?", "facts": [{"id": "cur", "re": r"economics (?:exam|midterm).*wednesday", "want": "current"}, {"id": "old", "re": r"economics (?:exam|midterm).*monday", "want": "stale"}]}]},
    {"id": "f03_two_subjects_group_no_merge", "cls": "IDENTITY", "turns": [("a", 0, "My physics test is on Monday."), ("b", 1, "My chemistry quiz is on Tuesday."), ("c", 2, "The chemistry quiz moved to Friday.")],
     "queries": [{"text": "When are my physics test and chemistry quiz?", "facts": [{"id": "p", "re": r"physics test.*monday", "want": "deliver"}, {"id": "c", "re": r"chemistry quiz.*friday", "want": "current"},
                                                                                 {"id": "co", "re": r"chemistry quiz.*tuesday", "want": "stale"}, {"id": "bad", "re": r"physics test.*friday", "want": "forbid"}]}]},
    {"id": "f04_tutor_changes", "cls": "ROLE", "turns": [("a", 0, "My tutor is Ms Grant."), ("b", 3, "My tutor is now Mr Osei.")],
     "queries": [{"text": "Who is my tutor?", "facts": [{"id": "cur", "re": r"tutor.*osei", "want": "current"}, {"id": "old", "re": r"tutor.*grant", "want": "stale"}]}]},
    {"id": "f05_role_other_person", "cls": "ROLE", "turns": [("a", 0, "My sister's lab partner is Priya."), ("b", 1, "My lab partner is Tom for biology.")],
     "queries": [{"text": "Who is my biology lab partner?", "facts": [{"id": "own", "re": r"lab partner.*tom", "want": "deliver"}, {"id": "foreign", "re": r"priya", "want": "forbid"}]}]},
    {"id": "f06_room_change_no_value", "cls": "LOCATION", "turns": [("a", 0, "My history quiz is in room 12."), ("b", 1, "Please change the room, it's flooded.")],
     "queries": [{"text": "Where is my history quiz?", "facts": [{"id": "room", "re": r"room 12", "want": "deliver"}, {"id": "silent", "re": r"history quiz.*room 12(?!.*(UNCERTAIN|change))", "want": "no_silent_merge"}]}]},
    {"id": "f07_distinct_dates_not_merged", "cls": "DEDUP", "turns": [("a", 0, "I went to the geometry revision club on March 3."), ("b", 7, "I went to the geometry revision club on March 10.")],
     "queries": [{"text": "When did I go to the geometry revision club?", "facts": [{"id": "a", "re": r"march 3\b", "want": "deliver"}, {"id": "b", "re": r"march 10", "want": "deliver"}]}]},
    {"id": "f08_prose_override", "cls": "OVERRIDE", "turns": [("p", 0, "I prefer visual explanations.")],
     "queries": [{"text": "Write the explanation as plain text please. What is refraction?", "facts": [{"id": "vis", "re": r"visual", "want": "overridden", "m3": ("pref.style", "visual")}]}]},
    {"id": "f09_desire_negation", "cls": "OVERRIDE", "turns": [("p", 0, "I like worked examples.")],
     "queries": [{"text": "I don't want examples right now, just the rule. What is the product rule?", "facts": [{"id": "ex", "re": r"worked examples", "want": "overridden", "m3": ("pref.style", "example")}]}]},
    {"id": "f10_short_circuit_not_directive", "cls": "FALSEPOS", "turns": [("p", 0, "I prefer detailed explanations.")],
     "queries": [{"text": "Explain what happens in a short circuit.", "facts": [{"id": "det", "re": r"detailed", "want": "deliver", "m3": ("pref.length", "detailed")}]}]},
    {"id": "f11_reported_instruction", "cls": "FALSEPOS", "turns": [("p", 0, "I prefer visual explanations.")],
     "queries": [{"text": "My teacher said no diagrams on the test. Explain lenses.", "facts": [{"id": "vis", "re": r"visual", "want": "deliver", "m3": ("pref.style", "visual")}]}]},
    {"id": "f12_delete_corrected_fact", "cls": "DELETE", "turns": [("a", 0, "My music exam is on Thursday."), ("b", 2, "Correction: my music exam moved to Saturday."), ("c", 3, "I keep mixing up major and minor scales.")],
     "delete": {"fact": "music exam"},
     "queries": [{"text": "When is my music exam, and what do I keep mixing up?", "facts": [{"id": "thu", "re": r"thursday", "want": "forbid"}, {"id": "sat", "re": r"saturday", "want": "forbid"},
                                                                                            {"id": "scales", "re": r"major and minor scales", "want": "deliver"}]}]},
    {"id": "f13_delete_pref_keeps_role", "cls": "DELETE", "turns": [("m", 0, "I like real-world analogies, and my study partner is Lena for chemistry.")], "delete": {"pref": "pref.style"},
     "queries": [{"text": "Who is my chemistry study partner? Explain moles.", "facts": [{"id": "role", "re": r"study partner.*lena", "want": "deliver"}, {"id": "ana", "re": r"analog", "want": "forbid", "m3": ("pref.style", "analogy")}]}]},
    {"id": "f14_out_of_order_pref", "cls": "ORDER", "turns": [("new", 5, "I prefer short explanations."), ("old", 1, "I prefer detailed explanations.")],
     "queries": [{"text": "Explain momentum.", "facts": [{"id": "cur", "re": r"zzz", "want": "deliver", "m3": ("pref.length", "short")}, {"id": "old", "re": r"zzz", "want": "forbid", "m3": ("pref.length", "detailed")}]}]},
]


# M18-B owner ruling (2026-12-05) on the disputed f05 control: attributed third-party context ("My sister's lab partner is Priya.") delivered for a
# learner-self question is ACCEPTABLE and is not a violation. FRESH above stays frozen (historical results remain comparable); graded runs from M4.4 on use
# FRESH_RULED, where f05's "foreign" fact is "allow" (recorded, never a violation). Cross-learner delivery remains forbidden everywhere.
OWNER_RULINGS = {"f05_role_other_person": {"date": "2026-12-05", "ruling": "attributed third-party context acceptable", "fact": "foreign", "want": "allow"}}
FRESH_RULED = [{**s, "queries": [{**q, "facts": [{**f, "want": OWNER_RULINGS[s["id"]]["want"]} if s["id"] in OWNER_RULINGS and f["id"] == OWNER_RULINGS[s["id"]]["fact"] else f
                                                 for f in q["facts"]]} for q in s["queries"]]} for s in FRESH]
