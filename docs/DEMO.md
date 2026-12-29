# Demonstration package

Synthetic learners only. Nothing here uses student data, and the application has no real authentication. There are two ways to run the same workflows; **label which one you are using**.

| Path | Replies come from | Use it for |
|---|---|---|
| **Actual model** (default) | the model server you configure (`Qwen/Qwen3.8-27B-INT4` was qualified) | judging how the tutor teaches |
| **Scripted stand-in** (`--profile stub`) | `scripts/stub_llm_server.py`: canned text, **not model output** | checking that the application, records, correction and deletion work on a machine without a GPU |

```bash
# actual model: see docs/INSTALL.md for the endpoint, then
docker compose -f deploy/compose.yml up --build                                  # or the native start in docs/INSTALL.md
# scripted stand-in, no model
docker compose -f deploy/compose.yml --profile stub up --build
```
Open the **tutor console** at `http://127.0.0.1:8765` (served by the API itself; no extra package), or the Streamlit version at `http://127.0.0.1:8501`. Both run the same workflows below.

| Console area | What it shows |
|---|---|
| **Session** (left) | synthetic learner, learner context given to the model, session code to resume, course and topic |
| **Conversation** (centre) | the pinned exercise with how the next answer will be recorded (independent or helped), the replies, and under each reply its teaching move, checks, model calls, tokens and latency |
| **Learner record** (right) | each concept's state and confidence, every recorded answer with **Fix** and **Remove**, misconceptions, preferences with their scope, goals |
| **Decision** | why the selected reply was chosen: the teaching move, reason codes, the evidence it read, what was parsed from the message, which specialist agents were called or skipped, and whether the record has changed since the decision |
| **Checks** | the automatic checks on the reply and the textbook passages the tutor was given |
| **Trace** | the structured decision trace as JSON (no hidden model reasoning) |

The header shows whether the database and model server answer, which model is configured and the state backend; with the scripted stand-in a banner says that the wording is not model output.

The sidebar offers three synthetic learners (**new learner**, **struggles with free-body diagrams**, **misconception**), the course (Calculus I, Classical mechanics) and the topic.

## Workflows
Each row is what the real-browser qualification run did at the final default (`scripts/m28/browser_final.py`, evidence in `evidence/m28/fr/`); the messages below are the ones it sent. On the stand-in the replies differ; the records and controls behave the same.

| # | Workflow | Say or do | What to look for |
|---|---|---|---|
| 1 | Direct academic explanation | "Can you explain why the chain rule works?" | an explanation; it does not solve the open exercise |
| 2 | Progressive hints | open an exercise, then "I'm lost, where do I even start on this one?" | a hint on the exercise that does not give the final number (three levels) |
| 3 | Incorrect-answer remediation | submit a wrong value ("I got 192" for the first calculus exercise) | it is told plainly that the value is not right, then asked how it was reached; the right value is not given |
| 4 | Prerequisite-sensitive instruction | choose **struggles with free-body diagrams** and ask for a question | with that record the tutor may review a prerequisite instead of presenting the hard exercise |
| 5 | Independent assessment | ask "give me another question" and answer it without help | the progress panel records `... - independent - correct`; an answer given after a hint is recorded `hinted` |
| 6 | Persistent depth and style preferences | "from now on please keep your answers short"; set a style in the profile panel ("analogy" for all courses, "visual" for this course) | the panel shows `style=...` and `depth=brief` with their scope; later replies follow them |
| 7 | Course switching | switch **Course** to Classical mechanics | a clean record for that course; the global preference carries over, the course-specific one and the calculus record do not |
| 8 | Inspect, correct, delete | open the profile panel: **fix answer** (enter what you actually answered) and **remove** | the record changes or disappears; deleting a turn removes what it produced |
| 9 | Restart and resume | copy the session code under **Resume a session**, restart the server, resume | the record and preferences are still there |

## A recorded real-model session (final default `p9`)
From `evidence/m28/fr/browser/transcript.json` (not edited; the model's wording varies from run to run):

> **Student:** I got 192  *(first calculus exercise: f(x) = x³, f′(4))*
> **Tutor:** 192 is not quite right, but it's a good start. How did you get that number? Specifically, what did you do with the exponent 3 when you brought it down?
>
> **Student:** I'm lost, where do I even start on this one?
> **Tutor:** To start, remember the power rule: bring the exponent down in front and lower the power by one. What does the exponent become after you lower it?
>
> **Student:** I got 0 N  *(a mechanics exercise on a block at rest, after asking for a nudge)*
> **Tutor:** 0 N isn't quite right, but it's a great starting point to think through. … When you said 0 N, what made you think the table wasn't pushing back at all?

Screenshots of the real application from that run: `evidence/m28/fr/browser/1_calculus_hint_and_assessment.png`, `2_preferences.png`, `3_mechanics_and_depth.png`. The mechanics screenshot shows the record `I-F1 - hinted - incorrect - answered 0`: the answer came after a hint, so it is correctly not "independent".

## Scripted checks of the same workflows (no model)
`PYTHONPATH=src python scripts/ui/console_tour.py` drives the console in Chromium against a scripted stand-in (`scripts/ui/standin_tutor.py`; canned wording, real plans, records and checks) and saves the screenshots in `docs/assets/console/`; CI runs it in the `console` job.

`python -m pytest -q tests/test_m28r_assistance_records.py tests/test_m28f_p9.py tests/test_m23_streamlit_app.py` exercises the progress record, the hint and direct-explanation routes and the Streamlit app with a scripted model.

## Real-model console screenshots
The same tour with a real model instead of the stand-in is in [`docs/assets/console/real/`](assets/console/real/): the conversation and learner record, the decision behind a reply, the record after evidence was removed, the trace and the dark theme. They come from Qwen3.8-27B (BF16 build, served as `edumas-qwen38-bf16`) with synthetic learners; the wording is the model's own and varies from run to run. [`RUN.md`](assets/console/real/RUN.md) has the date, source revision and the tour's output. Reproduce with `PYTHONPATH=src python scripts/ui/console_tour.py --model-url http://HOST:PORT/v1 --model NAME` (the stand-in default and the CI job are unchanged).

## Limits
One session, one model, synthetic learners. The tutor's wording varies, and some behaviours are known to be weak (full solutions on request, some concept questions during an exercise; see the README). Do not present a demo as evidence of learning.
