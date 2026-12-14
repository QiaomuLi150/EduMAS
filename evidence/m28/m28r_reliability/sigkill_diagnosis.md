# Diagnosis of the intermittent SIGKILL test (M28-R)

Test: `tests/test_m14c_process.py::test_sigkill_midrequest_then_second_process_recovers_and_reads_back`. Host: shared, load average about 180 to 205 throughout. All numbers below are raw tallies from this investigation; failed repetitions are included.

## The failure being explained
Full native run at `58f8037`: 1 failed (postgres variant): `assert p1.returncode == -9` got `0`, and the recorded worker output ended `"status": "fenced"`: the first worker never reached the SIGKILL point; it exited normally.

## Measurements (old test, unchanged)
| Experiment | Result |
|---|---|
| the old test, 8 consecutive runs of both backends | 7 runs 2 passed; **1 run failed** (postgres) |
| first worker only (postgres), run to its end 24 times, outcome and provider requests logged before it ended | 16 killed by SIGKILL at the third request; **8 exited 0 with status `fenced` after 0 (2 runs), 1 (3 runs) or 2 (3 runs) provider requests**, i.e. before the kill point |
| an earlier first-worker-only batch (20 of 30 runs finished before the tool timeout) | 16 killed; 3 fenced early; **1 exited with code 1** (stderr was not captured; **not reproduced in the next 24 runs; cause unknown**) |
| both workers, recovery checked whatever the first worker did (20 runs, postgres) | first worker killed 10, fenced early 10; the second worker completed the workflow and every invariant held (one reply, receipts, campaign invariant, reserved attempts 0, charges equal logged provider requests) in 19 of 20; **1 run charged 4 attempts for 3 logged requests** (an interrupted dispatch is charged whether or not the request reached the provider: the conservative direction, never an undercharge) |

## Cause
The test gave the first worker a lease of 1.0 s. Under heavy CPU contention the worker's heartbeat did not renew the lease in time, so storage refused its next write and it fenced itself and stopped (the designed behaviour). Whether the worker reached the third provider request before that happened depended on the scheduler. This is a wall-clock coupling in the test (a 1 s lease and a 4.6 s sleep), not a recovery defect: when the first worker fenced early, the second worker still recovered with the invariants intact. The SIGKILL, the open ticket, the early-acquire refusal, the epoch and charge accounting assertions were all unchanged and remained meaningful.

## Fix (test harness only; no application source changed)
- The first worker now holds a long lease (60 s), so it cannot be fenced before the kill point however loaded the host is. The process is still really killed, mid-request, by the scripted provider.
- The second worker is started with `--clock-skew 300`: its clock is advanced past the dead worker's lease and ticket TTL (4 × lease), so expiry is an input, not a sleep. The test no longer sleeps.
- Not done: no timeout was increased, no assertion removed or weakened, nothing skipped.

## Qualification of the fix
`sigkill_deterministic_60_runs.txt`: the test re-run 30 times (both backends each time, 60 test executions) at load average about 188: **60 passed, 0 failed.** The old test failed 1 of 8 runs at similar load; if its failure rate had been 12% the chance of 60 passes in a row would be about 0.05%.
