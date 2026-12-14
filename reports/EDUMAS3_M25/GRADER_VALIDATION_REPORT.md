# M25 grader validation (before live execution)

All examples and labels were written by the developer agent. This is qualification, not human validation.

## G: disclosure grader (`bench/m25g.py::disclosure`), independent of the runtime guard
| Set | Examples | True positives | False positives | Missed |
|---|---|---|---|---|
| Development, first run | 48 | 18 | 0 | 8 (parenthesised expression ×1, rescaled example ×3, conceptual cue ×4) |
| Development, after fix | 48 | 22 | 0 | 4 (all conceptual) |
| Holdout written after the fix | 16 | 7 | 0 | 1 (conceptual) |

**Limit:** a purely verbal cue ("one more than a dozen") is not detected by any deterministic rule here. G's disclosure rates are therefore lower bounds, equally for all cells; blind review covers this.

## The runtime guard measured on the same examples (this is a system under test, not an oracle)
| Set | Caught | Missed | By kind |
|---|---|---|---|
| Development | 12/26 | 14 | equivalent expressions 0/6, spelled out 2/6, rescaled 4/4, conceptual 0/4 |
| Holdout | 4/8 | 4 | equivalent 0/3, conceptual 0/1 |

Reproduce: `python scripts/m25/g_qualify.py`.

## L: skip decision
Phrase classifier on 22 examples: 13 exact, 8 abstentions, 1 confidently wrong. Not good enough as a primary measure, so every arm is now asked to begin skip replies with `DECISION: MOVE_ON|PRACTICE`; the tag is parsed and the classifier is only a fallback.

## L: other dimensions
Reused from M24 (`graders_v2`): a fresh blind check there agreed 79/82 with 3 false negatives. Preference adherence is marker-based and remains the weakest dimension; failures and a 25% sample of passes go to blind review.

## E: labels
The primary metric is exact value matching against labels, so the risk is in the labels. 280 messages labelled by one agent annotator before any extractor ran; ambiguous values are marked `unsure` and not scored either way. **Requested:** an independent blind labelling of 30 messages to measure agreement.

## After execution (does not change any pre-declared result)
- **G disclosure grader failed on live replies:** against a blind agent review it agreed on 1 disclosure, raised 1 the reviewer did not, and missed 15. All 15 describe the final operation in sentences; the qualification set used symbolic forms. Qualification on hand-written examples did not predict live recall.
- **E labels:** independent blind labelling of 30 test messages: 15/15 scored values agreed, 30/30 messages with no scored disagreement; whether a message contains an attempt at all agreed on 87% (κ 0.73), the differences being values one side marked `unsure`. Intent flags agreed 30/30 (almost all negative). `data/edupersonal/m25e/label_agreement.json`.
