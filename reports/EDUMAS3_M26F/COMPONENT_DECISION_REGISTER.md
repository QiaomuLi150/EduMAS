# Component decisions (final, replaces the M25 register)

| Component | Decision | In the app? | Basis | Changed since M25 |
|---|---|---|---|---|
| Typed learner record (sources, inspect, correct, delete), per course | Keep | on | M26-P tie on quality; traceability is a product requirement | now per course |
| Deterministic teaching controller | **Keep** | on | M26-P blind review: 2 give-aways vs 6 without it; M26-I | M25 said remove. Removing it let a reply give the answer away; reverted |
| Answer extraction: rules, then model, then validator | Ship | on | M25-E F1 0.83 vs 0.36; M26 real-model check | wired in |
| Preference and goal extraction by model with grounding checks | Ship | on | 15/15 on new phrasings after the fix | new |
| Full learner record in the prompt (`p1p`) | Ship | default | the setting that was evaluated | app default corrected from `p3` |
| Selected-evidence context (`p3`) | Experimental | off | not evaluated in M26-F | |
| Version check on crash recovery and at publication | Keep | on durable turns | M25: stale replies 15/27 → 0/27; M26-F real model 4/4 | wired in |
| Checkpoint recovery, epoch fencing, idempotent submission, index intents | Keep | on | M25 fault runs; M26-F reliability report | |
| Output answer guard | Keep, **known weak** | on | misses answers given in words or as a last step | |
| AI-written learner profile | Not shipped | benchmark code only | M26-P tie; more tokens per reply; not traceable per item | M25 had recommended it |
| Model-chosen teaching moves | Not shipped | off | M26-P | |
| Specialist agents, background consolidation, hidden-solution generation, restricted context, cue guard, naive retry, retrieval memory for preferences | Off | off | M20–M25 evidence | |
| Mastery states as a performance predictor | **Do not present as one** | shown as a summary of evidence | EdNet: AUC 0.726 vs 0.743 for running accuracy | new |

Switches: `configs/release.env`. Architecture rationale: `FINAL_ARCHITECTURE_DECISION.md`.
