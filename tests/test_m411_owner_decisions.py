"""M4.11 owner decisions (2026-12-05). Scripted dispatch only; no inference.
D2: forced verification (A3) never publishes UNVERIFIED: a verifier cap denial terminates (abstain), never cap-skip.
D3: operator-only observed_at override on POST /v1/sessions/{sid}/turns (admin principal + EDUMAS_OPERATOR_TIME=1; finite, <= admission)."""
import json
import pytest
from edumas import api
from edumas.auth import AuthRegistry
from test_m444_cap_skip import E0_03, Relay, _run
from test_m15b1_integrity import HINT, stack  # noqa: F401  (fixture)


@pytest.mark.parametrize("body", [E0_03, HINT])
def test_forced_verification_abstains_instead_of_unverified(stack, body):
    relay = Relay(body); _, _, r, j = _run(stack, body, "A3", "f411" + str(len(body["text"])), relay)
    d = r.json()
    assert d["status"] == "abstained" and "UNVERIFIED" not in d["answer"] and "NOT independently verified" not in (d["verification_scope"] or "")
    assert relay.local == ["verifier"] and j.get("terminal_receipt")
    ev = stack.repo.events(j["run"]["run_id"])
    assert not any(e["kind"] == "recovery" for e in ev) and not any(e["kind"] == "node_skipped" and e["data"].get("reason") == "cap_denied" for e in ev)


def test_forced_rollback_restores_cap_skip(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_M411", "0")
    relay = Relay(E0_03); _, _, r, _ = _run(stack, E0_03, "A3", "f411rb", relay)
    assert r.json()["status"] == "completed" and "UNVERIFIED" in r.json()["answer"]


def test_gated_arm_still_published_without_denial(stack):
    relay = Relay(E0_03); _, _, r, _ = _run(stack, E0_03, "A4", "g411", relay)
    assert r.json()["status"] == "completed" and relay.local == []


ADMIN = "secret-key-OP"


def _with_admin(stack, tmp_path):
    p = tmp_path / "auth.json"; d = json.loads(p.read_text())
    d["keys"].append({"sha256": AuthRegistry.hash_key(ADMIN), "principal": "op", "learners": [], "admin": True}); p.write_text(json.dumps(d))
    api._state.pop("auth", None)


def _turn(stack, sid, q, key):
    rv = stack.reserve()
    return stack.c.post(f"/v1/sessions/{sid}/turns?resv_id={rv}&lease_id={stack.lid}{q}", json={**HINT, "idempotency_key": key}, headers=stack.H)


def test_override_disabled_by_default(stack, tmp_path, monkeypatch):
    monkeypatch.delenv("EDUMAS_OPERATOR_TIME", raising=False); _with_admin(stack, tmp_path)
    sid = stack.session(); stack.H = {"Authorization": "Bearer " + ADMIN}
    assert _turn(stack, sid, "&observed_at=500", "t0").status_code == 400


def test_override_requires_admin(stack, monkeypatch):
    monkeypatch.setenv("EDUMAS_OPERATOR_TIME", "1"); sid = stack.session()
    assert _turn(stack, sid, "&observed_at=500", "t1").status_code == 403


@pytest.mark.parametrize("bad", ["1e30", "-5", "0", "nan", "inf"])
def test_override_rejects_bad_times(stack, tmp_path, monkeypatch, bad):
    monkeypatch.setenv("EDUMAS_OPERATOR_TIME", "1"); _with_admin(stack, tmp_path)
    sid = stack.session(); stack.H = {"Authorization": "Bearer " + ADMIN}
    assert _turn(stack, sid, f"&observed_at={bad}", "tb" + bad).status_code in (400, 422)


def test_admin_override_sets_memory_observation_time(stack, tmp_path, monkeypatch):
    monkeypatch.setenv("EDUMAS_OPERATOR_TIME", "1"); _with_admin(stack, tmp_path)
    stack.H.update({"Authorization": "Bearer " + ADMIN}); sid = stack.session()      # the session is bound to the operator principal
    r = _turn(stack, sid, "&observed_at=500", "t2"); assert r.status_code == 200, r.text
    rows = stack.repo.q("SELECT observed_at FROM mem_events WHERE session_id=?", (sid,))
    assert rows and all(float(x[0]) == 500.0 for x in rows)
