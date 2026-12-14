# Dossier B — Reliable AI tutors: one fix that worked, one that backfired

## Part 1. Hearing the student

### Failure
Our rules found **25%** of the answers students actually gave. Real speech is "um, three eighths" and "so that's seven then", not "My answer is 3/8".

### Alternatives
Rules (X0); rules plus spoken-number parsing (X0n); a model on every message (X1); rules first and the model only when a trigger fires (X2); the model with no validator (X3, offline only).

The model never writes state. It proposes; this decides (`src/edumas/edu/extract_hybrid.py`, abridged):
```python
if span not in _norm(message):                      return "reject", "span_not_verbatim"
if p.speaker != "self":                             return "reject", "not_own_statement"
if span not in _norm(unquoted):                     return "reject", "inside_quotation"
if any(x.search(message) for x in natural.INJECTION): return "reject", "instruction_like"
...
if restates_problem(sentence, p.span):              return "reject", "restates_problem"
if not numwords.contains(p.span, value):            return "reject", "value_not_in_span"
if p.certainty == "tentative" or sentence.rstrip().endswith("?"): return "ambiguous", "tentative"
```
There is no "mastery" observation type, so no reply can award it.

### Result (96 messages, real and simulated students)
![F1](../figures/e_f1.svg)
![Planted statements](../figures/e_controls.svg)

X2: F1 0.83, precision 0.89, 68 calls. X1: F1 0.84, precision 0.96, 96 calls. Without the validator the same model replies accepted 15 of 20 planted fakes.

### Two bugs found before they mattered
- Independent review showed "The problem gives 12." passed a verbatim-span check. Exact quoting is not ownership.
- Qualification showed the model marking "Ariel *was* 14 when she started" as a past statement because the story is in past tense.

## Part 2. Not giving the answer away

### Failure and idea
Earlier tutors leaked through worked examples. Khan Academy reported that limiting their math agent to work the student had already done "reduced giving away the answer by 50%". We built a deterministic version: show only completed steps plus the next step with its result masked, `2100*1200 = ___`.

### Result: it did not help, and may have hurt
| 42 contexts | Full solution | Restricted |
|---|---|---|
| Automatic grader: disclosed | 2 | 0 |
| Blind review: disclosed | 6 | 10 |
| Blind review: said something false | 1 | 2 |

**Root cause.** Masking the result keeps the operation. When the masked step is the last one, the note *is* the answer in unevaluated form, and the model passes it on: "Try multiplying 21 by 12 first, then multiply that result by 10,000." And without the answer, the tutor once told a student their wrong 117 was correct (it was 163).

### What we learned about graders
Our disclosure grader scored 22/22 on negatives and 22/26 on positives in qualification, then **missed 15 of 16** reviewer-found disclosures on live replies. Our hand-written examples used "compute 15 × 6 − 25"; real replies say "now add that to your 60". Qualify graders on model output, not on your imagination of it.

### Decision
Adopt the extractor. Do not adopt the restriction. The output guard stays, documented as unable to catch expressions.

## Specialists
We did not add a verifier agent. Our earlier multi-agent comparisons tied with a single agent, and nothing here showed a need.

## Reproduce
```
python scripts/m25/e_sample.py && python scripts/m25/e_labels.py     # needs the two public datasets
python scripts/m25/live.py --campaign e                              # rehearsal
python scripts/m25/g_qualify.py                                      # grader and guard qualification
python scripts/m25/analyze_e.py; python scripts/m25/analyze_g.py; python scripts/m25/analyze_g_blind.py
```
Limits: maths tutoring data, agent labels (30 double-checked), one model, agent reviewer.
