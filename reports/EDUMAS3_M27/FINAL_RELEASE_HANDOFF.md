# Final release handoff

Candidate: tag `candidate-edumas3-m27` on branch `edumas3-m27` (identity in `SEAL_MANIFEST.json`). Behaviour at default settings is M26's; reference `candidate-edumas3-m26.1`.

## Make a publishable copy
```bash
python scripts/m27/release_export.py /path/to/new/directory
```
It copies an allow-list of files **without git history**, replaces machine paths, and drops anything the scanner flags. Read `RELEASE_MANIFEST.json` afterwards.

**Never push this repository**: its history holds benchmark files and a committed virtual environment. Choose a licence first (`THIRD_PARTY_NOTICES.md`).

## Clean-room reproduction (in the exported copy)
The tests record which commit they ran on, so make the copy a repository first.
```bash
git init && git add -A && git commit -m "release copy"
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements/dev.lock -r requirements/app.txt
PYTHON=python PYTHONPATH=. scripts/ci.sh       # tests needing absent services or left-out data are skipped
docker compose -f deploy/compose.yml --profile stub up --build     # app on 127.0.0.1:8501 with a stand-in model
```
With a real model: set `EDUMAS_LLM_BASE_URL` and `EDUMAS_LLM_MODEL` to an OpenAI-compatible server.

Textbook search (optional) needs the library built locally and an embedding server:
```bash
python scripts/m27/acquire_corpus.py && python scripts/m27/build_corpus.py && python scripts/m27/embed_corpus.py
```

## CI
`.github/workflows/ci.yml` and `scripts/ci.sh`. It has **not** run on a hosted CI service. Locally with PostgreSQL: 1,920 passed, 12 skipped, 2 deselected. In a freshly exported copy made into a new repository, without databases, using the existing virtual environment: 1,806 passed, 103 skipped, 2 deselected.

## Optional switches (all off)
| Setting | Effect |
|---|---|
| `EDUMAS_ACADEMIC=k1` | textbook passages with sources |
| `EDUMAS_ASSURANCE=det` | reply checks without extra model calls |
| `EDUMAS_QUESTION_FIRST=1` | answer a plain question before anything else |
| `EDUMAS_COURSES_REGISTRY=data/courses_experimental.json` | adds the draft linear algebra module |

## Not verified in M27
Container stack build and a fresh virtual environment from `requirements/` (last done before multi-course); hosted CI; concurrent real-model load.

## Open decisions (owner)
Licence; remote and publication; educator review of course content; real authentication before any multi-user use.

## Do not
Expose the server beyond one machine. Delete single-use result files. Re-run frozen comparisons to improve a number. Describe any result as a learning gain.
