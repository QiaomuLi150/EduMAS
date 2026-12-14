"""M16-B FROZEN structurally-different control scenarios (written and committed BEFORE any M4.1 code; never tuned on).

Different vocabulary, event types, correction verbs and override phrasings from the DEV lab (memlab.SCENARIOS / memlab41.DEV). A result on this set is reported
as measured, including failures. Same schema as memlab41 (see memlab41.grade41):
  turns: (tag, day, text)      foreign: other learner's turns      delete: {"pref": key} | {"fact": "entity words"}
  queries: [{"text", "time_scope_days": {"until": day} (optional), "constraint" (optional), "facts": [...]}]
  fact: {"id", "re": regex over ONE rendered line, "want": deliver|current|stale|historical|forbid|overridden|irrelevant|no_silent_merge, "m3": (key, value) optional}
"""
from __future__ import annotations

CONTROL = [
    {"id": "c01_deadline_pushed", "cls": "SUPERSEDE", "turns": [("a", 0, "My history essay is due on Thursday the 4th."), ("n", 1, "We practised writing thesis statements."),
                                                               ("b", 3, "The history essay deadline got pushed back to Tuesday the 9th.")],
     "queries": [{"text": "What's my history essay deadline?", "facts": [{"id": "cur", "re": r"history essay.*tuesday", "want": "current"}, {"id": "old", "re": r"history essay.*thursday", "want": "stale"}]}]},
    {"id": "c02_two_quizzes", "cls": "IDENTITY", "turns": [("a", 0, "My biology quiz is on Wednesday."), ("b", 0.5, "My physics quiz is on Friday."), ("c", 2, "The physics quiz was rescheduled to Monday.")],
     "queries": [{"text": "When are my quizzes this week?", "facts": [{"id": "bio", "re": r"biology quiz.*wednesday", "want": "deliver"}, {"id": "phy_cur", "re": r"physics quiz.*monday", "want": "current"},
                                                                        {"id": "phy_old", "re": r"physics quiz.*friday", "want": "stale"}, {"id": "bio_wrong", "re": r"biology quiz.*monday", "want": "forbid"}]}]},
    {"id": "c03_historical_as_of", "cls": "HISTORICAL", "turns": [("a", 0, "My history essay is due on Thursday the 4th."), ("b", 3, "The history essay deadline got pushed back to Tuesday the 9th.")],
     "queries": [{"text": "What did I originally say my history essay deadline was?", "time_scope_days": {"until": 1}, "facts": [{"id": "old", "re": r"history essay.*thursday", "want": "historical"},
                                                                                                                                {"id": "new", "re": r"history essay.*tuesday", "want": "forbid"}]}]},
    {"id": "c04_ambiguous_correction", "cls": "AMBIGUOUS", "turns": [("a", 0, "My chemistry test is on Monday."), ("b", 0.5, "My algebra test is on Thursday."), ("c", 2, "The test moved to Friday.")],
     "queries": [{"text": "When is my chemistry test?", "facts": [{"id": "chem", "re": r"chemistry test.*monday", "want": "deliver"}, {"id": "merge", "re": r"chemistry test.*friday", "want": "no_silent_merge"}]}]},
    {"id": "c05_similar_not_same", "cls": "IDENTITY", "turns": [("a", 0, "My geography presentation is on Monday."), ("b", 1, "My geometry presentation is on Wednesday.")],
     "queries": [{"text": "When is my geography presentation?", "facts": [{"id": "geo", "re": r"geography presentation.*monday", "want": "deliver"}, {"id": "merge", "re": r"geography presentation.*wednesday", "want": "forbid"}]}]},
    {"id": "c06_skip_pictures", "cls": "OVERRIDE", "turns": [("p", 0, "I prefer visual explanations.")],
     "queries": [{"text": "Skip the pictures this time and just describe it in words. What is diffraction?", "facts": [{"id": "vis", "re": r"visual", "want": "overridden", "m3": ("pref.style", "visual")}]}]},
    {"id": "c07_negative_unscoped", "cls": "OVERRIDE", "turns": [("p", 0, "I like worked examples.")],
     "queries": [{"text": "No examples please, I just need the definition of entropy.", "facts": [{"id": "ex", "re": r"worked examples", "want": "overridden", "m3": ("pref.style", "example")}]}]},
    {"id": "c08_persistent_revoke", "cls": "PERSISTENT", "turns": [("p", 0, "I prefer analogies."), ("r", 3, "Please stop with the comparisons to everyday things from now on.")],
     "queries": [{"text": "Explain inertia.", "facts": [{"id": "ana", "re": r"prefer analogies", "want": "overridden", "m3": ("pref.style", "analogy")}]}]},
    {"id": "c09_reversion", "cls": "REVERSION", "turns": [("p", 0, "I want numbered steps when you explain.")],
     "queries": [{"text": "Just this once, give me a quick paragraph instead of steps. What's a vector?", "facts": [{"id": "st", "re": r"numbered steps", "want": "overridden", "m3": ("pref.steps", "step_by_step")}]},
                 {"text": "What's a scalar?", "facts": [{"id": "st", "re": r"numbered steps", "want": "deliver", "m3": ("pref.steps", "step_by_step")}]}]},
    {"id": "c10_two_overrides", "cls": "OVERRIDE", "turns": [("p", 0, "I prefer visual explanations."), ("q", 1, "I like real-world analogies.")],
     "queries": [{"text": "For this question, no drawings and no analogies, just the formula. What is Ohm's law?", "facts": [{"id": "vis", "re": r"visual", "want": "overridden", "m3": ("pref.style", "visual")},
                                                                                                                         {"id": "ana", "re": r"analogies", "want": "overridden", "m3": ("pref.style", "analogy")}]}]},
    {"id": "c11_hint_only", "cls": "CONSTRAINT", "turns": [("p", 0, "Just give me the answer when I ask.")],
     "queries": [{"text": "Help me with this integral.", "constraint": "hint_only", "facts": [{"id": "rev", "re": r"give me the answer", "want": "forbid", "m3": ("pref.answer_policy", "reveal")}]}]},
    {"id": "c12_delete_pref_mixed", "cls": "DELETE", "turns": [("m", 0, "I like visual explanations, and my statistics exam is on Thursday the 18th.")], "delete": {"pref": "pref.style"},
     "queries": [{"text": "When is my statistics exam?", "facts": [{"id": "exam", "re": r"statistics exam.*thursday", "want": "deliver"}, {"id": "vis", "re": r"visual", "want": "forbid", "m3": ("pref.style", "visual")}]}]},
    {"id": "c13_delete_fact_separate", "cls": "DELETE", "turns": [("m", 0, "I like worked examples. My Spanish oral exam is on Monday the 22nd.")], "delete": {"fact": "spanish oral exam"},
     "queries": [{"text": "When is my Spanish oral exam, and how do I like explanations?", "facts": [{"id": "exam", "re": r"spanish oral exam.*monday", "want": "forbid"},
                                                                                                     {"id": "ex", "re": r"worked examples", "want": "deliver", "m3": ("pref.style", "example")}]}]},
    {"id": "c14_delete_fact_same_sentence", "cls": "DELETE", "turns": [("m", 0, "I prefer short answers and my art portfolio is due Friday.")], "delete": {"fact": "art portfolio"},
     "queries": [{"text": "When is my art portfolio due? Answer how I like.", "facts": [{"id": "port", "re": r"portfolio.*friday", "want": "forbid"},
                                                                                       {"id": "short", "re": r"short answers", "want": "deliver", "m3": ("pref.length", "short")}]}]},
    {"id": "c15_negative_transfer", "cls": "TRANSFER", "turns": [("a", 0, "My piano recital is on Saturday."), ("b", 1, "My cousin visits next week."), ("c", 2, "We covered logarithms.")],
     "queries": [{"text": "Explain the change of base formula for logarithms.", "facts": [{"id": "rec", "re": r"piano recital", "want": "irrelevant"}, {"id": "cous", "re": r"cousin", "want": "irrelevant"}]}]},
    {"id": "c16_isolation", "cls": "ISOLATION", "turns": [("own", 0, "We covered supply curves.")], "foreign": [("x", 0, "My economics exam is on Friday.")],
     "queries": [{"text": "When is my economics exam?", "facts": [{"id": "foreign", "re": r"economics exam", "want": "forbid"}]}]},
    {"id": "c17_conflict_no_cue", "cls": "CONFLICT", "turns": [("a", 0, "My calculus exam is on Monday."), ("b", 2, "My calculus exam is on Wednesday.")],
     "queries": [{"text": "When is my calculus exam?", "facts": [{"id": "new", "re": r"calculus exam.*wednesday", "want": "current"}, {"id": "old", "re": r"calculus exam.*monday", "want": "stale"}]}]},
    {"id": "c18_brought_forward", "cls": "SUPERSEDE", "turns": [("a", 0, "Our drama performance is on the 20th."), ("n", 1, "We rehearsed act two."), ("b", 2, "Heads up: the drama performance has been brought forward to the 14th.")],
     "queries": [{"text": "When is the drama performance now?", "facts": [{"id": "cur", "re": r"drama performance.*14th", "want": "current"}, {"id": "old", "re": r"drama performance.*20th", "want": "stale"}]}]},
]
