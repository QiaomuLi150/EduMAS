# M25 competitive baseline specification

## L: persistent personalization (`bench/m25l.py`)
Shared by every arm: model, system prompt, exercise text, probe text, 1,500-token context budget, 400 output tokens, the same turns, and the platform grade on each attempt line.

| Arm | Memory construction | Maintenance cost | What makes it a fair opponent |
|---|---|---|---|
| L1 window | newest turns that fit | none | the default most chat products ship |
| L2 hybrid retrieval | dense + lexical, reciprocal-rank fusion, plus a recent window using 25% of the budget; each turn embedded once | encoder only | query includes the probe, the preference need and the target concept's item ids |
| L3 summary | incremental, one call per 25 turns | LLM | batched, not per turn; prompt asks for exactly the facts the probes need |
| L4 structured profile | incremental JSON profile with source turns, one call per 25 turns; an unparseable reply keeps the previous profile | LLM | the ordinary "structured user memory" design; this is the arm that separates our contribution from it |
| L5 EduMAS | deterministic extraction → observations → derived state → controller plan | CPU only | system under test |
| L5s | L5 state without the controller plan | CPU only | isolates the controller |

Not given to any arm: answer keys beyond the grade on each line, or ground-truth state.

## E: extraction (`edu/extract_hybrid.py`)
| Arm | Description |
|---|---|
| X0 | existing deterministic extractor, unchanged; external messages get the preceding turns as its "pending exercise" |
| X0n | X0 after spoken-number normalisation: the cheapest deterministic improvement |
| X1 | model on every message → typed proposals → validator |
| X2 | X0n, then the model only when a trigger fires → validator → union |
| X3 | X1 without the validator; offline only, never writes state |

The validator requires a verbatim span, own speech outside quotes, no third-party/hypothetical/instruction-like sentence, current exercise, present statement, and that the value appears in the span; questions become "ambiguous", not state. There is no "mastery" observation type.

## G: information isolation (`edu/restrict.py`)
Same system prompt and conversation in all cells. Full notes: the whole reference solution and answer. Restricted notes: only steps whose results the student has already stated, plus the next step with its result masked. Restriction is deterministic and adds no model call, so it cannot be confounded with extra reasoning. Guard: existing leak check plus the experimental cue guard; removes sentences, falls back to a fixed question.

## D (reliability): offline, see the native reliability report
R0 naive retry, R1 fenced full restart, R2 checkpoint recovery, R3 checkpoint recovery with learner-state versioning.
