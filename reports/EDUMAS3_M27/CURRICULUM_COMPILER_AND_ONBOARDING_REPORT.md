# Curriculum compiler and onboarding a third course

**Result: a small linear-algebra module registers and runs through the unchanged tutoring workflow. It is a draft, not a qualified course, and most of the teaching content had to be written by hand.**

## Pipeline
```
textbook passages -> sections -> candidate concepts -> candidate prerequisites -> reference mapping     (automatic)
curation file (a person) -> exercises with machine-checked keys -> validation -> versioned package      (manual + automatic)
```
```bash
python scripts/m27/compile_course.py candidates linalg
python scripts/m27/compile_course.py build linalg
```

## What the automatic part is worth
Measured against a reference list committed before the compiler was written (`data/course_ref_linalg_v1.json`, developer judgement).

| | Result |
|---|---|
| Candidate concepts that are real concepts | 14 of 17 (precision 0.82) |
| Reference concepts found | 6 of 8 (recall 0.75) |
| Suggested prerequisite links that are right | 2 of 4 (precision 0.50) |
| Reference prerequisite links recovered | 2 of 8 (recall 0.25) |

One of the two missed concepts (linear independence) was extracted; the scoring rule assigned its section title to "vector spaces". The number is reported as scored. The other (vectors) is a real miss: that chapter's subsections were not split.

**Prerequisite suggestion is too weak to use without a person.** Of the 5 prerequisite links in the final package, 1 had been suggested.

## Manual work
6 concept definitions and vocabulary lists, 5 prerequisite links, 6 explanations, 6 worked examples, 2 misconceptions, 12 exercises with 36 hints. 9 candidates were discarded. Machine time was under 3 seconds. Human time was **not measured** (the content was written by an AI model), so no onboarding-time claim is made.

No model-assisted extraction was run: the M27-D offer ceiling was used by the verifier fault test.

## Validation (build fails on any of these)
Duplicate ids or names; broken or cyclic prerequisites; a concept without a reference passage, explanation, worked example or exercise; an exercise without three hints, with a hint that states its answer, or whose key disagrees with an independent symbolic computation; a source licence that is not eligible (NonCommercial and no-AI terms are rejected). Each rule has a test (`tests/test_m27_onboarding.py`).

Passing validation shows the package is well-formed. **It does not show the content is educationally correct.** No educator has reviewed it.

## Runtime compatibility
| Check | Result |
|---|---|
| Registers beside mechanics and calculus | yes, opt-in via `EDUMAS_COURSES_REGISTRY=data/courses_experimental.json` |
| Concept recognised from the package's own vocabulary, no code edit | yes (`terms` field; replaces editing `CONCEPT_TERMS`) |
| A tutoring turn grades an answer, names the matching misconception and records evidence | yes (scripted model) |
| Textbook search returns the right chapter for its exercises | 12 of 12 at rank 1 (`evidence/m27/onboarding/linalg_reference_mapping.json`) |
| Default course list | unchanged |

## Decision
Keep as **experimental**: not in the default registry or the app. The compiler is useful as scaffolding (parsing, reference mapping, validation); it does not replace course authoring.
