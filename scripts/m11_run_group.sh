#!/bin/bash
# usage: m11_run_group.sh <name> <arm: base|c1|c2|c3a|c3b> <cmd...>  — waits for an idle endpoint, honours reports/EDUMAS3_M11/PAUSE, runs ONE complete group against the arm's source worktree
cd "$(dirname "$0")/.."; set -a; . configs/config_M11.env; set +a
name=$1; arm=$2; shift 2; export M11_SRC="$(cd .. && pwd)/EduMAS_m11wt/$arm/src" M11_ARM=$arm
for i in $(seq 1 120); do
  [ -f reports/EDUMAS3_M11/PAUSE ] && { echo "PAUSED before $name"; exit 3; }
  busy=$(curl -s localhost:8010/metrics | awk '/^vllm:num_requests_(running|waiting)\{/ {s+=$NF} END{print s+0}')
  [ "$busy" = "0" ] && break; sleep 5
done
echo "START $name/$arm $(date -u +%T) busy=$busy"; "$@"; echo "END $name/$arm rc=$? $(date -u +%T)"
