#!/bin/bash
# usage: m82_run_group.sh <name> <cmd...>   — waits for an idle endpoint and honours the PAUSE file; runs one COMPLETE group
cd "$(dirname "$0")/.."; set -a; . configs/config_M9B_FIX.env; set +a
name=$1; shift
for i in $(seq 1 120); do
  [ -f reports/EDUMAS3_M9B_FIX/PAUSE ] && { echo "PAUSED before $name"; exit 3; }
  busy=$(curl -s localhost:8010/metrics | awk '/^vllm:num_requests_(running|waiting)\{/ {s+=$NF} END{print s+0}')
  [ "$busy" = "0" ] && break; sleep 5
done
echo "START $name $(date -u +%T) busy=$busy"; "$@"; echo "END $name rc=$? $(date -u +%T)"
