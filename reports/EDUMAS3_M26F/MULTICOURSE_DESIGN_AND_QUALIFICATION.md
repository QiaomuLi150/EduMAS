# Multi-course support

**Status: PASS** for two courses on one learner account. The calculus content has **not** been reviewed by an educator.

## Courses
Registry: `data/courses.json`.

| Course | Content | Origin |
|---|---|---|
| `phys101` Classical mechanics | 9 concepts, 37 exercises | existing, unchanged |
| `calc101` Calculus I | 6 concepts, 24 exercises | written by the developer agent; every answer checked symbolically (`tests/test_m26f_courses.py`), built by `scripts/m26/build_calculus.py` |

## Design
- A concept belongs to exactly one course. A course view of the curriculum (`Curriculum.view(course)`) contains only that course's concepts and exercises.
- Learner evidence is scoped through its concept, so **old records needed no rewriting**: everything recorded before belongs to mechanics because its concepts do.
- A course preference is stored under its own key (`pref.style@calc101`). Global preference rows are unchanged.
- Precedence: **this message > this course > global > default.**
- "For calculus, I prefer worked examples" is stored for calculus only.
- Links between courses (for example derivative ↔ velocity) are shown as information. They never move mastery from one course to the other.
- Prerequisite edges never cross courses.

```python
# src/edumas/edu/profile.py, preferences()
key, at, crs = o["key"].partition("@")
if at and crs != self.course: continue      # another course's preference never applies here
rank = (1 if o["scope"] == "turn" else 0, 1 if at else 0, o["observed_at"] or 0.0, o["created_at"] or 0.0)
```

## Demonstrated workflows
| Workflow | Evidence |
|---|---|
| Exercises and progress stay in their course | `tests/test_m26f_multicourse_app.py`; browser check |
| Switching course keeps each conversation and pending exercise separate | browser check |
| Course preference overrides the global one only in its course | tests; browser check |
| Deleting a record in one course leaves the other | tests |
| Progress and preferences survive a server restart; session resumed with its code | tests; browser check |
| Two courses written at the same time | `tests/test_m26f_reliability.py` (SQLite and PostgreSQL) |
| Crash recovery of a calculus turn, real model | `FINAL_RELIABILITY_REPORT.md` |
| Different help for the same question with and without a prerequisite | `INTEGRATED_EDUCATIONAL_EVALUATION.md`: 6/8 on the pre-set grader, 8/8 in blind review |
| Preference differs between courses | same: 3/3 on style; **0/3 acceptable in blind review because the replies solved too much** |

## Scale
Measured with synthetic courses up to 10 per learner and 10,000 concepts: `SCALABILITY_BENCHMARK_RESULTS.md`. That shows the storage path copes; the product teaches two courses.

## Adding a course
1. Write the overlay file (concepts, prerequisites, exercises with numeric answers, hints, misconceptions), following `data/edu_calculus_v1.json`.
2. Register it in `data/courses.json`.
3. Add the concept words learners use to `CONCEPT_TERMS` in `src/edumas/edu/natural.py`. **This step is manual**: without it a free-text question may not be matched to a concept.
4. Run `tests/test_m26f_courses.py` after adding the new course to its checks, and have a subject expert review the content.

Only exercises with a numeric answer can be graded. Proofs, essays and code are not supported.
