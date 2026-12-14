# Dossier A — The economics of persistent personalization: our cheap design lost on quality

## The failure that started it
A tutor that re-reads conversation history pays for it on every turn, and past a few hundred turns cannot fit it. In our offline runs the recent window still contains the learner's stated preference in 100% of 50-turn histories, 50% of 100-turn ones and **0% from 500 turns on** (`evidence/m25/l/offline_scale.json`).

## Alternatives built
| | State | Updated by | Cost shape |
|---|---|---|---|
| L1 | newest turns that fit 1,500 tokens | nothing | per reply |
| L2 | dense + lexical retrieval over all turns | encoder | per reply + embedding |
| L3 | prose summary | LLM, every 25 turns | per history + per reply |
| L4 | JSON profile with source turns | LLM, every 25 turns | per history + per reply |
| L5 | typed observations → derived state → controller | deterministic code | CPU only |

L4's whole "mechanism" is a prompt and a fallback (`src/edumas/bench/m25l.py`):
```python
PROFILE_SYSTEM = ("You maintain a structured learner profile as JSON ... count an attempt as assisted when the line says 'hint used' ... "
                  "The preference is the learner's most recent statement of how they want explanations, however phrased ...")
...
try: state = json.dumps(extract_json(text), separators=(",", ":"))
except (ValueError, json.JSONDecodeError): pass      # unusable reply: keep the previous profile
```

## Experiment
12 synthetic histories (10–500 turns), two probes each, `Qwen3.8-27B-INT4`, identical prompts and budget, every arm shown the platform's grade on each attempt. Thresholds fixed first: keep L5 only if within 0.10 of the best other arm at half the tokens or less.

## Measured
![Acceptable replies](../figures/l_quality.svg)
![Lifecycle tokens](../figures/l_tokens.svg)

L4 22/24, L5 17/24 after blind review (pre-declared grader 19 vs 16). L5 used 11,144 tokens; L4 used 163,992. L5's state builds in 0.2 s for 1,000 turns; L4's maintenance took up to 189 s for one 500-turn history.

## Break-even: LLM-maintained state is not automatically cheaper than sending history
![Break-even](../figures/l_breakeven.svg)

An LLM profile makes each reply small but charges for every new turn. Against a plain window it repaid after 3 replies at 50–100 turns but needed **21 at 500 turns**, because the window's cost stops growing once the budget is full while maintenance does not. If your learners ask one or two things per session, a maintained LLM profile costs more than not having one.

## Root cause of our loss
1. **Patterns do not read paraphrase.** Our state had the right current preference in 5/12 histories; L4 in 10/12. "show me one done and I can copy the method" matched nothing.
2. **The controller amplified bad state.** It turned a "developing" label (on 18 of 19 correct) into "ask for more practice". Removing it (L5s) raised acceptability 16 → 18.

## Decision
Not our default. L4 for quality; our typed state is worth revisiting only with a better extractor (dossier B built one: F1 0.36 → 0.83). **We have not tested that combination, so we do not claim it wins.**

## Where EduMAS did not lose
Cost, latency of maintenance, determinism, and inspectability: every state value traces to an observation. None of those made the replies better.

## Reproduce
```
python scripts/m25/live.py --campaign l          # rehearsal, scripted provider
python scripts/m25/analyze_l.py                  # needs results/m25/l (or copy evidence/m25/l)
python scripts/m25/offline_scale.py              # no model
python scripts/m25/figures.py
```
Limits: synthetic histories, one model, 12 histories, agent reviewer, tokens not money.
