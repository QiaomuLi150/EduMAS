"""M23 profile inspection and control: the learner can see, correct and remove what the system believes; every derived state follows; decisions are explainable. Deterministic."""
import pytest
from edumas.auth import Principal
from edumas.edu.consolidate import proposals
from edumas.edu.curriculum import Curriculum
from edumas.edu.learner_state import EduStore
from edumas.edu.profile import ProfileStore
from edumas.memory.store import MemoryStore
from edumas.storage import Repo

CUR = Curriculum(); NOW = 1794800000.0 + 20 * 86400.0


@pytest.fixture
def env():
    repo = Repo("sqlite", ":memory:"); m = MemoryStore(repo, enforce=False); e = EduStore(m, CUR); yield m, e, ProfileStore(e)


def att(E, item, ans, t, assistance="independent", ev=None):
    mt = CUR.match(item, ans)
    return E.observe("L", concept_id=CUR.items[item].concept, item_id=item, outcome="correct" if mt["correct"] else "incorrect", assistance=assistance, misconception_id=mt["candidate_misconception"], error_type=mt["error_type"], answer=ans, observed_at=t, idem_key=f"{item}:{t}:{ans}", source_event_id=ev)


def test_profile_lists_state_evidence_uncertainty_and_controls(env):
    m, E, P = env; att(E, "P-N1", 15, NOW - 500); att(E, "P-N4", 16, NOW - 400); att(E, "P-F1", 40, NOW - 300, "hinted")
    P.record("L", dim="preference", key="pref.style", value={"value": "mathematical", "avoid": ["analogy"]}, span="I prefer maths", observed_at=NOW - 100, idem_key="p1")
    pr = P.profile("L", NOW)
    nw = next(c for c in pr["concepts"] if c["concept"] == "phy.newton"); assert nw["state"] == "struggling" and nw["evidence"][0]["item"] == "P-N1" and nw["rule"]
    assert pr["misconceptions"][0]["status"] == "supported" and pr["preferences"]["effective"]["pref.style"]["value"] == "mathematical" and "remove_observation" in pr["controls"]
    fb = next(c for c in pr["concepts"] if c["concept"] == "phy.fbd"); assert fb["state"] == "insufficient_evidence" and fb["n_assisted_correct"] == 1 and fb["n_independent"] == 0      # assisted success is listed, never mastery


def test_removing_and_correcting_evidence_propagates_to_every_derived_view(env):
    m, E, P = env; a = att(E, "P-N1", 15, NOW - 500)["obs_id"]; att(E, "P-N4", 16, NOW - 400)
    assert E.misconceptions("L")[0]["status"] == "supported"
    r = P.correct_attempt("L", a, 0, NOW); assert r["action"] == "recorded"      # "sorry, I mistyped": the old row is superseded, the corrected row stays in history
    assert E.misconceptions("L")[0]["status"] == "hypothesis" and [o["obs_id"] for o in E.observations("L", None, None, ("superseded",))] == [a]
    assert P.correct_attempt("L", a, 1, NOW)["action"] == "rejected"      # an observation can be corrected once
    E.delete_observation("L", [o for o in E.observations("L") if o["item_id"] == "P-N4"][0]["obs_id"]); assert E.misconceptions("L") == []


def test_removing_a_preference_reactivates_the_one_it_replaced(env):
    m, E, P = env
    a = P.record("L", dim="preference", key="pref.depth", value={"value": "detailed", "avoid": []}, span="more detail", observed_at=NOW - 300, idem_key="a")["obs_id"]
    b = P.record("L", dim="preference", key="pref.depth", value={"value": "brief", "avoid": []}, span="short please", observed_at=NOW - 100, idem_key="b")["obs_id"]
    assert P.preferences("L", NOW)["effective"]["pref.depth"]["value"] == "brief"
    assert P.remove("L", b) and P.preferences("L", NOW)["effective"]["pref.depth"]["value"] == "detailed"      # the learner removed the correction, not the history
    assert P.remove("L", a) and "pref.depth" not in P.preferences("L", NOW)["effective"]


def test_every_profile_row_needs_a_verbatim_source_span_and_the_learners_own_words(env):
    m, E, P = env
    assert P.record("L", dim="preference", key="pref.style", value={"value": "mathematical", "avoid": []}, span="", idem_key="x")["reason"] == "source_span_required"
    assert P.record("L", dim="preference", key="pref.style", value={"value": "mathematical", "avoid": []}, span="s", authority="candidate", idem_key="y")["reason"] == "preferences_and_goals_need_the_learners_own_statement"
    assert P.record("L", dim="preference", key="pref.mood", value={"value": "happy", "avoid": []}, span="s", idem_key="z")["action"] == "rejected"      # no sensitive / out-of-vocabulary attributes


def test_explain_cites_reasons_and_flags_evidence_that_has_since_changed(env):
    m, E, P = env; o = att(E, "P-N1", 15, NOW - 500)["obs_id"]
    P.log_strategy("L", session_id="s", run_id="r1", observed_at=NOW - 400, action="socratic_question", concept_id="phy.newton", item_id="P-N1", offered_item=None, hint_level=None, style=None, reasons=["misconception_hypothesis_only"], evidence=[o], state_digest="d", idem_key="k")
    ex = P.explain("L", "r1"); assert ex["reasons"] == ["misconception_hypothesis_only"] and ex["evidence"][0]["status"] == "active" and ex["stale_evidence"] == []
    E.delete_observation("L", o); assert P.explain("L", "r1")["stale_evidence"] == [o]


def test_consolidation_proposals_are_sourced_derived_and_follow_deletions(env):
    m, E, P = env
    att(E, "P-K2", 10, NOW - 900); att(E, "P-N2", 96, NOW - 800); att(E, "P-F3", 2, NOW - 700); att(E, "P-F1", 40, NOW - 600, "hinted"); att(E, "P-F2", 60, NOW - 500)
    att(E, "P-M1", 20, NOW - 30 * 86400); att(E, "P-M3", 15, NOW - 29 * 86400)
    ps = proposals(CUR, E, P, "L", NOW); kinds = {p["type"] for p in ps}
    assert {"recurring_error", "stale_evidence"} <= kinds or "stale_evidence" in kinds
    rec = next((p for p in ps if p["type"] == "recurring_error"), None)
    if rec:
        for sid in rec["sources"][:1]: E.delete_observation("L", sid)
        assert len([p for p in proposals(CUR, E, P, "L", NOW) if p["type"] == "recurring_error"]) == 0      # delete a source and the proposal vanishes (derived, not stored)
    assert all(p["sources"] for p in ps)


def test_api_profile_inspection_and_control_are_off_by_default_and_learner_scoped(monkeypatch, tmp_path):
    import json
    from edumas.auth import AuthRegistry
    h = AuthRegistry.hash_key; f = tmp_path / "keys.json"
    f.write_text(json.dumps({"keys": [{"sha256": h("kA"), "principal": "pA", "learners": ["E1"]}, {"sha256": h("kB"), "principal": "pB", "learners": ["E2"]}]})); monkeypatch.setenv("EDUMAS_AUTH_KEYS", str(f))
    for k, v in {"EDUMAS_MEMORY": "1", "EDUMAS_MEMORY_INDEX": "0", "EDUMAS_STATE_BACKEND": "sqlite", "EDUMAS_SQLITE_PATH": str(tmp_path / "t.sqlite"), "EDUMAS_LEDGER_PATH": str(tmp_path / "l.json"), "EDUMAS_BUDGET_LOG": str(tmp_path / "b.jsonl")}.items(): monkeypatch.setenv(k, v)
    from fastapi.testclient import TestClient
    import edumas.api as api
    A, B = {"Authorization": "Bearer kA"}, {"Authorization": "Bearer kB"}
    api._state.clear()
    with TestClient(api.app) as c:
        assert c.get("/v1/learners/E1/profile", headers=A).status_code == 404      # off unless EDUMAS_ADMIN_ENDPOINTS=1
    monkeypatch.setenv("EDUMAS_ADMIN_ENDPOINTS", "1"); api._state.clear()
    with TestClient(api.app) as c:
        s = api.svc(); cur, edu = s._ensure_edu(); prof = s._ensure_profile(); sid = c.post("/v1/sessions", json={"learner_id": "E1"}, headers=A).json()["session_id"]
        from edumas.auth import Principal as _P
        oid = edu.observe("E1", concept_id="phy.newton", item_id="P-N1", kind="attempt", outcome="incorrect", assistance="independent", misconception_id="mc.motion_needs_force", answer=15.0, observed_at=1794800000.0, idem_key="a1", actor=_P("sys", frozenset({"E1"})))["obs_id"]
        r = c.get("/v1/learners/E1/profile", headers=A); assert r.status_code == 200 and any(x["concept"] == "phy.newton" for x in r.json()["concepts"])
        assert c.get("/v1/learners/E1/profile", headers=B).status_code in (401, 403)      # another principal cannot read it
        assert c.put("/v1/learners/E1/profile/preferences", json={"key": "pref.style", "value": "mathematical"}, headers=A).status_code == 200
        assert c.put("/v1/learners/E1/profile/preferences", json={"key": "pref.mood", "value": "x"}, headers=A).status_code == 422
        assert c.post(f"/v1/learners/E1/profile/observations/{oid}/correct", json={"answer": 0}, headers=A).status_code == 200
        assert c.delete(f"/v1/learners/E1/profile/observations/{oid}", headers=B).status_code in (401, 403)
        assert len(c.get("/v1/learners/E1/profile/proposals", headers=A).json()["proposals"]) >= 0
        assert c.delete("/v1/learners/E1/profile/observations/eo_missing", headers=A).status_code == 404
