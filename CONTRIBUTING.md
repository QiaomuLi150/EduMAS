# Contributing

EduMAS is a research preview; issues and small pull requests are welcome. Please read the [README](README.md) limits first: results here are from synthetic learners, one model and coding-agent reviewers.

**Run the checks** (Python 3.12; use a separate environment from the app's, see the README):

```bash
python3.12 -m venv .venv-test && .venv-test/bin/pip install -r requirements/dev.lock
PYTHON=.venv-test/bin/python PYTHONPATH=src bash scripts/ci.sh -rs      # the test suite; PostgreSQL tests run when EDUMAS_TEST_PG_DSN is set
ruff check src demo                                                       # lint (the rules in pyproject.toml)
PYTHONPATH=src python scripts/m28/verify_excerpts.py                      # article code excerpts must be exact slices of the source
PYTHONPATH=src python scripts/m28/figures.py --check
python scripts/site/build_site.py && git diff --exit-code -- site        # the committed site must match the articles (needs: pip install markdown==3.5.2 Pygments==2.17.2)
```

**Ground rules**
- A number in an article, the README or a report must match its evidence file. Change the evidence reference with the number.
- Never change a pedagogy default to improve a result; behaviour changes go through a frozen protocol (see `docs/REPRODUCING.md`).
- Do not add learner data, benchmark text or reviewer message files. Only redacted rows and hashes are distributed.
- Keep claims at the strength of the evidence: say what was measured, with what, and what was not.
