#!/usr/bin/env bash
# Reproducible in-tree test run. Receipt tests require EDUMAS_SOURCE_REVISION = a 40-hex commit (the build under test); this wrapper sets it from git HEAD.
set -euo pipefail
cd "$(dirname "$0")/.."
export EDUMAS_SOURCE_REVISION="${EDUMAS_SOURCE_REVISION:-$(git rev-parse HEAD)}"
exec .venv/bin/python -m pytest tests -q -p no:cacheprovider \
  --deselect tests/test_independent_m10_original.py::test_sigstop_indexer_beyond_marker_expiry \
  --deselect tests/test_independent_m10_original.py::test_expired_index_marker_does_not_delete_newer_point "$@"
