#!/usr/bin/env bash
# Dedicated, disposable PostgreSQL + Qdrant for EduMAS native qualification. Touches only containers named edumas-m25-*.
# usage: native_infra.sh up|down|env|status
set -euo pipefail
PG=edumas-m25-pg; QD=edumas-m25-qdrant
PG_IMAGE=${PG_IMAGE:-postgres:16-alpine}; QD_IMAGE=${QD_IMAGE:-qdrant/qdrant:v1.19.1}
PW=edumas-m25-throwaway       # loopback-only disposable instance; not a secret
port() { docker port "$1" "$2/tcp" | head -1 | sed 's/.*://'; }
case "${1:-}" in
  up)
    docker run -d --name $PG --label edumas.milestone=m25 --memory 2g --cpus 4 -p 127.0.0.1::5432 -e POSTGRES_PASSWORD=$PW -e POSTGRES_DB=edumas $PG_IMAGE -c max_connections=200 >/dev/null
    docker run -d --name $QD --label edumas.milestone=m25 --memory 2g --cpus 4 -p 127.0.0.1::6333 $QD_IMAGE >/dev/null
    for i in $(seq 1 60); do docker exec $PG pg_isready -h 127.0.0.1 -U postgres -d edumas >/dev/null 2>&1 && break; sleep 1; done
    for i in $(seq 1 60); do curl -fsS "http://127.0.0.1:$(port $QD 6333)/readyz" >/dev/null 2>&1 && break; sleep 1; done
    "$0" status ;;
  env)
    echo "export EDUMAS_TEST_PG_DSN=postgresql://postgres:$PW@127.0.0.1:$(port $PG 5432)/edumas"
    echo "export EDUMAS_M25_QDRANT_URL=http://127.0.0.1:$(port $QD 6333)" ;;
  status) docker ps --filter label=edumas.milestone=m25 --format '{{.Names}} {{.Image}} {{.Status}} {{.Ports}}' ;;
  down) docker rm -f -v $PG $QD >/dev/null && echo removed ;;
  *) echo "usage: $0 up|down|env|status" >&2; exit 2 ;;
esac
