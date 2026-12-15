# Reproducing the numbers

What you can re-run, what it proves, and what you cannot re-run. Nothing here needs a licence decision; no step downloads a model.

The honest summary: **the tables in the reports can be recomputed from the recorded rows and judgments, and the code can be re-tested; the live model runs and the reviewing coding agent's judgments cannot be repeated by a third party**, because they depend on one local model server, one reviewer's message files (not distributed) and a single pass of blind judgments. A re-run against a live model gives different replies; the comparisons were one run each and say so.

| Level | You need | You can reproduce | You cannot |
|---|---|---|---|
| 1. This repository only | Python 3.12 and `requirements/dev.lock` | the test suite, seven of the nine analyses in a full checkout (K, L, M, N, O, the final defect check and the final confirmation) and five in the sanitized release copy (K, N, O, the final defect check and the final confirmation), the figures, the code excerpts of the articles, the defect reproducer | anything that calls a model |
| 2. + the public benchmark files | `data/raw/mrbench/MRBench_V2.json` (and, for the release scanner, the SciBench and MathDial files) obtained from their original sources | analyses I and P | |
| 3. + the Git history | a clone with the tags `candidate-edumas3-m28` and `candidate-edumas3-m28.1` | the seal check and the differential against the sealed source | (the sanitized release copy has no history, so neither can run there) |
| 4. + Docker | Docker with Compose; the build downloads Python packages from PyPI | the container qualification with the scripted stand-in model | inference evidence: the stand-in is not a model |
| 5. + a model server | an OpenAI-compatible server, the reviewer's message files, the ledger and operator scripts | a new live experiment | the reviewer's judgments, the exact replies, the single-use campaigns already spent |

## 1. The repository alone
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements/dev.lock
export PATH=$PWD/.venv/bin:$PATH
bash scripts/ci.sh                                    # the whole suite; set EDUMAS_TEST_PG_DSN / EDUMAS_M25_QDRANT_URL to include the PostgreSQL and Qdrant tests
python scripts/m28/reproduce_analyses.py              # re-runs every analysis on the committed evidence and compares it with the committed analysis.json
python scripts/m28/figures.py --check                 # the three article figures, regenerated from evidence/m28/
python scripts/m28/verify_excerpts.py                 # every code excerpt in the articles is an exact slice of the source it names
python -m pytest -q tests/test_m28f_p9.py tests/test_depth_preference_reaches_the_prompt.py     # the direct-explanation defect reproducer and the p9 candidate's behaviour
```
`reproduce_analyses.py` prints one line per round: `REPRODUCED` (the output equals the committed analysis), `DIFFERENT` (it does not; the exit status is 1) or `SKIPPED` with the reason (an input is not in this copy, or the round needs a benchmark file that is not distributed). A skipped round is not a pass. The sanitized release copy leaves out the recorded rows of rounds L and M (they quote benchmark text and the release scanner removes them; `RELEASE_MANIFEST.json` lists them), so there those two rounds are skipped as well and K, N, O, the final defect check and the final confirmation reproduce.

How the case list is found: each analysis needs to know which group every context belonged to. The case builders read that from the reviewer's message files, which are not distributed. Where such a file is missing, the analysis reads `evidence/m28/<round>/cases.json` instead: the same contexts, in the same order, with their group and exercise id and **no message text** (`scripts/m28/case_meta.py` writes it and refuses to write a message). Only a *missing* file falls back; a file that is present but is not the frozen one still fails. `tests/test_m28_analyses_reproduce.py` makes the reviewer's file "missing" and shows the analysis is unchanged, and checks that the tables hold labels only. `tests/test_m28_analyses_reproduce.py` runs the same comparison in CI and includes a negative control: change one recorded judgment and the round no longer reproduces.

What this shows: the numbers in `reports/EDUMAS3_M28/` follow from the recorded rows and the recorded judgments by the code in `scripts/m28/analyze_*.py`, which implements the protocol written before the run. What it does not show: that the judgments were right, or that another reviewer would agree.

Some tests compare against the revision of the checkout (`EDUMAS_SOURCE_REVISION`, default `git rev-parse HEAD`), and the older M15 readiness tests call Git directly, so the suite is meant to run in a Git checkout. In the history-free release copy first give it a new, empty history (`git init && git add -A && git commit -q -m copy`), as the clean-room qualification did. One durability test (`test_m14c_process.py::test_sigkill_midrequest...`) is sensitive to machine load; if it fails on a busy host, run it alone before drawing a conclusion (the CI record in `evidence/m28/f/` shows exactly this).

## 2. The public benchmark files
Analyses I and P rebuild their case lists from the MRBench file. Obtain it from the benchmark's own distribution, place it at `data/raw/mrbench/MRBench_V2.json` (the folder is git-ignored; the benchmark's text is never redistributed here), and run `python scripts/m28/reproduce_analyses.py --only i,p`. Do not copy benchmark answers into any retrieval corpus: textbook search is off in every M28 arm. Tests that need the benchmark files skip when they are absent ("benchmark files are local only"); the release scanner (`scripts/m27/release_scan.py`, run by `scripts/m28/release_export.py`) compares every exported file with the local benchmark and textbook text and drops any file that quotes it, and refuses to run when it has no local text to compare with.

## 3. The seals and the differential (needs Git history)
```bash
python scripts/m28/verify_seals.py                    # both candidate tags still point at the recorded commits; every sealed file, read from the tag, has its recorded SHA-256
python scripts/m28/sealed_diff.py                     # is the current source behaviourally the same as sealed M28.1 at the levels it has? (scripted model, about two minutes)
```
The differential builds the sealed tree and the current tree, runs the same scripted scenarios through both, and compares prompts, extraction, template, contract, guard decision and reply. It also prints the difference the p9 candidate makes inside the current tree (expected: three scenarios). **Scripted equivalence is not live equivalence**: it shows the same code path and the same prompts, not the same model behaviour. `--now-rev REV` builds the "current" side from a revision; `--now-rev c564375` is the negative control (the commit with the depth-preference regression) and must fail.

## 4. The container (needs Docker)
```bash
bash scripts/m28/container_qualify.sh                 # builds the three images, starts the stack with the stand-in model, smoke-tests it over HTTP, restarts the api, checks state survived, removes only its own stack
```
It uses its own compose project and ports on `127.0.0.1`, touches no other container, image or volume, and writes `results/m28/container/`. The stand-in server (`scripts/stub_llm_server.py`) is scripted: nothing it returns is evidence about a model. Its result for the final revision is in `reports/EDUMAS3_M28/EXACT_CANDIDATE_APPLICATION_AND_RECOVERY.md`.

## 5. Live runs (what exists and why they are not repeatable)
Every live experiment followed the same shape: a protocol and its thresholds were frozen in a commit; the reviewing coding agent (which had not seen the code, the earlier cases or any result, and also graded the replies, so it is not an independent reviewer) wrote a fresh message file whose SHA-256 was then frozen in the code; an operator ran every arm through a serial, metered pipeline (`scripts/m28/meter.py`: every request is booked against a hard ceiling before it is sent; the operator is single-use) and a blind packet was built (`scripts/m28/*_blind_packet.py`: identical replies deduplicated, order shuffled, arm labels removed); the reviewer judged the blind packet; a preregistered analyzer produced the table.

To run a new experiment of your own: write your own message file, put its hash in the case builder, change the campaign identity in `meter.py`, and expect different replies. The committed `HELDOUT_*` hashes are listed in `reports/EDUMAS3_M28/DATASET_AND_BASELINE_REGISTRY.md`; the files themselves are the reviewer's and are not distributed, so the case builders (which a live run needs) refuse to run without them; the analyses of a finished round do not need them (see level 1). This is deliberate: a case list the developer has read is a development set, not a test.

Settings for a live run against a local server: `EDUMAS_LLM_BASE_URL=http://127.0.0.1:<port>/v1 EDUMAS_LLM_MODEL=<model id>`. The model the evidence was produced with is `Qwen/Qwen3.8-27B-INT4`; another model is a different experiment.

## What was never measured
No human used the system, so nothing here says anything about learning. The learners in every experiment are scripted or synthetic; the course content has not been reviewed by an educator; the reviewer is an AI agent. Intervals are wide, and no comparison here shows two systems to be equivalent. See `reports/EDUMAS3_M28/CLAIM_EVIDENCE_MATRIX.md` for the claim-by-claim list of what each piece of evidence supports.


## Commands verified in M28-R and re-verified inside the v0.1.0 export (earlier analyses)
The M25 and M26 reports and evidence behind contributions A and B are part of the public copy (the v0.1.0 exporter includes them; the scanner still drops anything that quotes restricted text, and a separate 10-word comparison against the local TutorMoments, EEDI and M25 case files found no overlap).
Run from the repository root on the revision that carries this file. "Reproduced" means the regenerated analysis equals the committed `analysis.json`.
| Result | Command | Outcome |
|---|---|---|
| M25 experiment 1 (memory representations) | `mkdir -p results/m25 && cp -r evidence/m25/l results/m25/l && python scripts/m25/analyze_l.py` | reproduced |
| M25 figures | `python scripts/m25/figures.py` | seven figures regenerated, byte-identical |
| M26 16-history comparison | `python scripts/m26/analyze_p.py evidence/m26f/p /tmp/p.json test` | reproduced |
| M26 45-context comparison | stage `evidence/m26f/i` with `rows_redacted.jsonl` copied to `rows.jsonl`, then `python scripts/m26/analyze_i.py <dir> /tmp/i.json` | reproduced |
| M25 reader (96 live cases) | `python scripts/m25/analyze_e.py` | **does not run here**: needs the local case file (`data/edupersonal/m25e/local/cases.json`) built from the public corpora |
| M27 experiment 4 | `python scripts/m27/analyze_i.py <rows>` | **does not run here**: the recorded rows are not distributed; the committed record is `evidence/m27/i/analysis_final.json` |
| Long-history timings | `python scripts/m27/profile_state.py` | a re-measurement that needs PostgreSQL and overwrites `evidence/m27/state_profile.json`; numbers vary with host load |
