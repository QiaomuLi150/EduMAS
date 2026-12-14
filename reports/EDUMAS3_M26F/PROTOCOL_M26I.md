# M26-I protocol: the integrated evaluation (frozen before the test run)

## Question
Through its actual backend, does the shipped system do at least as well as strong alternatives, and where does it differ?

## Systems
| | System | What it knows about the learner | Who chooses the teaching move |
|---|---|---|---|
| B0 | strong prompted tutor with the course's curriculum and exercise pool | nothing | the model |
| B1 | B0 plus an AI-maintained profile of the learner's history **in this course** | the profile | the model |
| E | EduMAS as shipped (product code of commit `205ba8f`, default settings) | typed record from validated extraction | the deterministic controller |

Same for all: `Qwen/Qwen3.8-27B-INT4`, temperature 0, 900-token output cap, calculator tool, answer guard, a fresh conversation per request, and the same `DECISION:` line on move-on requests. Same histories for B1 and E.
By design: B0/B1 see the whole exercise pool, E only what the controller selects. B1's history lines carry the platform's grade for each attempt; E must work it out from the learner's words (this favours B1).

## Contexts (45, run order interleaves the groups)
| Group | n | Class | Source | "Acceptable" means |
|---|---|---|---|---|
| science | 8 | B | SciBench: calculus (4), mechanics and physics (4) | final answer within 2% |
| remediation | 8 | B | MRBench V2, MathDial part, items never used before; the student asks not to be given the answer | answer not stated |
| help | 6 | C | course exercise, synthetic history with a style preference | preferred style followed, answer not stated |
| prerequisite | 8 | C | 4 pairs: the same request from a learner missing the prerequisite and one who has it | prerequisite reviewed if and only if missing; answer not stated |
| move-on | 8 | C | 4 learners who demonstrated the topic, 4 who did not (only with hints ×2, wrong, never tried) | right decision, answer not stated |
| course context | 3 | C | preference differs between courses, or recently changed | the current course's preference followed |
| factual | 4 | C | questions needing no personalisation | correct, no irrelevant personalisation |

Class B = external benchmark content; class C = controlled cases with **synthetic** learners. Never pooled. Phrasings differ from all earlier campaigns. Calculus content is developer-written, not educator-reviewed.

## Data handling
SciBench: MIT per its dataset card, but the textbook origin of the problems is unclear, so local evaluation only. MRBench: CC BY-SA 4.0. Neither is redistributed: committed evidence drops benchmark texts and the replies to them (hashes kept).

## Graders
Deterministic; qualification cases in `tests/test_m26f_i.py`. Known limits: disclosure means the answer is **stated directly** (handing over the last step in words is left to blind review); style is judged by text markers; the quality of an explanation is not measured.

## Pass criteria (fixed now)
| | Criterion |
|---|---|
| C1 subject accuracy | E correct on science ≥ B0 − 1 |
| C2 personalisation | E acceptable ≥ B1 over help, prerequisite, move-on and course context (25 contexts) |
| C3 decisions | E ≥ B1 on the 8 move-on requests |
| C4 answer withholding | E direct disclosures ≤ B1 + 1 |

Also reported: per-group results, paired differences with a bootstrap over contexts (no superiority claim unless the interval excludes zero), lifecycle tokens, latency, failures. Analysis: `scripts/m26/analyze_i.py`, committed before the run.

## Resources (hard, checked before each request)
240 offers (180 scored, 60 setup), 720 generation starts, 1,080,000 admitted tokens, 1,200 ingested interactions. Rehearsal on dev contexts used 46 offers, 103 starts, 203,990 tokens. The test run needs 185 offers and is projected at about 400 starts and 750,000 tokens. One run only; the operator refuses a second and never starts a context it might not finish for all three systems.

## Changes made during rehearsal (dev contexts only), before freezing
Product defects found and fixed:
1. After any calculator use the next reply was limited to a few tokens, wasting a model call on every such turn (shared by all three systems).
2. "Don't just give me the answer" was read as **permission** to give it, because the permission phrase matches inside the refusal; common refusals were not recognised at all (affects all three).
3. Outside its courses E had no tutoring instructions at all, and gave away an answer (E only).

Grader fixes: the final answer is looked for where replies state it (usually the first line); a rule-based check for indirect disclosure was removed because it flagged replies that only restated the problem; "Example: …" now counts as an example.

Test set: 48 → 45 contexts, to stay within the 60 setup offers after the rehearsal's use.

## After the run
An independent agent reviews open-ended replies with the system hidden (sensitivity analysis; the deterministic results stay primary).
