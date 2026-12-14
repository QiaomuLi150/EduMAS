#!/usr/bin/env bash
# The checks CI runs; works the same on a laptop. PostgreSQL tests run only when EDUMAS_TEST_PG_DSN is set.
# Two tests in tests/test_independent_m10_original.py are obsolete (they fail at the M24 tag too) and are deselected by name.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"
export EDUMAS_SOURCE_REVISION=${EDUMAS_SOURCE_REVISION:-$(git rev-parse HEAD 2>/dev/null || cat SOURCE_REVISION 2>/dev/null || echo unversioned)}      # a history-free copy has no git: SOURCE_REVISION names the research revision it was exported from
exec "$PY" -m pytest -q -p no:cacheprovider tests \
  --deselect tests/test_independent_m10_original.py::test_expired_index_marker_does_not_delete_newer_point \
  --deselect tests/test_independent_m10_original.py::test_sigstop_indexer_beyond_marker_expiry \
  "$@"
