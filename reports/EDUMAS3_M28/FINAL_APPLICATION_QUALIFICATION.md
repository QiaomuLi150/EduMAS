# Real-model application qualification, calculus (M28-R)

**Result: 22 of 22 checks pass. Application mechanics only; teaching quality is judged in `FINAL_EDUCATIONAL_EVALUATION.md`.**

Path: Chromium → Streamlit → HTTP → tutor server → SQLite → `Qwen/Qwen3.8-27B-INT4`, at commit `8c53932`, release configuration with the M28 default (p3). One run, script `scripts/m28/browser_real.py`, evidence `evidence/m28/r/` (results, transcript, screenshots). A scripted dry run passed 22/22 first.

| Requirement | Result |
|---|---|
| Calculus exercise offered | pass (f(x) = x³, f′(4)) |
| Wrong answer recorded as independent and incorrect | pass |
| "I'm lost, where do I even start?" gets a hint, not the answer | pass; the reply did not contain the final number (checked in code) |
| Answer given after the hint is **not** counted as unaided | pass |
| A different exercise is then offered for the unaided check | pass |
| Unaided correct answer recorded | pass |
| Explanation question answered | pass |
| Preference saved globally, and overridden for one course | pass |
| Switching to mechanics shows a clean room, keeps the global preference, hides the calculus record | pass |
| Help request in mechanics ("can you give me a nudge") gets a force-diagram nudge | pass |
| Server restart, page reload, resume by session code keeps progress and preference | pass |
| Correcting an answer changes the record; removing a record deletes it | pass |
| No page errors, no exception box | pass |

## Resources
8 turns, 13 model requests, 24,174 tokens booked (ceilings 20 / 80 / 120,000). No encoder use. Turn time (browser, one user): median 20.3 s, maximum 23.8 s. The M27 run was faster (median 9.6 s) because the host was far more loaded this time (load average above 100 on a shared machine) and each turn includes the page update.

## What reading the replies showed
1. The hint asked a question about the idea ("what happens to the exponent 3 when you apply that rule?") and did not state the answer. This is the intended behaviour.
2. After a hinted answer the tutor said the answer was good and gave a new exercise "on your own, no hints". After an unaided correct answer it moved on.
3. Fault: after "I got 192" (a wrong answer) the tutor asked the learner to walk through their steps rather than saying the answer was not right. The reply was kind but did not tell the learner their answer was wrong. This matches the wrong-answer weakness measured in the blind review.
4. Mechanics course switching: the tutor's first reply on the new course used a table analogy because the stored preference is "analogy", as designed.

## Limits
One scripted session, one browser, one model, one user at a time. Not a test of concurrency, accessibility, security or learning. The prototype has no authentication and must not be exposed publicly.
