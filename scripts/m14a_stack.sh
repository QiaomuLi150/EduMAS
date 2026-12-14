#!/usr/bin/env bash
# Integrated deployment of the ACTUAL application (EduMAS API) against the existing vLLM, PostgreSQL and Qdrant services. Loopback only. Isolated PostgreSQL schema + Qdrant prefix + campaign lock dir.
# NEVER starts, restarts or modifies vLLM/PostgreSQL/Qdrant: it only verifies them. One serving process on one host (campaign mode).
#   scripts/m14a_stack.sh preflight | start [PORT] | status | smoke | stop [--purge]
set -uo pipefail; cd "$(dirname "$0")/.."
PORT="${2:-8800}"; RUN=reports/EDUMAS3_M14A/run; mkdir -p "$RUN"; PIDF="$RUN/api.pid"; LOG="$RUN/api.log"
SHA="${EDUMAS_SOURCE_REVISION:-$(git rev-parse HEAD)}"
export EDUMAS_SOURCE_REVISION="$SHA" EDUMAS_CANDIDATE_ID="${EDUMAS_CANDIDATE_ID:-$SHA}" EDUMAS_STATE_BACKEND=postgres EDUMAS_PG_SCHEMA="${EDUMAS_PG_SCHEMA:-edumas_m14a}" EDUMAS_QDRANT_PREFIX="${EDUMAS_QDRANT_PREFIX:-m14a_}" \
  EDUMAS_REQUIRE_BUDGET=1 EDUMAS_REQUIRE_EXACT_TOKENS=1 EDUMAS_SKILLS=1 EDUMAS_RETRIEVAL=local_alias EDUMAS_MEMORY="${EDUMAS_MEMORY:-0}" EDUMAS_WORKERS="${EDUMAS_WORKERS:-8}" EDUMAS_MAX_QUEUE="${EDUMAS_MAX_QUEUE:-16}" \
  EDUMAS_MAX_CONCURRENT_GEN="${EDUMAS_MAX_CONCURRENT_GEN:-2}" EDUMAS_DRAIN_S="${EDUMAS_DRAIN_S:-30}" EDUMAS_CAMPAIGN_LOCK_DIR="$PWD/$RUN/locks" EDUMAS_LEDGER_PATH="$PWD/$RUN/ledger.json" EDUMAS_BUDGET_LOG="$PWD/$RUN/budget.jsonl" \
  EDUMAS_EMBED_COUNTER="$PWD/$RUN/embed_counter.json" EDUMAS_MAX_ATTEMPTS="${EDUMAS_MAX_ATTEMPTS:-400}" EDUMAS_MAX_TOKENS="${EDUMAS_MAX_TOKENS:-500000}" EDUMAS_MAX_EMBED="${EDUMAS_MAX_EMBED:-600}" EDUMAS_DATASET_SHA256="${EDUMAS_DATASET_SHA256:-$(printf 'interactive' | sha256sum | cut -d' ' -f1)}"
mkdir -p "$EDUMAS_CAMPAIGN_LOCK_DIR"
PY=.venv/bin/python
cfg() { $PY - "$@" <<'PYE'
import sys; sys.path.insert(0, "src")
from edumas.config import Config; c = Config.load(); k = sys.argv[1]
print({"llm": c.llm_base_url, "model": c.llm_model, "qdrant": c.qdrant_url, "embed": c.embed_base_url}[k])
PYE
}
case "${1:-}" in
preflight)
  ok=0; LLM=$(cfg llm); ROOT_URL=${LLM%/v1}; QD=$(cfg qdrant); MODEL=$(cfg model)
  curl -sf "$LLM/models" | grep -q "$MODEL" && echo "PASS vLLM serves $MODEL" || { echo "FAIL vLLM"; ok=1; }
  busy=$(curl -s "$ROOT_URL/metrics" | awk '/^vllm:num_requests_(running|waiting)\{/ {s+=$NF} END{print s+0}'); echo "INFO vLLM queue (running+waiting) = $busy (campaigns start only when 0)"
  curl -sf -X POST "$ROOT_URL/tokenize" -H 'Content-Type: application/json' -d "{\"model\":\"$MODEL\",\"messages\":[{\"role\":\"user\",\"content\":\"smoke\"}],\"add_generation_prompt\":true}" | grep -q '"count"' && echo "PASS tokenizer endpoint (exact, non-generative)" || { echo "FAIL tokenizer endpoint (campaign mode would refuse every generation)"; ok=1; }
  curl -sf "$QD/collections" >/dev/null && echo "PASS Qdrant" || { echo "FAIL Qdrant"; ok=1; }
  $PY -c "import sys; sys.path.insert(0,'src'); from edumas.config import Config; import psycopg; psycopg.connect(Config.load().postgres_dsn, connect_timeout=5).execute('SELECT 1').fetchall()" 2>/dev/null && echo "PASS PostgreSQL" || { echo "FAIL PostgreSQL"; ok=1; }
  [ -f "$PIDF" ] && kill -0 "$(cat $PIDF)" 2>/dev/null && echo "INFO API already running (pid $(cat $PIDF))"; exit $ok ;;
start)
  [ -f "$PIDF" ] && kill -0 "$(cat $PIDF)" 2>/dev/null && { echo "already running"; exit 0; }
  nohup $PY -m uvicorn edumas.api:app --app-dir src --host 127.0.0.1 --port "$PORT" --timeout-graceful-shutdown "$EDUMAS_DRAIN_S" > "$LOG" 2>&1 & echo $! > "$PIDF"
  for i in $(seq 1 60); do curl -sf "127.0.0.1:$PORT/ready" >/dev/null && { echo "READY pid $(cat $PIDF) port $PORT candidate $EDUMAS_CANDIDATE_ID schema $EDUMAS_PG_SCHEMA"; exit 0; }; sleep 1; done; echo "FAILED to become ready (see $LOG)"; exit 1 ;;
status)
  [ -f "$PIDF" ] && kill -0 "$(cat $PIDF)" 2>/dev/null && echo "running pid $(cat $PIDF)" || { echo "not running"; exit 1; }
  curl -s "127.0.0.1:$PORT/ready"; echo; curl -s "127.0.0.1:$PORT/health"; echo; curl -s "127.0.0.1:$PORT/metrics" | grep -E "^edumas_(queue_depth|active_workflows|workers|requests_arrived_total|overload)" | head ;;
smoke) $PY scripts/m14a_smoke.py --api "http://127.0.0.1:$PORT" --candidate "$EDUMAS_CANDIDATE_ID" --out "$RUN/smoke.json" ;;
stop)
  if [ -f "$PIDF" ] && kill -0 "$(cat $PIDF)" 2>/dev/null; then kill -TERM "$(cat $PIDF)"; for i in $(seq 1 $((EDUMAS_DRAIN_S + 10))); do kill -0 "$(cat $PIDF)" 2>/dev/null || break; sleep 1; done
    kill -0 "$(cat $PIDF)" 2>/dev/null && { echo "forcing stop"; kill -KILL "$(cat $PIDF)"; } || echo "stopped (drained)"; rm -f "$PIDF"; else echo "not running"; fi
  [ "${2:-}" = "--purge" ] || [ "${3:-}" = "--purge" ] && $PY - <<'PYE'
import os, sys; sys.path.insert(0, "src")
from edumas.config import Config; import psycopg; from qdrant_client import QdrantClient
c = Config.load(); sch = os.environ["EDUMAS_PG_SCHEMA"]; assert sch.startswith("edumas_m14a"), "refusing to purge a non-M14A schema"
p = psycopg.connect(c.postgres_dsn); p.execute(f'DROP SCHEMA IF EXISTS "{sch}" CASCADE'); p.commit()
q = QdrantClient(url=c.qdrant_url)
for x in q.get_collections().collections:
    if x.name.startswith(os.environ["EDUMAS_QDRANT_PREFIX"]): q.delete_collection(x.name)
print("purged schema", sch, "and Qdrant prefix", os.environ["EDUMAS_QDRANT_PREFIX"])
PYE
  ;;
*) echo "usage: $0 preflight | start [PORT] | status [PORT] | smoke [PORT] | stop [PORT] [--purge]"; exit 2 ;;
esac
