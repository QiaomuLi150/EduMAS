#!/usr/bin/env python
"""M17-A: Codex's M17-B strict-wrapper probes (codex_assurance/reports/m17b/strict_probes.py) re-run against strict wrapper v2, with the CORRECTED expectations
(every fail-open case must now fail; malformed usage must yield a terminal row, never coercion). Uses the real sealed plan of a clean tag checkout + a
dry-rehearsal artifact directory.   m42_strict_probes.py CLEAN_TAG_CHECKOUT REHEARSAL_DIR"""
import asyncio, contextlib, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
import httpx
sys.path.insert(0, str(Path(__file__).resolve().parent))
import m16_qual_strict as s

root, fixture = map(Path, sys.argv[1:3])
runner = s._load_runner(root); request = runner.request(); expected = "62cd9871f4ad6c27bdd05b0283fe441e69a075204a3ba1cce099c5f222cf0f8f"
assert request["identity"]["tree_clean"] and runner.request_hash(request) == expected
runner.request = lambda: request
MUT = {
    "baseline": lambda o, r: None,
    "usage_mismatch": lambda o, r: r["accounting"]["encoder_reconcile"].update(mismatched=[{"dispatch": "mutated"}]),
    "usage_unreported": lambda o, r: r["accounting"]["encoder_reconcile"].update(unreported=1),
    "bad_invariant": lambda o, r: r["accounting"].update(invariant_ok=False),
    "row_outcome_disagrees": "rows",
    "unsettled_resources": lambda o, r: r["accounting"].update(reserved_attempts=1, reserved_embeddings=1, active_slots=1),
    "omitted_screen": lambda o, r: r["part_b"].update(screen={}),
    "extra_screen_key": lambda o, r: r["part_b"]["screen"].update(extra=True),
    "screen_value_not_bool": lambda o, r: r["part_b"]["screen"].update(budget=1),
    "journal_usage_conflicts": "journal", "journal_unknown_dispatch": "journal_unknown", "ledger_open_slot": "ledger", "summary_inflated": "summary",
}
with tempfile.TemporaryDirectory() as temp:
    base = Path(temp); codes = {}
    for label, mut in MUT.items():
        out = base / label; shutil.copytree(fixture, out); rp = out / "report.json"; rep = json.loads(rp.read_text())
        if callable(mut): mut(out, rep)
        elif mut == "rows":
            f = out / "observer/per_request.jsonl"; rows = [json.loads(x) for x in f.read_text().splitlines()]; rows[0].update(outcome="unknown_outcome", reported=0)
            f.write_text("".join(json.dumps(x) + "\n" for x in rows))
        elif mut in ("journal", "journal_unknown"):
            f = out / "observer/journal_rows.json"; j = json.loads(f.read_text())
            if mut == "journal": j[3]["actual_tokens"] += 1
            else: j.append({"dispatch_id": "unexplained", "est_tokens": 1, "state": "dispatched", "actual_tokens": None})
            f.write_text(json.dumps(j))
        elif mut == "ledger":
            f = out / "observer/ledger_final.json"; l = json.loads(f.read_text()); l["active_slots"] = 1; f.write_text(json.dumps(l))
        elif mut == "summary":
            f = out / "observer/summary.json"; sm = json.loads(f.read_text()); sm["outcomes"]["matched"] += 1; f.write_text(json.dumps(sm))
        rp.write_text(json.dumps(rep))
        with contextlib.redirect_stdout(io.StringIO()):
            try: s.cmd_verify(SimpleNamespace(runner_root=str(root), out=str(out), expect_hash=expected))
            except SystemExit as e: codes[label] = e.code
    want = {k: (0 if k == "baseline" else 1) for k in MUT}
    assert codes == want, codes
    from edumas.encoder_tokens import get
    body = ["This is a DEV accounting control."]; count = get().count_text(body[0])
    plan = [{"sha": s._texts_sha(body), "tokens": count, "purpose": "dev"} for _ in range(3)]
    req = httpx.Request("POST", "http://offline.invalid/v1/embeddings", json={"input": body}); usage = {}
    for label, u in (("missing", {}), ("fractional", {"prompt_tokens": count + .5}), ("numeric_string", {"prompt_tokens": str(count)}), ("bool", {"prompt_tokens": True}),
                     ("invalid_shape", ["bad"]), ("nonnumeric", {"prompt_tokens": "bad"}), ("conflicting", {"prompt_tokens": count, "total_tokens": count + 1}), ("exact", {"prompt_tokens": count})):
        o = s.Observer(plan, "m15mem_q_", base / label); rec = asyncio.run(o.before(req)); o.after(rec, response=httpx.Response(200, json={"usage": u}))
        usage[label] = (o.rows[-1]["outcome"], o.inflight)
    assert usage == {"missing": ("unreported", 0), "fractional": ("invalid_usage", 0), "numeric_string": ("invalid_usage", 0), "bool": ("invalid_usage", 0), "invalid_shape": ("invalid_usage", 0),
                     "nonnumeric": ("invalid_usage", 0), "conflicting": ("conflicting_usage", 0), "exact": ("matched", 0)}, usage
    o = s.Observer(plan, "m15mem_q_", base / "serial"); asyncio.run(o.before(req))
    try: asyncio.run(o.before(req)); raise AssertionError("second concurrent start admitted for a serial request")
    except RuntimeError as e: assert "in-flight limit" in str(e)
    lockp = base / "slot.lock"; held = s.acquire_slot(str(lockp))
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(Path(__file__).parent)!r}); import m16_qual_strict as s; s.acquire_slot({str(lockp)!r})"], capture_output=True, text=True)
    assert r.returncode != 0 and "REFUSED" in (r.stdout + r.stderr); held.close()
    print(json.dumps({"request_hash": expected, "wrapper_sha256": s.WRAPPER_SHA256, "verifier_exit_codes": codes, "usage_probes": {k: v[0] for k, v in usage.items()},
                      "serial_second_start_refused": True, "cross_process_slot_lock_refused": True}, indent=1))
