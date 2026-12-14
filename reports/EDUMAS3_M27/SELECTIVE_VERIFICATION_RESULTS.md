# Selective verification results (experiment B)

Protocol `PROTOCOL_M27V.md` with amendment 1; evidence `evidence/m27/v/analysis_final.json`, `judgments.json`. 50 contexts, 5 arms, one run.

**Status: FAIL against the adoption rule. Verification stays off by default.**

| | V0 (M26) | V0g (textbooks, no checks) | V1 (+ deterministic) | V2 (+ model check always) | V3 (+ model check on risk) |
|---|---|---|---|---|---|
| Acceptable, of 50 offered | 44 | 43 | 43 | 43 | 43 |
| Escaped critical errors | 3 | 2 | 1 | 1 | 1 |
| Published | 47 | 47 | 46 | 46 | 46 |
| Model checks | 0 | 0 | 0 | 48 | 32 |
| Model calls | 121 | 113 | 115 | 161 | 149 |
| Prompt tokens | 100k | 147k | 151k | 190k | 184k |
| Median latency, s | 12.6 | 14.1 | 12.8 | 14.4 | 13.5 |

Gates against V0g: G1 (at least 3 fewer escaped errors) **failed** for V1, V2 and V3: each removed 1. G2 (usefulness), G3 (good answers withdrawn) and G4 (cost) held.

## Reading
- The tutor made few errors on this set, so there was little to catch. 50 cases cannot show a small reduction; they rule out a large one here.
- The model check added 30–40% more calls and removed no error that the deterministic checks had not.
- The one error left in V1–V3 is a hint that leaves only trivial arithmetic, which no check recognises.

## What this does not say
It does not say verification is useless. On planted faults the deterministic checks catch 77% with 0.6% false alarms (`VERIFIER_FAULT_QUALIFICATION.md`). Planted faults are much more frequent than real ones.

## Decision
`EDUMAS_ASSURANCE=off` by default. `det` remains available: no extra model calls, per-check results shown in the app.

## Limits
Reviewer is a coding agent. Groups of 10. One model, which is also the checker in V2/V3.
