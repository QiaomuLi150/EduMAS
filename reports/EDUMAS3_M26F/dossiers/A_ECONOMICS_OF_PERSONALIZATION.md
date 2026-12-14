# Dossier A — What persistent personalization costs, and what you get for it

Follows the M25 dossier of the same name, where our cheap design lost on quality.

## Observed failure
In M25 a deterministic learner state used 15 times fewer tokens than an AI-written profile, but gave worse replies (17 vs 22 of 24). The cause was the cheap part: pattern rules did not understand paraphrase. "Show me one done and I can copy the method" matched nothing.

## Competitive alternatives
| | Learner information | Who picks the teaching move |
|---|---|---|
| F0 | AI-written JSON profile, updated every 16 messages | the model |
| F1 | typed record; rules first, model when they find nothing, validator | deterministic controller |
| F2 | same record as F1 | the model, within constraints |

## Implementation
The model may propose; it may not decide what is stored:
```python
# src/edumas/edu/profile_extract.py
span = _norm(it.span).strip(" .?!,\"'")
if not span or span not in _norm(message): return "span_not_verbatim"
if it.speaker != "self": return "not_own_statement"
```

## Controlled experiment
16 synthetic histories (8–56 messages), two requests each, same model and limits, decision rule fixed before the run. `PROTOCOL_M26P.md`.

## Measured result
![Acceptable](../figures/p_acceptable.svg)

A tie: 18, 18, 17 of 32. Then the cost:

![Tokens](../figures/p_tokens.svg)

**Fixing the quality problem removed the cost advantage.** Reading messages with a model costs a call on about half of them (228 calls against the profile's 32).

| Per | Typed record | AI profile |
|---|---|---|
| stored message (tokens) | ~161 | ~62 |
| reply (tokens) | ~1,780 | ~2,470 |

So the typed record is cheaper only when there is more than about one reply per 7 messages. In the later end-to-end evaluation, with more replies per message, it used 131,150 tokens against 164,523:

![Integrated tokens](../figures/i_tokens.svg)

## Trade-off
The AI profile knew the current preference far more often (15/16 against 9/16) before our fix. What the typed record buys is not quality: every belief traces to a sentence or a graded attempt and can be corrected or deleted by itself. And with a controller acting on it, fewer replies gave the answer away:

![Give-aways](../figures/p_giveaways.svg)

## Operational guidance
1. Count **maintenance** tokens, not just reply tokens. A design can win per reply and lose overall.
2. Measure your replies-per-stored-message ratio first; it decides which design is cheaper.
3. If you need per-item correction and deletion, a typed record is the practical way. If you need only quality, a short AI-written profile is a strong, simple baseline that we did not beat on replies in this comparison.
4. Do not carry cost claims across versions: our M25 "15× cheaper" became false once the extractor improved.

## Reproduce
```
python scripts/m26/analyze_p.py results/m26f/p/live /tmp/p.json      # or read evidence/m26f/p/analysis.json
python scripts/m26/analyze_p_blind.py
python scripts/m26/figures.py
```
Limits: synthetic learners, one model, one run each, tokens not money, per-message figures are estimates from these runs.
