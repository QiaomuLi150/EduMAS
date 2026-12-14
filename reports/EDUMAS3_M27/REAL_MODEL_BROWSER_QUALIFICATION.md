# Real-model browser qualification (M27-R)

**Result: PASS for application mechanics (23/23). It does not qualify teaching quality.**

Path tested: Chromium → Streamlit → HTTP → tutor server → SQLite → `Qwen/Qwen3.8-27B-INT4`, at commit `0a36e2b`. One run. Script `scripts/m27/browser_real.py`; evidence `evidence/m27/r/` (results, transcript, three screenshots).

## What was exercised
| Requirement | Configuration | Result |
|---|---|---|
| Mechanics: exercise, wrong answer, hint, answer after help, new unaided exercise | release | pass; the helped answer was not counted as unaided |
| Calculus: course switch, exercise, answer, explanation | release | pass |
| Preferences, global and per course | release | pass; calculus record not shown in mechanics |
| Server restart, page reload, resume by session code | release | pass |
| Correct an answer, delete a record | release | pass |
| Course provenance ("not yet reviewed by an educator") | release | shown |
| Textbook sources can be inspected | optional features on (`k1`, `det`) | pass |
| Per-check results, no blanket "verified" badge | optional features on | pass |
| Fallback notice when a check fails | optional features on | **not triggered** in this run; covered only by scripted tests |
| No page errors | both | pass |

## Resources
11 turns, 19 model requests, 49,595 tokens booked, 3 encoder requests (ceilings 20 / 80 / 120,000 / 128). Turn time: median 9.6 s, maximum 15.5 s.

## What reading the replies showed
1. **A give-away passed the check.** The reply ended "what value do you get when you multiply 3 kg by 10 m/s²?", and the screen showed "Checked: Answer not given away". The label was changed after the run to say what the check does: it looks for known patterns and misses some. The detector itself was not changed. This matches the blind review in experiment C.
2. **A finished exercise was offered again.** After an unaided correct answer on the second block exercise, the tutor re-offered the first one.
3. A wrong answer got a guiding question rather than a bare correction, and a correct answer was confirmed and followed by a new problem.

## Limits
One scripted session, one browser, one model, one user at a time. Not a test of concurrency, accessibility, security or learning.
