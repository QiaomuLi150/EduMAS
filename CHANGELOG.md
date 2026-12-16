# Changelog

Format follows Keep a Changelog; versions follow Semantic Versioning. The project's development history is not part of this repository: the first public commit is a clean copy of an independently reviewed research revision.

## [Unreleased]

### Added
- Repository page files: `CITATION.cff` (GitHub's "Cite this repository"), `CONTRIBUTING.md`, `SECURITY.md`, issue and pull-request templates, and a social preview image (`docs/assets/social-preview.png`, source `.html`; uploaded by the owner in the repository settings).
- A no-memory tutor run afterwards on Experiment 4's 60 cases, reported in Article B as post hoc and only for the 28 program-scored cases (`evidence/m27/i/no_memory_arm.json`, counts only).
- `scripts/m28/human_agreement.py`: once a blind grading sheet is filled in, it opens the sealed answer key with a passphrase given at run time and reports human-against-agent agreement. Articles B and C have pending sections for its output. No human grades exist yet.

### Changed
- The three engineering articles: plainer wording, internal codes removed from the text.

### Fixed
- On PostgreSQL the application never created its default `edumas` schema, so on a database without `db/init` the tables went to `public`; running `db/init` later (or using the root `docker-compose.yml`, which mounts it) then made the application start a second, empty set of tables and hide the existing data. The schema is now always created, and a database whose tables an earlier version left in `public` is refused with a message instead of being silently split (`EDUMAS_PG_SCHEMA=public` keeps using it). `tests/test_pg_schema.py` covers a bare database, `db/init` before or after the application, and the earlier layout.
- `src/edumas/service.py` defined four methods twice, word for word (the second copy silently replaced the first); the copies are removed and `tests/test_no_duplicate_definitions.py` checks the application and demo code for this.
- The Streamlit app's AppTest tests (`tests/test_m23_streamlit_app.py`) always skipped in CI because they looked for a local `.deps-streamlit` folder; they now skip only when Streamlit is not installed, and a new CI job runs them with `requirements/app.txt`.
- CI now runs `ruff check src demo` with the rules already in `pyproject.toml`. Unused imports and variables in the application code are removed; evaluation and benchmark modules that produced recorded results are left as they ran (per-file ignores).
- Figures in the three articles that did not match their records: the profile break-even at 200 interactions (8, not 7); adaptive extraction F1 (0.833, not 0.830); the 96 live reader cases include the 20 planted controls; 0.83, not 0.84, fewer redundant calls; and clearer statements of what three counts in Article C cover. Two figures with no record were removed.
- Four PostgreSQL integration tests (`tests/test_pg.py`, `tests/test_pg_memory.py`, `tests/test_m10_pg.py`) were skipped in CI because they read the application's connection setting instead of `EDUMAS_TEST_PG_DSN`.
- On PostgreSQL, a learner-state write committing between the publication-time freshness check and the publication was not excluded (the check locked nothing). Every learner-state write now takes the per-learner row lock that erasure already took, and the publication takes it first. `tests/test_publication_freshness_pg.py` forces both interleavings.

## [0.1.0], research preview

First public version. Research revision: recorded in `RELEASE_MANIFEST.json` and `SOURCE_REVISION`; application source tree identical to the sealed research candidate `candidate-edumas3-m28f` (`EDUMAS_PEDAGOGY=p9`, academic context `k0`, extra assurance off).

### Licence
Apache-2.0 (code and authored material; third-party material keeps its own terms).

### Added
- A tutor for introductory mechanics and calculus: one model agent, a typed per-course learner record, a deterministic controller, a Streamlit app and a FastAPI server, SQLite or PostgreSQL state, optional Qdrant textbook search, container configuration.
- Version-aware durable execution: leases and fencing, checkpoints, a learner-state version, dependency invalidation, publication in the transaction that re-checks it.
- Adaptive evidence acquisition with validation; typed observations; course-scoped state; inspectable correction and deletion.
- Intent-aware instructional control (levels `m26`, `p1` to `p6`, `p9`; default `p9`).
- Engineering documentation: system design, a 20-entry decision register, an evidence index (`docs/ENGINEERING_EVIDENCE.md`), a claim-evidence matrix, dataset registry, capacity analysis, three draft engineering articles with an article-to-evidence index.
- Reproduction tooling: nine analyses, article code-excerpt and figure verification, a sealed-source differential, an exporter that builds this copy from a pinned revision.

### Release-stage changes relative to the research candidate (no application-source change)
- The process-death test now uses a long lease and an injected clock; the earlier version raced a 1 s lease against the scheduler (60 of 60 repetitions pass).
- A regression test pins the progress-record labels for independent and assisted attempts.
- `RELEASE_MANIFEST.json` carries full SHA-256 digests and the full revision; `SOURCE_REVISION` and a git-less fallback in `scripts/ci.sh` and the test configuration.
- Articles: transaction semantics stated precisely, measured observations in place of absolute scheduling claims, tokens distinguished from money, similar scores not described as equivalence, the memory comparison table completed.

### Known limitations
See the README. Notably: no human or educator evaluation; no real authentication; publication-time freshness under concurrent PostgreSQL writers is unqualified; real-model concurrency unmeasured.
