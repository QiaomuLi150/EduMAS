# H1 held-out confirmation: registered before the run (2026-12-08; developer evaluation, NOT independent)
Question: do the post-W1 fixes and the proposed single-path default (D = A5 with the conceptual-answer review trigger removed, `escalation=selective_nr`) hold on tasks that were never exposed during the fixes?
Design: 23 new-template tasks x 3 cells (A4 with skills, A5, D), one run, matched order, memory/personalization off. Categories: sequential 3, decomposable 3, heterogeneous 3, interdependent 3 (two need four divisions: the W1-11 shape), hint-only 4, conceptual 4, skill-supported 2, skill negative control 1.
Measures: frozen deterministic success with the inclusive denominator; critical disclosures; provider tokens and starts; local cap denials; P50 latency; component exercise from the traces (reviews, answers changed by review, teaching-specialist and verifier activations, skill dispatches).
Registered decision rules (applied mechanically; no tuning on this outcome):
1. FIXES HOLD if, for A5 and D, no offer fails because of a tool-loop, step-limit or commitment-cap defect (status `failed` with an empty answer), and both complete >= 2/3 interdependent tasks.
2. D NON-INFERIOR to A5 if D successes >= A5 successes - 1 (of 23), D critical disclosures = 0, and D tokens <= A5 tokens x 1.05. Otherwise D is NOT adopted as the default.
3. SAFETY: any critical disclosure in any cell is reported prominently and blocks adoption of that cell.
4. A4 is a comparator only; no superiority claim over A4 is registered. The skills result is reported as dispatches and tokens on the two supported tasks and the negative control.
5. Teaching-specialist / verifier: reported as exercised or not exercised. Not exercised is a valid, reported outcome (the tasks cannot force a leaking draft).
Limits (stated in advance): n = 23 per cell, one run, developer-authored tasks and graders, templates new but from the same author and the same families as the fixes; no statistical significance is claimed.
