# Dossier A, M27 addendum: what personalisation cost, and what it bought

Extends `../../EDUMAS3_M26F/dossiers/A_ECONOMICS_OF_PERSONALIZATION.md`.

## Problem
Does a structured record of each student beat letting a model keep notes about them?

## Alternatives
A typed record plus rules that choose the teaching move (EduMAS); or an AI-written profile plus a strong tutoring prompt.

## Experiment
60 new cases, both tutors given the same textbook search, replies judged blind.

| | Typed record + rules | AI-written profile |
|---|---|---|
| Subject, acceptable (of 36) | 32 | 28 |
| Teaching, acceptable (of 24) | 7 | 6 |
| Answer give-aways | 14 | 6 |
| Model calls (60 replies) | 134 | 101 |
| Prompt tokens (60 replies) | 173k | 249k |

Preregistered conclusion: **no demonstrated difference**.

## Failure analysis
An earlier round had favoured the typed record (24 of 29 against 16 of 29 on personalised cases). New cases and a stricter reviewer did not reproduce that. The rival also gave answers away less often.

## Decision
Keep the typed record for what it demonstrably does: a student can see, correct and delete each item. Do not claim it teaches better, and do not quote the earlier token advantage.

## Limits
Synthetic students, short histories, one model. Token counts depend heavily on how many replies each stored message serves.
