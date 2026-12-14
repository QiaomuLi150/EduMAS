# Final qualification logs (M28-F) and notes (M28-R)

| File | What it is |
|---|---|
| `ci_native_58f8037.txt` | full suite with native PostgreSQL and Qdrant at the M28-F tested revision (sealed, hashed in `SEAL_MANIFEST_M28F.json`; not edited) |
| `ci_native_58f8037.redacted.txt` | the same log with the test database's connection password replaced by `<redacted>`. The original contains, inside a pytest environment dump of the one failed test, the password of the disposable loopback-only test PostgreSQL container started by `scripts/m25/native_infra.sh`, a fixed throwaway value the script declares "not a secret". The release scanner flagged it, so the sanitized release drops the original and ships this copy. It was judged a false positive for credential exposure: no production or personal credential, no rotation needed. The dump held four environment variables, none sensitive |
| `ci_gate_d9dc9e6.txt`, `ci_cleanroom_58f8037.txt`, `container_58f8037/` | the gate run, the clean-room run and the container qualification of M28-F |
| `precheck/` | earlier runs, not qualification |
