# ATG final evidence review: EduMAS M25

Please audit whether the conclusions follow from the evidence. Make no model calls. Answer each with PASS / FAIL and the specific problem.

**Candidate:** git tag `candidate-edumas3-m25`, worktree `<repo>`. Identities in `reports/EDUMAS3_M25/SEAL_MANIFEST.json`.

## Start here
`reports/EDUMAS3_M25/M25_OWNER_REPORT.md`, then `CLAIM_EVIDENCE_MATRIX.md`.

## Recompute (offline)
```
export PYTHONPATH=src:.deps-m24
.venv/bin/python scripts/m25/preserve_m24.py --verify
.venv/bin/python -m pytest -q tests/test_m25_*.py tests/test_settings_registry.py
.venv/bin/python scripts/m25/analyze_l.py && .venv/bin/python scripts/m25/analyze_l_blind.py
.venv/bin/python scripts/m25/analyze_e.py && .venv/bin/python scripts/m25/analyze_g.py && .venv/bin/python scripts/m25/analyze_g_blind.py
.venv/bin/python scripts/m25/figures.py
```
(The analysis scripts read `results/m25/`, which exists in this worktree; `evidence/m25/` holds the committed copies. They rewrite analysis files in `results/`, not in `evidence/`.)

## Questions
1. **Numbers.** Do the figures in the owner report and the four results reports match the evidence files? List any that do not.
2. **E.** Is "adopt the hybrid extractor" justified by the pre-declared rules? Was anything about the rules or labels changed after results were seen?
3. **L.** Is "do not keep EduMAS's design as the default" the right reading, including its uncertainty? Is the stated cost advantage fair?
4. **G and reliability.** Does any text claim more than the evidence allows (especially the restriction result, and the R3 recovery fix, which is not wired into the application)?
5. **Dossiers.** Read `reports/EDUMAS3_M25/dossiers/`. Flag any sentence a skeptical external engineer would call unsupported or overstated.
6. **Release safety.** Does anything committed redistribute restricted data (TutorMoments student text in particular) or contain secrets or local personal details?

## Known already
Two tests in `tests/test_independent_m10_original.py` fail and also fail at the M24 tag. The G disclosure grader has poor live recall (documented). All reviewers, including you, are coding agents.
