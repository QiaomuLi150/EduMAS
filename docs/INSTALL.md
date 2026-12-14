# Installation, configuration and troubleshooting

What was **measured** is marked as such; everything else is an estimate or an instruction. The project qualified exactly one model, `Qwen/Qwen3.8-27B-INT4` behind an OpenAI-compatible server. **No other model is claimed to work.**

## 1. Requirements
| Item | Requirement | Status |
|---|---|---|
| Python | 3.12 | tested |
| Packages | `requirements/runtime.lock` (service), `requirements/app.txt` (Streamlit app), `requirements/dev.lock` (tests) | tested with these pins |
| Database | SQLite (default, nothing to install) or PostgreSQL 16 (concurrency, durable turns) | both tested; the full suite needs PostgreSQL and Qdrant |
| Vector store | Qdrant 1.19 is **optional**: only textbook search and the episodic memory index use it; the shipped configuration (`EDUMAS_RETRIEVAL=local_alias`) needs neither Qdrant nor an embedding server | tested |
| Model server | any OpenAI-compatible `chat/completions` endpoint serving `Qwen/Qwen3.8-27B-INT4`; the embedding model `Qwen/Qwen3-VL-Embedding-2B` is needed only for the optional search | evaluated with a vLLM-style server |
| Docker | only for the container demo and `scripts/m28/container_qualify.sh` | tested |
| Browser | only for the real-browser run (`scripts/m28/browser_final.py`: Playwright and a headless Chromium) | tested |

**Model and context limits.** The code caps one request's context at `context_cap = 8192` tokens and one generation at 768 tokens (1,536 for the calculator step); a turn may make up to 8 model calls and has a 120 s deadline (`src/edumas/config.py`, `Limits`). A model server must therefore accept at least an 8k context. The model's tokenizer is used to count tokens through the server; nothing else is assumed.

**Hardware.** *Not measured as a requirement.* The evaluations ran against a model server that already existed on a shared multi-GPU host; the project recorded latency, not memory use. Measured on that host (one turn at a time, `p3`, loaded host): median 8.5 s and P95 32.5 s per turn; the real-model browser session at the final default had a median turn of 11.8 s and a maximum of 21.5 s. *Estimate, unmeasured:* a 27B INT4 model needs on the order of 15 to 20 GB of GPU memory for weights plus key-value cache that grows with concurrency. The application itself is light: the data path sustained 90.2 turns/s with a scripted model on one 4-CPU PostgreSQL.

**Install the lock files separately.** `requirements/dev.lock` (tests) and `requirements/app.txt` (Streamlit app) pin different pandas versions, so `pip install -r` of both into one environment fails; use one environment for the service and app (`runtime.lock` + `app.txt`) and another for tests (`dev.lock`).

## 2. Install and start (native)
```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements/runtime.lock -r requirements/app.txt
cp .env.example .env            # then edit: .env is git-ignored and holds no secrets by default
```
Set at least:
| Variable | Meaning |
|---|---|
| `EDUMAS_LLM_BASE_URL`, `EDUMAS_LLM_MODEL` | your model server (default example `http://127.0.0.1:8006/v1`, `Qwen/Qwen3.8-27B-INT4`) |
| `EDUMAS_STATE_BACKEND=sqlite\|postgres` | with `EDUMAS_SQLITE_PATH` or `EDUMAS_POSTGRES_DSN` |
| `EDUMAS_PEDAGOGY` | leave unset: the shipped default is `p9`; `p6` is the sealed previous behaviour |

Then, in two terminals:
```bash
PYTHONPATH=src .venv/bin/python demo/tutor/server.py --port 8765                                   # API
PYTHONPATH=src EDUMAS_API_URL=http://127.0.0.1:8765 .venv/bin/streamlit run demo/tutor/streamlit_app.py   # app on 127.0.0.1:8501
```
Check: `curl http://127.0.0.1:8765/healthz` (process up) and `/readyz` (database and model server answer).

## 3. Container
```bash
docker compose -f deploy/compose.yml --profile stub up --build     # scripted stand-in model: NOT model output
EDUMAS_LLM_BASE_URL=http://host.docker.internal:8006/v1 EDUMAS_LLM_MODEL=Qwen/Qwen3.8-27B-INT4 docker compose -f deploy/compose.yml up --build   # a real model
```
App on `http://127.0.0.1:8501`, API on `127.0.0.1:8765`; both bind to loopback only. A model server that listens only on the host's loopback address is not reachable from a container. `bash scripts/m28/container_qualify.sh` builds, starts, smoke-tests, restarts the API and checks that state survived, in its own compose project and ports (needs PyPI access for the build).

## 4. Tests
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements/dev.lock
PYTHON=.venv/bin/python PYTHONPATH=src bash scripts/ci.sh -rs        # -rs prints why each test was skipped
```
Without a database, benchmark files or the reviewer's message files, the corresponding tests skip with a reason (about 125 in a clean copy); that is not a pass for what they cover. For the PostgreSQL and Qdrant tests: `bash scripts/m25/native_infra.sh up`, then `eval "$(bash scripts/m25/native_infra.sh env)"` (a disposable, loopback-only pair of containers; its fixed test password is not a secret) and `bash scripts/m25/native_infra.sh down` when done. Measured at the final revision: 2,363 passed with PostgreSQL and Qdrant (one load-sensitive timing test was the only failure before the M28-R fix), 2,240 passed in a clean copy without them.

## 5. Troubleshooting
| Symptom | Likely cause and action |
|---|---|
| `/readyz` fails | the database path is not writable, or the model server does not answer: check `EDUMAS_LLM_BASE_URL` from the same machine or container |
| replies are the same canned text | you are on the `stub` profile |
| "failed" turn with `unparseable action` | the model produced output the action parser rejected (seen in 1 of 40 contexts in the confirmation run); retry the turn |
| a turn takes more than about 20 s | the model server is busy: the application admits at most 2 concurrent generations per process by default (`EDUMAS_MAX_CONCURRENT_GEN`) and returns 429 when its queue (16) is full |
| port already in use | the container wrapper uses 18765 and 18501; override with `EDUMAS_API_PORT` / `EDUMAS_UI_PORT` |
| tests skip in large numbers | expected in a copy without databases or withheld data; read the `-rs` reasons |
| answers labelled "hinted" instead of "independent" | correct: a value submitted after a hint on that exercise is recorded as assisted |

## 6. Not supported or not verified
Other models or tokenizers; concurrent real-model load; any multi-host deployment; real authentication (the demo identity is a server-issued token); hosted CI (`.github/workflows/ci.yml` has never run).
