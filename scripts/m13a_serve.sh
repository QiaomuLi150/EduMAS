#!/usr/bin/env bash
# Reproducible serving launch (loopback only). Every limit is configuration. Example: EDUMAS_WORKERS=8 EDUMAS_MAX_QUEUE=32 scripts/m13a_serve.sh 8800 2
set -euo pipefail; cd "$(dirname "$0")/.."
PORT="${1:-8800}"; PROCS="${2:-1}"
export EDUMAS_SOURCE_REVISION="${EDUMAS_SOURCE_REVISION:-$(git rev-parse HEAD)}"      # receipts / candidate identity
export EDUMAS_CANDIDATE_ID="${EDUMAS_CANDIDATE_ID:-$EDUMAS_SOURCE_REVISION}"           # leases are bound to this build identity
exec .venv/bin/python -m uvicorn edumas.api:app --host 127.0.0.1 --port "$PORT" --workers "$PROCS" --timeout-graceful-shutdown "${EDUMAS_DRAIN_S:-30}"
