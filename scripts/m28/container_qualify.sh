#!/usr/bin/env bash
# Container qualification of THIS tree: build the three images, start the stack with the scripted stand-in model, run the smoke test over HTTP, restart the api and
# check that state survived, record what was built, and remove only this stack. The stand-in model (scripts/stub_llm_server.py) is not a model: nothing here is inference evidence.
#
#   bash scripts/m28/container_qualify.sh            -> results/m28/container/ (build.log, smoke_run.json, smoke_after_restart.json, facts.json)
#
# Isolation: its own compose project name (default edumas-m28f), host ports bound to 127.0.0.1 only (default 18765 and 18501), its own volumes; it never touches any other container,
# image or volume, and not the private `edumas-postgres` database. The build downloads Python packages from PyPI (runtime.lock, app.txt); the owner approved exactly that.
set -euo pipefail
cd "$(dirname "$0")/../.."
P=${PROJECT:-edumas-m28f}; export EDUMAS_API_PORT=${EDUMAS_API_PORT:-18765} EDUMAS_UI_PORT=${EDUMAS_UI_PORT:-18501}
C="docker compose -p $P -f deploy/compose.yml --profile stub"; OUT=${OUT:-results/m28/container}; mkdir -p "$OUT"; REV=$(git rev-parse HEAD)
cleanup() { $C down -v --remove-orphans >/dev/null 2>&1 || true; }; trap cleanup EXIT
for port in "$EDUMAS_API_PORT" "$EDUMAS_UI_PORT"; do if ss -ltn | awk '{print $4}' | grep -q ":$port$"; then echo "port $port is in use; choose another with EDUMAS_API_PORT / EDUMAS_UI_PORT" >&2; exit 2; fi; done
echo "== build ($REV)"; $C build --build-arg SOURCE_REVISION="$REV" > "$OUT/build.log" 2>&1 || { tail -20 "$OUT/build.log" >&2; exit 3; }; tail -3 "$OUT/build.log"
echo "== up"; $C up -d > "$OUT/up.log" 2>&1 || { tail -20 "$OUT/up.log" >&2; exit 4; }
wait_healthy() { for i in $(seq 1 90); do
    if curl -fsS -m 3 "http://127.0.0.1:$EDUMAS_API_PORT/readyz" >/dev/null 2>&1 && curl -fsS -m 3 "http://127.0.0.1:$EDUMAS_UI_PORT/_stcore/health" >/dev/null 2>&1; then return 0; fi; sleep 2; done; return 1; }
wait_healthy || { $C ps >&2; $C logs --tail 30 api >&2; echo "stack did not become healthy" >&2; exit 5; }
RUN_RC=0; RESTART_RC=0
echo "== smoke (run)"; python3 scripts/m28/container_smoke.py --api "http://127.0.0.1:$EDUMAS_API_PORT" --ui "http://127.0.0.1:$EDUMAS_UI_PORT" --state "$OUT/state.json" --phase run > "$OUT/smoke_run.json" 2> "$OUT/smoke_run.log" || RUN_RC=$?
echo "== restart api"; $C restart api > /dev/null 2>&1; wait_healthy || { echo "stack did not recover after the restart" >&2; exit 6; }
echo "== smoke (after restart)"; python3 scripts/m28/container_smoke.py --api "http://127.0.0.1:$EDUMAS_API_PORT" --state "$OUT/state.json" --phase after-restart > "$OUT/smoke_after_restart.json" 2> "$OUT/smoke_after_restart.log" || RESTART_RC=$?
API=$($C ps -q api); UI=$($C ps -q ui)
for i in $(seq 1 40); do [ "$(docker inspect -f '{{.State.Health.Status}}' "$API")" = healthy ] && break; sleep 3; done      # the api's own health check runs every 10 s
LEVEL=$(docker exec "$API" python -c "from edumas.edu import instruct; print(instruct.level())" 2>/dev/null || echo unknown)
python3 - "$OUT" "$REV" "$LEVEL" "$API" "$UI" "$RUN_RC" "$RESTART_RC" <<'PY'
import json, subprocess, sys
out, rev, level, api, ui, rc1, rc2 = sys.argv[1:8]
def inspect(cid, fmt): return subprocess.run(["docker", "inspect", "-f", fmt, cid], capture_output=True, text=True).stdout.strip()
def image_mb(cid): return round(int(subprocess.run(["docker", "image", "inspect", "-f", "{{.Size}}", inspect(cid, "{{.Image}}")], capture_output=True, text=True).stdout.strip() or 0) / 1e6)
facts = {"revision": rev, "pedagogy_level_in_the_api_container": level, "api_user": inspect(api, "{{.Config.User}}"), "ui_user": inspect(ui, "{{.Config.User}}"), "api_health": inspect(api, "{{.State.Health.Status}}"), "ui_health": inspect(ui, "{{.State.Health.Status}}"),
         "api_image_size_mb": image_mb(api), "ui_image_size_mb": image_mb(ui), "smoke_run_exit": int(rc1), "smoke_after_restart_exit": int(rc2),
         "model": "scripted stand-in (scripts/stub_llm_server.py), not a model"}
json.dump(facts, open(f"{out}/facts.json", "w"), indent=1); print(json.dumps(facts, indent=1))
PY
[ "$RUN_RC" = 0 ] && [ "$RESTART_RC" = 0 ] && echo "CONTAINER QUALIFICATION: PASS" || { echo "CONTAINER QUALIFICATION: FAIL (see $OUT)"; exit 1; }
