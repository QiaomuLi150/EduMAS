# Application end-to-end check

**Status: PARTIAL.** The full browser flow passes on the final code, but with a scripted stand-in model. The final build has not been driven from a browser against the real model.

## What ran
`scripts/m26/browser_e2e.py` at commit `aa51262`: headless Chromium → Streamlit app → HTTP → tutor server → database, with the settings in `configs/release.env`. Result: **19/19** (`evidence/m26f/app/browser_e2e.json`).

| Area | Checks |
|---|---|
| Courses | session starts; exercise offered in mechanics; switching course gives a clean screen; calculus exercise offered; the other course's conversation is kept; calculus records not shown under mechanics |
| Tutoring | a typed answer is recorded as correct; a hint request gets a reply; engineering inspector shows the decision trace |
| Preferences | global preference saved; course preference overrides it there; the other course keeps the global one |
| Resume | reload forgets the session; a made-up code is refused; progress survives a server restart plus reload |
| Control over data | correcting an answer changes the record; removing a record deletes it |
| Errors | no page errors; no exception box |

## Related real-model evidence
| What | Result |
|---|---|
| Browser against the real model, M26 build (before multi-course) | 10/10 (`evidence/m26/live150/browser.json`) |
| The same tutor server with the real model on the multi-course code | move-on decisions 6/6 (`evidence/m26f/d/move_on.json`) |

## Changes made for this check
- **Resume a session.** Reloading the page used to lose the learner. The sidebar now shows a session code and accepts one back. The code is a server-issued secret: whoever has it sees that learner's progress. It is not a login.
- Progress panel: the "remove" button was cut off, and an internal label showed an underscore.
- The API's deprecated shutdown hook was replaced (not used by this app).

## Limits
- The conversation on screen is not restored after resuming; the learner record is.
- No real authentication. Local use only; do not expose it to other people.
- One browser, one user at a time; no accessibility or mobile check.

## Reproduce
```
PYTHONPATH=src:.deps-m24 python scripts/m26/browser_e2e.py /tmp/screenshots     # needs .deps-streamlit and Playwright's Chromium; no model
```
