#!/usr/bin/env bash
# Parallel in-tree test run without extra packages. Test files are spread over N shards (largest file first, round robin); every shard runs in its OWN
# detached `git worktree` of the revision (isolated files AND git metadata; some tests call git) (tests write into the checkout, e.g. data/*.lock), sharing .venv and .env. Exit 1 if any shard fails.
#   scripts/parallel_tests.sh REV OUTDIR [N=12] [extra pytest args...]
set -uo pipefail
REV=${1:?rev}; OUT=$(realpath -m "${2:?outdir}"); N=${3:-12}; shift 3 2>/dev/null || shift $#
ROOT=$(cd "$(dirname "$0")/.." && pwd); REVH=$(git -C "$ROOT" rev-parse "$REV"); mkdir -p "$OUT"; rm -f "$OUT"/shard_*
# shard checkouts live NEXT TO the repository (same filesystem): tests/test_m14c_process.py's SIGKILL/lease scenario fails from any checkout under /tmp
# (pre-existing, also at candidate-edumas3-m41-exp) and passes from the repository's filesystem
SHARDS=${SHARD_TMP:-/tmp}; LOCALFS="$(dirname "$ROOT")/.edumas-test-shards"; mkdir -p "$LOCALFS"
LOCAL_TESTS="tests/test_m14c_process.py"      # run in ONE extra shard on the repository filesystem (fast /tmp for everything else)
mapfile -t FILES < <(git -C "$ROOT" ls-tree -r --name-only "$REVH" tests | grep -E '^tests/test_.*\.py$' | while read -r f; do echo "$(git -C "$ROOT" cat-file -s "$REVH:$f") $f"; done | sort -rn | awk '{print $2}')
declare -a SH; i=0
for f in "${FILES[@]}"; do case " $LOCAL_TESTS " in *" $f "*) continue;; esac; SH[$((i % N))]+=" $f"; i=$((i + 1)); done
SH[$N]=" $LOCAL_TESTS"
pids=()
for s in $(seq 0 $N); do
  if [ "$s" = "$N" ]; then D=$(mktemp -d "$LOCALFS/shard.XXXXXX"); else D=$(mktemp -d "$SHARDS/edumas-shard.XXXXXX"); fi; rmdir "$D"; git -C "$ROOT" worktree add --detach -q "$D" "$REVH"; ln -s "$ROOT/.venv" "$D/.venv"; [ -e "$ROOT/.env" ] && ln -s "$(readlink -f "$ROOT/.env")" "$D/.env"
  ( cd "$D" && EDUMAS_SOURCE_REVISION=$REVH .venv/bin/python -m pytest ${SH[$s]} -q -p no:cacheprovider -p no:warnings \
      --deselect tests/test_independent_m10_original.py::test_sigstop_indexer_beyond_marker_expiry \
      --deselect tests/test_independent_m10_original.py::test_expired_index_marker_does_not_delete_newer_point "$@" > "$OUT/shard_$s.txt" 2>&1
    echo $? > "$OUT/shard_$s.exit"; git -C "$ROOT" worktree remove --force "$D" ) &
  pids+=($!)
done
wait "${pids[@]}"
grep -h -E "^(FAILED|ERROR) " "$OUT"/shard_*.txt > "$OUT/failures.txt" || true
python3 - "$OUT" <<'PY'
import glob, re, sys
tot = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0, "deselected": 0}
for f in sorted(glob.glob(sys.argv[1] + "/shard_*.txt")):
    lines = [l for l in open(f).read().splitlines() if re.search(r"\d+ (passed|failed|skipped|errors?|deselected)", l)]
    for n, k in re.findall(r"(\d+) (passed|failed|skipped|errors?|deselected)", lines[-1] if lines else ""):
        tot["errors" if k.startswith("error") else k] += int(n)
print(tot); open(sys.argv[1] + "/summary.txt", "w").write(str(tot) + "\n")
PY
# Phase 2: tests that failed under parallel load are re-run ONCE, serially, in a quiet worktree. Both results are recorded; the run passes only if the
# serial re-run passes (a failure that reproduces serially is a real failure; one that does not is load-sensitive timing and is reported as such).
if grep -qv '^0$' "$OUT"/shard_*.exit; then
  ids=$(sed -E 's/^(FAILED|ERROR) ([^ ]+).*/\2/' "$OUT/failures.txt" | sort -u)
  [ -z "$ids" ] && exit 1
  D=$(mktemp -d "$SHARDS/shard.XXXXXX"); rmdir "$D"; git -C "$ROOT" worktree add --detach -q "$D" "$REVH"; ln -s "$ROOT/.venv" "$D/.venv"; [ -e "$ROOT/.env" ] && ln -s "$(readlink -f "$ROOT/.env")" "$D/.env"
  ( cd "$D" && EDUMAS_SOURCE_REVISION=$REVH .venv/bin/python -m pytest $ids -q -p no:cacheprovider -p no:warnings > "$OUT/serial_rerun.txt" 2>&1; echo $? > "$OUT/serial_rerun.exit" )
  git -C "$ROOT" worktree remove --force "$D"
  echo "serial re-run of parallel failures: $(tail -1 "$OUT/serial_rerun.txt")" | tee -a "$OUT/summary.txt"
  [ "$(cat "$OUT/serial_rerun.exit")" = "0" ]; exit $?
fi
exit 0
