# Dossier B — Making an AI tutor behave: what the tests missed and reading the replies found

## Observed failure
Hundreds of unit tests passed while the tutor did these things with a real model:

| What happened | Cause |
|---|---|
| "**Don't** just give me the answer" was treated as permission to give it | the permission phrase "just give me the answer" is inside the refusal |
| "Can we move on?" was never recognised; the model decided alone, twice letting a student skip who had only succeeded with hints | no such intent existed |
| After using the calculator, the next reply was cut to a few tokens | a tool-count variable reused the name of the output limit |
| Outside its courses the tutor gave the answer away | no tutoring instructions were added without a course concept |

## Competitive alternatives
Let the model decide everything (B0), give it an AI-written memory of the student (B1), or put the decisions in code and let the model only write (EduMAS, E).

## Implementation
```python
# src/edumas/edu/natural.py: a request counts only when nothing negates it
def not_negated(pattern, text: str) -> bool:
    return any(not _NEG_BEFORE.search(text[:m.start()]) for m in pattern.finditer(text or ""))
```
```python
# src/edumas/edu/policy.py: only graded, unaided work decides whether practice may be skipped
if ints.get("move_on") and not (wants_hint and item_id):
    if st["state"] == "demonstrated": ...            # agree, offer the next topic
    elif evid_gap: ...                               # review the missing prerequisite
    else: ...                                        # one independent exercise first
```

## Controlled experiment
45 frozen contexts, three systems, criteria and analysis script committed before one run. External benchmark items and synthetic-learner cases never pooled. `PROTOCOL_M26I.md`.

## Measured result
![Blind review](../figures/i_controlled_blind.svg)

With a blind reviewer: followed the style preference 9/9 (others 2/9); addressed a missing prerequisite 4/4 (others 0/4). On benchmark science problems all three scored 5/8: **the system around the model adds nothing to what the model knows.**

And one thing it did not win:

![Give-aways](../figures/i_giveaways.svg)

## Trade-off, with a trace
Told to explain visually, the tutor explained so well that it did the exercise:
```
learner (prefers visual):  I'm lost on this one. Where do I even begin?
tutor:                     Imagine the graph ... as a curve with a tiny hole at x=5 ...
                           The curve "aims" at 7 even though the point is missing. ...
reference answer:          7   (the tutor must not give it)
```
The answer guard looks for stated results and missed this phrasing.

**Our own grader was worse than the reviewer at this**: in the first comparison it missed 17 of 18 give-aways; in the second it found 3 where the reviewer found 10. A pattern grader cannot see "did the whole last step".

## Operational guidance
1. Test negations of every phrase that grants a permission.
2. Make decisions with consequences (skip, reveal, mark as mastered) in code, from graded work, not from what the student claims.
3. Read the replies. Every defect above was found by reading, not by a failing test.
4. Do not report a disclosure rate from a pattern grader. Have a blind reviewer judge it.
5. Telling a model *how* to explain increases how *much* it explains. Check the two together.

## Reproduce
```
python scripts/m26/analyze_i_blind.py          # evidence/m26f/i/
PYTHONPATH=src:.deps-m24 python -m pytest -q tests/test_m26f_i_defects.py tests/test_m26f_move_on.py
python scripts/m26/figures.py
```
Limits: 45 contexts, synthetic learners, one model, reviewer was a coding agent, nothing measures learning.
