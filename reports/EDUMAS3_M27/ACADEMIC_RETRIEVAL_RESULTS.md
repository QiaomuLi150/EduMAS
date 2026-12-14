# Academic retrieval results (experiment A)

Protocol `PROTOCOL_M27K.md`; evidence `evidence/m27/k/analysis.json`. 60 authored questions, one run, `Qwen/Qwen3.8-27B-INT4`, library `8730f248e9a6fc23` (897 passages).

**Status: PARTIAL.** Retrieval works and is inspectable. It did not make answers more correct.

| | k0: no textbooks (M26) | k1: lexical + dense | k2: k1 + prerequisite from the graph |
|---|---|---|---|
| Correct (of 60) | 54 | 54 | 53 |
| Evidence recall / precision | | 0.92 / 0.58 | 0.92 / 0.57 |
| Missing prerequisite surfaced (of 12) | | 6 | 8 |
| Replies citing a passage | 0 | 50 | 49 |
| Median latency, s | 7.7 | 8.3 | 8.7 |
| Prompt tokens | 78k | 146k | 140k |

Paired correctness, k1 − k0: 0.00, 95% interval −0.07 to +0.07.

## Decision
- The preregistered rule selected **k1**: no loss of correct answers, recall above 0.60, latency within 3 s.
- **k2 rejected**: it found 2 more prerequisites but lost one answer. That loss was a model output-format failure, not a retrieval fault; the rule was applied as written.
- **k1 is off in the release.** Experiment C, which required it to pass together with the other changes, did not pass; its science group scored 5/8 with textbooks against 8/8 without. Experiment B showed no such loss (10/10). Cause not established.

## What k1 is good for
A reader can open the passage behind a reply. That is traceability, not a correctness gain, and a citation is checked for existence and topic only, not for whether the passage supports the sentence.

## Found along the way
- One question (`def-04`) was marked wrong in all arms although the replies were correct (grader too strict). Counting it right: 55 / 55 / 54.
- Plain questions were sometimes deflected with "which exercise do you mean?", also without textbooks. See `FINAL_ARCHITECTURE_DECISION.md`.

## Limits
Questions written by the developer; pattern grading; precision judged against section labels; one model.
