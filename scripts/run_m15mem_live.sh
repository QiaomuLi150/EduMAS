#!/usr/bin/env bash
# Guarded live run of the APPROVED M15-MEM qualification (62cd9871...) behind strict wrapper v2. Refuses unless:
#   (1) [M18-B] no E0 dependency: E0 keeps scheduling PRIORITY only through the canonical lock (whoever holds it runs; nobody waits on an unrelated record),
#   (2) the shared slot /tmp/edumas_shared_inference_slot.lock is free (the wrapper then holds it until settlement),
#   (3) encoder (8001) and generation (8006) endpoints report zero running/waiting requests (read-only /metrics),
#   (4) the runner checkout is a CLEAN checkout of candidate-edumas3-m15mem and the wrapper sha256 equals the one bound in the signed authorization.
#   run_m15mem_live.sh CLEAN_TAG_CHECKOUT OUTDIR
set -euo pipefail
WQ=${1:?clean tag checkout}; OUT=${2:?outdir}; W=$(cd "$(dirname "$0")/.." && pwd); H=62cd9871f4ad6c27bdd05b0283fe441e69a075204a3ba1cce099c5f222cf0f8f
AUTH=$W/reports/EDUMAS3_M42/qualification/M15MEM_AUTHORIZATION_SIGNED.json; LOCK=/tmp/edumas_shared_inference_slot.lock
python3 -c "
import fcntl,sys; f=open('$LOCK','a+')
try: fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB); fcntl.flock(f, fcntl.LOCK_UN)
except OSError: sys.exit('REFUSED: canonical slot held by another campaign (e.g. E0) - try again after it settles')"
python3 - "$AUTH" "$W/scripts/m16_qual_strict.py" <<'PY'
import hashlib, json, sys
a = json.load(open(sys.argv[1])); s = hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest()
assert a["bound_wrapper"]["sha256"] == s, "wrapper differs from the bound revision"
PY
for port in 8001 8006; do
  m=$(curl -s -m 5 http://127.0.0.1:$port/metrics | grep -E '^vllm:num_requests_(running|waiting)' | awk '{s+=$2} END {print s+0}')
  [ "$m" = "0" ] || { echo "REFUSED: endpoint $port busy ($m)"; exit 2; }
done
[ -z "$(git -C "$WQ" status --porcelain --untracked-files=no)" ] && [ "$(git -C "$WQ" rev-parse HEAD)" = "$(git -C "$W" rev-parse 'candidate-edumas3-m15mem^{commit}')" ] || { echo "REFUSED: runner checkout is not the clean tag"; exit 2; }
cd "$WQ"; set -a; . ./.env; set +a
EDUMAS_MEMQUAL_APPROVED=$H HF_HUB_OFFLINE=1 .venv/bin/python "$W/scripts/m16_qual_strict.py" observe --runner-root "$WQ" --expect-hash $H --slot-lock $LOCK -- --mode live --authorization "$AUTH" --out "$OUT"
HF_HUB_OFFLINE=1 .venv/bin/python "$W/scripts/m16_qual_strict.py" verify --runner-root "$WQ" --expect-hash $H --out "$OUT"
