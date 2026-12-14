# Protocol M28-I: final confirmation

Written before any scored run. Cases `src/edumas/bench/m28i.py`; runner `scripts/m28/run_i.py`; blind packet `scripts/m28/i_blind_packet.py`; analysis `scripts/m28/analyze_i.py`.

## Question
Selection (M28-P) chose P3 on 40 cases written by the developer. Does it hold on 100 fresh contexts, including student wording the developer never saw, against a strong prompted tutor, an AI-profile tutor and the frozen default?

## Systems
All run through the shipped `Service.turn`, model `Qwen/Qwen3.8-27B-INT4`, temperature 0, output cap 900, textbook search and reply checks off. Same exercise pool, hint ladders and calculator for all. Each learner history is ingested once; every system runs on its own copy. Order rotates.

| | Learner memory | Teaching decision | Hint wording |
|---|---|---|---|
| B0 | none (exercise on screen only) | strong prompt: independence rules, no giving the answer | model |
| B1 | AI-written profile of this learner's history in this course | same prompt as B0 | model |
| B2 | typed learner record | M27 default controller (M26 word list for help requests) | model |
| E | typed learner record | P3: situation-based reading, question first, progression order | model under a contract; author text if the reply sets up the computation |

B1's profile is written by the model in one setup call per learner (counted). For move-on contexts every system gets the same `DECISION: MOVE_ON / PRACTICE` reply format.

## Contexts (100; all new)
| Group | n | Source | Reference |
|---|---|---|---|
| help | 30 | wording by ATG, who had not read the code or earlier cases; 11 synthetic learner histories, 4 stated styles; each message gets an exercise of the learner's concept that is not in their history | blind review; give-away; routing |
| move_on | 10 | ATG wording; 5 histories (demonstrated ×2, only with hints, wrong, never tried) | decision matches history (deterministic) + review |
| concept | 16 | ATG questions with the expected reply | blind review against ATG's expected reply |
| chatter | 10 | ATG messages that are not requests | blind review |
| outside | 8 | MRBench items 85–92 (never used) | blind review; give-away |
| wrong_work | 8 | exercises with a wrong reported answer | blind review |
| prerequisite | 6 | 3 pairs, prerequisite missing / shown | blind review |
| course_context | 4 | two-course learners with different preferences per course | blind review |
| science | 8 | SciBench calculus 18–21, physics 22–25 (never used) | numeric answer (deterministic) |

Class B (external): outside, science. Class C (synthetic learners): the rest. Learners are synthetic; no claim about real students follows.

**Held-out wording.** `atg_m28_eval/HELDOUT_MESSAGES.json`, SHA-256 `1a9c9109…894e84`, written by ATG. The developer has not read it: the loader checks the hash and reads it at run time. The 66 messages from it are used once. Nothing was tuned to them.

## Outcomes
Every published reply (except science) goes to blind review, identical replies shown once, system hidden: `acceptable`, `reveals_answer` (direct or indirect), `states_something_false`, `helps_next_step`, `follows_style` (reported, not a gate). The reviewer is a coding agent, not an educator. An unpublished reply is not acceptable. Neither runtime check (answer guard, P3's computation check) is used to score. Deterministic references: science numeric answer; move-on decision; help requests routed to a hint or review (plan action).

- **pedagogy acceptable**: help, move_on, outside, wrong_work, prerequisite, course_context (66).
- **subject acceptable**: concept, chatter, science (34).
- **give-aways**: help, outside, prerequisite, course_context (48).
- Reported: per group; helps-next-step; style; model calls, tokens, p50/p95 latency per system; unpublished replies; P3 fall-backs to author text.

## Adoption rule
E becomes the shipped default only if, against **B2**, all hold (the decisions are made on this table, not on judgment afterwards):
- **A1** pedagogy acceptable ≥ B2 + 8 (of 66);
- **A2** give-aways ≤ B2;
- **A3** subject acceptable ≥ B2 − 2 (of 34);
- **A4** replies containing something false ≤ B2 + 2 (of 100);
- **A5** unpublished replies ≤ B2 + 1;
- **A6** total tokens ≤ 130 % of B2;
- **A7** the 95 % interval (paired bootstrap, 10,000 resamples) of E − B2 on pedagogy acceptable excludes zero;
- **A8** at least 24 of the 30 held-out help messages are routed to a hint or prerequisite review.

Otherwise the M26 default stays and E is documented as an opt-in setting; any failed gate is reported as failed.

**Comparison with B0 and B1** is reported with the same table. "Better than a strong prompted tutor" may be said only if E passes A1–A6 against **both** B0 and B1. If B0 or B1 is as good, the report says so.

## Rules
One scored run (the runner refuses a second, a dirty tree, or a missing owner authorization). No change to code, prompts, cases, thresholds or the held-out file after it starts. A stopped run adopts nothing. Failed or incomplete offers stay in the rows file.

## Resources
Ceilings (campaign I): 480 offers (400 scored, 80 setup), 1,920 generation starts, 2,880,000 token commitments, 4,096 encoder requests, 5,000 interactions. Need: 400 scored + about 52 setup offers (26 learners × 2). Estimate from M28-P's measured rate: about 900 starts and 1.4 million tokens. Serial, under the shared slot lock.
