# Real-model console tour: run record

These five screenshots are the same tour as the stand-in set one level up, run against a real model with synthetic learners. Nothing in them was edited: the tutor's wording is the model's own.

| | |
|---|---|
| Date | 2026-12-29 (UTC) |
| Model | Qwen3.8-27B in BF16 (the model family the project qualified, here the BF16 build rather than INT4), served by vLLM as `edumas-qwen38-bf16`; that served name is what the console header shows |
| Learners | synthetic only (one new learner, Calculus I, SQLite in a temporary directory) |
| Application source | identical to `main` at a8c97cd (merge of PR 17); only `scripts/ui/console_tour.py` differs on this branch. The header's revision pill reads `7495be5`, the branch commit that added `--model-url`. |
| Command | `PYTHONPATH=src python scripts/ui/console_tour.py --model-url http://127.0.0.1:8010/v1 --model edumas-qwen38-bf16` (output defaults to `docs/assets/console/real/`) |
| Browser | headless Chromium through Playwright; the tour was given the already-installed browser binary through `EDUMAS_TOUR_CHROMIUM` |
| Image processing | PNGs reduced to 256 colours with the same step as the stand-in set (`save()` in the tour); no other change |

## Tour output (as printed)

```json
{
 "mode": "real model",
 "model": "edumas-qwen38-bf16",
 "checks": {
  "loads_and_ready": true,
  "model_server_ready": true,
  "real_model_shown_not_stand_in": true,
  "five_replies": true,
  "record_shows_concept": true,
  "decision_shown": true,
  "removal_marks_decision_stale": true,
  "trace_shown": true,
  "no_page_errors": true
 },
 "notes": {
  "exercise_pinned": true,
  "preference_recorded": true,
  "decision_shown_for_reply": 2,
  "teaching_move": "Socratic question",
  "decision_consistent": true
 },
 "errors": [],
 "screenshots": "<temporary folder the PNGs were first written to>"
}
```

"checks" are what the application itself must pass. "notes" depend on what the model chose to say or do and never fail the tour. The `screenshots` value is shortened here: it was a temporary folder, and the PNGs were copied into this directory unchanged apart from the colour reduction.

## Runs
1. First run: all checks passed, but in screenshots 02 to 04 the opening lines of the selected reply were hidden behind the pinned exercise card (the real model's reply is longer than the stand-in's, and the message pane stays scrolled to the bottom). Discarded.
2. Second run, after adding a real-model-only step that scrolls the selected reply into view before the decision screenshot: all checks passed. These are the screenshots kept. In 01 the top of the second reply sits under the pinned card, as in the stand-in set: that is scroll position, not missing text.

No reply text was edited, replaced or regenerated. **The model's wording varies from run to run**, so a rerun gives different replies and possibly a different teaching move; the plan, record and trace panels come from the application and follow from whatever the model said.
