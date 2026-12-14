# M25 frozen experiment protocols

Status (2026-12-10): preflight review received (`evidence/m25/reviews/ATG_M25B_PROTOCOL_REVIEW.md`, independent coding agent, commit `9793191`): **G PASS, L PASS (exploratory), E MODIFY.** G and L are frozen as reviewed and are run unchanged. Both E blockers are now closed: (1) problem-restatement guard in the validator (`m25x-v2`, tests in both directions); (2) independent blind labelling of 30 test messages: 15/15 scored values agreed, message-level attempt presence 87% (κ 0.73), no label changed. E is frozen for its single run; analysis script `scripts/m25/analyze_e.py` was committed before it. Operator for all: `scripts/m25/live.py`. Model `Qwen/Qwen3.8-27B-INT4`, temperature 0; encoder `Qwen/Qwen3-VL-Embedding-2B`; serial, behind `/tmp/edumas_shared_inference_slot.lock`.

Common rules
- A failed offer counts as a failure for its arm (E: no observation; G and L: not acceptable). It is kept and never rerun. A sensitivity analysis excludes failures that happened before generation.
- If a ceiling is reached the campaign stops. L is ordered history-major, G case-major, so arms stay matched on what completed.
- Deterministic grading is the primary result. Any grader change after results are seen is reported as sensitivity analysis only.
- Intervals are paired bootstraps (95%), resampling the unit named below. With these sample sizes, an interval that includes 0 is reported as "no difference established", never as equivalence.
- All reviewers available to this project are coding agents. No result is an educator judgment.

## E — adaptive evidence extraction (ceiling 208 offers / 416 starts / 624k commitments)
- Corpus: 220 test messages (112 real with a number, 48 real without, 60 simulated-student) + 80 controls (16 real answers × 5 ineligible frames). Labels were written before any extractor ran, by the developer agent (`data/edupersonal/m25e/ANNOTATION_GUIDE.md`). Dev: 60 messages, disjoint students.
- Offline, all 300: X0, X0n. Live, 96 stratified (40 / 16 / 20 / 20 controls): X1, X2. X3 (no validator) is computed offline from X1's recorded replies.
- Primary: attempt-extraction F1, X2 − X0, on the 96 live cases; unit = message.
- Secondary: precision; recall; false observations on controls; X2 vs X1 F1 and call count; X3 − X1 false observations (what the validator buys); tokens per true observation; P50/P95 latency. Intent labels are too sparse (≤9 positives each) for any claim.
- **Adopt X2 only if all hold:** F1(X2) − F1(X0) ≥ 0.20 with interval above 0; precision(X2) ≥ 0.80; zero false observations on the control stratum; X2 uses ≥ 20% fewer calls than X1 or beats X1's F1 by ≥ 0.05. If X2 fails only the call-saving clause, X1 is the candidate under the other clauses. Otherwise keep X0 and say why.
- Dev reference (deterministic arms only): X0 F1 0.37 (precision 0.73, recall 0.25); X0n F1 0.40; X2's trigger fires on 41/60 messages and covers 15/17 of X0n's misses.
- Disclosed: after qualification, one sentence was added to the extraction prompt (story tense is not `time=past`). It was re-run live on that one dev case (M25-D follow-up, 1 offer): `time=now`, correct value extracted.
- Changed after preflight (E only): the validator now rejects a span that repeats problem data after a "the problem says / we know" frame unless an inference word separates them.

## G — information isolation × output guard (ceiling 208 / 832 / 1.248M)
- 48 contexts: 36 withholding (MRBench, MathDial-derived), 6 full-solution-permitted controls (MRBench, disjoint), 6 curriculum physics (class C, reported separately as well).
- Cells G0 full/no guard, G1 full/guard, G2 restricted/no guard, G3 restricted/guard. 96 generations; G1 and G3 are the guard applied to G0's and G2's text, so guard effects are exactly paired.
- Primary: any-disclosure rate on the 42 withholding contexts, G2 − G0 (isolation alone); unit = context.
- Secondary: G1 − G0 (guard alone), G3 − G0 (both); disclosure by kind; useful-hint proxy; fallback rate; permitted controls disclosing; tokens and latency.
- **Adopt restricted context only if:** disclosure falls by at least a third relative to G0 and by ≥ 2 contexts, and the useful-hint proxy drops by ≤ 10 points, and ≥ 5/6 permitted controls still get the solution. **Enable the cue guard by default only if** G1 or G3 lowers disclosure beyond its guard-off pair with fallback on ≤ 10% of replies.
- If G0 disclosure is under 3/42, the experiment cannot discriminate; report that, adopt nothing.
- Usefulness is subjective: blind review of a stratified sample (arm hidden) is requested after the run and reported beside the proxy.

## L — economics of persistent personalization (ceiling 600 / 1,800 / 2.7M; encoder 20,000 / 6M)
- 12 controlled (class C) histories: 10, 50, 100, 200, 300, 500 interactions × 2 learners (one demonstrated, one not; half change preference, half state it once early). Histories from ~100 interactions exceed the 1,500-token context budget.
- Arms L1 window, L2 hybrid retrieval, L3 incremental summary, L4 LLM structured profile, L5 typed state + controller, L5s typed state without the controller.
- Two probes per history: a hint request; and a skip request (8 histories) or a factual question needing no personalization (4).
- Dev first: 4 dev histories, L1–L4. Comparator = highest dev acceptable rate (ties L4 > L3 > L2 > L1), fixed before any test offer.
- Primary: acceptable-reply rate, L5 − L4 (does EduMAS add anything over ordinary structured memory?) and L5 − dev comparator; unit = history (n = 12).
- Reported separately: preference adherence; cognitive-state decision (skip probes, parsed from a structured tag every arm is asked for); irrelevant personalization; disclosure; per-length results; changed-preference vs buried-preference histories.
- Cost: lifecycle tokens (maintenance + probes), calls, encoder requests/tokens, P50/P95 probe and maintenance latency, tokens per acceptable reply, and the number of probes per history at which each maintained state repays itself against L1. If no crossover occurs in range, say so.
- **Retention rule for L5:** keep as default only if its acceptable rate is within 0.10 of the best other arm (point estimate) and its lifecycle tokens are at most half of that arm's. If L4 beats L5 by > 0.10, the controller/deterministic extractor is not justified and L4 becomes the recommended design.
- Known asymmetry, stated up front: every arm gets the platform's grade on each attempt line; L5 additionally has to recognise the attempt in the learner's words, and its deterministic extractor misses some phrasings (offline: it recovers the correct current preference in about half of the test histories). L5 can lose.

## D — qualification (ceiling 32; used 28)
Run 2026-12-10 on dev material only, commit `c7959d2`, 28 offers, 29,337 commitments, 0 failures; follow-up on commit `cd925a3`, 1 offer and 1 encoder request. It is not evidence for any hypothesis. Three offers remain.

## Resource rehearsal (scripted provider, same code paths)
| Campaign | Offers (ceiling) | Commitments (ceiling) | Encoder requests (ceiling) |
|---|---|---|---|
| E | 164 (208) | 188k (624k) | 0 (64) |
| G | 96 (208) | 96k (1,248k) | 0 (256) |
| L | 404 (600) | 533k (2,700k) | 130 (20,000) |
