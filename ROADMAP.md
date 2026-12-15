# Roadmap

These are **candidates for later versions, not commitments and not part of v0.1.0**. v0.1.0 is a research preview; its requirements are in the README and `docs/`. Each item below is something the evidence says is still open.

## Potential v0.2.0 priorities

### P0: reliability and correctness
- **PostgreSQL concurrency beyond publication.** The interleavings of a learner-state write with the publication transaction are now forced and tested (`tests/test_publication_freshness_pg.py`). Still open: the same with worker takeover, and behaviour under load.
- **Freshness on the non-durable path.** The publication check runs on durable turns only; decide whether ordinary turns should re-check before replying.
- **The remaining diagnostic worker anomaly.** One worker exited with code 1 once in about 70 diagnostic runs; capture stderr and find the cause.
- **More targeted end-to-end regression tests** where a stored fact must reach the prompt or the record.

### P1: educational quality
- Better separation of conversational remarks from implicit requests for help.
- More reliable ordinary conceptual explanations while an exercise is open (3 to 4 of 8 acceptable in the last confirmation).
- Better handling of explicitly permitted full solutions (2 of 6 given).
- Less indirect answer disclosure (the guard is lexical).
- More consistent use of a learner's stated preferences.

### P2: scalability evidence
- Isolated actual-model concurrency evaluation on a batched server.
- Correct goodput, P50 / P95 / P99 latency, GPU utilisation and saturation.
- Validation of the capacity model against those measurements.

### P3: production deployment prerequisites
- Authentication and authorisation (a browser learner id is not authentication).
- Server-authoritative tracking of the help shown (today the client reports it).
- Privacy and isolation qualification; physical erasure, retention, backups.
- Educator-reviewed curricula.
- Operational monitoring.

### P4: educational research
- Evaluation by human educators.
- A study with real students before any learning claim.
- Other models and other courses.

## Housekeeping after publication
The three articles after editorial review.
