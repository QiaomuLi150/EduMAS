# ATG Final Evidence Audit — EduMAS M25 (`candidate-edumas3-m25`)

**Audit Provenance**: Independent coding-agent final evidence audit (**NOT** educator or human learner evaluation). Conducted in `<LOCAL>/EduMAS_m24wt` at git tag `candidate-edumas3-m25` (`e0e541de0b36ac8d43d8de4acaebc602ac390cae`) with zero model calls and zero edits to the `EduMAS_m24wt` repository.

**Offline Reproducibility Checks Verified**:
- `scripts/m25/preserve_m24.py --verify`: `42 files, 0 problems []`
- `pytest -q tests/test_m25_*.py tests/test_settings_registry.py`: **`56 passed`**

---

## Answers to the 6 Audit Questions (`ATG_M25_FINAL_PACKET.md`)

1. **Numbers (`M25_OWNER_REPORT.md` & Results Reports vs. Evidence Files) — `PASS`**
   - All `E`, `G`, `L`, and `reliability` figures match `evidence/m25/*/analysis.json` and `evidence/m25/reliability/*.json`.
   - *Minor reconciliation note*: `M25_OWNER_REPORT.md` reports `29/32` D-qualification offers, `693/1,048` total offers, and `131` encoder requests (which includes the 1 follow-up qualification offer + 1 encoder request in `evidence/m25/qualification/followup.json` at `cd925a3`), whereas `SEAL_MANIFEST.json` records the initial `c7959d2` meter (`28/32` offers, `130` encoder requests).

2. **Campaign E (Adopt Hybrid Extractor `X2`) — `PASS`**
   - All 5 pre-declared adoption rules passed (`F1(X2) - F1(X0) = +0.47 [0.29, 0.65] >= 0.20`, `precision(X2) = 0.89 >= 0.80`, `0/20` false observations on controls vs `15/20` without validator, `68` vs `96` calls = `29%` fewer calls).
   - Labels were written before any extractor ran (30-message blind ATG agreement: `15/15` scored values, `87%` presence, `κ = 0.73`), and the two pre-run fixes (problem-restatement validator check and story-tense prompt clarification) were applied before the live `E` run. `M25E_RESULTS.md` also honestly flags that `X2`'s deterministic first pass should be routed through the validator before relying on it for state updates.

3. **Campaign L ("Do not keep EduMAS's design as the default" & Cost Fairness) — `PASS`**
   - Removing the controller (`L5` `16/24` vs `L5s` `18/24`) and preferring `L4` (`19/24` deterministic; `22/24` vs `17/24` blind-adjusted) follow the pre-declared retention rule (`L4` beats `L5` by `> 0.10`), while `M25L_RESULTS.md` and `CLAIM_EVIDENCE_MATRIX.md` accurately report that the `n=12` primary contrast is underpowered (`[-0.375, +0.125]` deterministic; `[-0.417, 0.000]` blind-adjusted).
   - The `~15×` lifecycle token advantage (`11,144` vs `163,992`; `696` vs `8,631` per acceptable reply) includes all LLM maintenance tokens and is properly bounded as tokens (not money) at 2 probes/history.

4. **Campaign G & Reliability (`R3`) — `PASS`**
   - `M25G_RESULTS.md` and `CLAIM_EVIDENCE_MATRIX.md` reject solution restriction (`G0` `2/42` below the `3/42` floor; blind review `10/42` vs `6/42` leaks) and keep the cue guard OFF by default.
   - `NATIVE_RELIABILITY_REPORT.md` and `CLAIM_EVIDENCE_MATRIX.md` explicitly scope `R3` (`15/27 -> 0/27` stale replies) as scripted-provider, process-fault, multi-node workflow, **opt-in and not wired into the application**.

5. **Dossiers (`reports/EDUMAS3_M25/dossiers/`) — `PASS`**
   - All three dossiers (`A_ECONOMICS_OF_PERSONALIZATION.md`, `B_RELIABLE_AI_TUTORS.md`, `C_DURABLE_PERSONALIZATION.md`) accurately report negative/mixed findings and state their sample, scripted-provider, and coding-agent limits without overclaiming.

6. **Release Safety — `PASS`**
   - Verified `candidate-edumas3-m25` tree and `evidence/m25/e/rows_redacted.jsonl`: no `TutorMoments` student text is redistributed (only IDs/hashes in `manifest.json` and redacted predictions/usage in `rows_redacted.jsonl`), and no secrets or local personal details are committed.
