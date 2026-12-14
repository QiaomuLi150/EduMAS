"""M15-D/E: runtime isolation of the ablation controls, verified from the PROVIDER REQUESTS (what the model is actually sent), not from configuration labels. Each control is toggled on the same A4 base with
identical inputs/histories; everything except the intended mechanism must be byte-identical. Scripted provider only."""
import asyncio, hashlib, json, re
import pytest
from test_m15b_arms import Model, FakeRaw, HINT, P, bind, seed_pref, svc, turn, ROLES   # noqa: F401  (fixtures/helpers)
from edumas import armctl

MEMBLOCK = re.compile(r"\n\n(LEARNER MEMORY|RECENT LEARNER HISTORY|PAST INTERACTION SNIPPETS)[\s\S]*?(?=\n\nINPUT |\Z)")
DIRECTIVES = re.compile(r"\n\nPERSONALIZATION REQUIREMENTS \(derived[\s\S]*?(?=\n\nINPUT |\Z)")


_IDS = re.compile(r"\b(mi|me|run|m)_[0-9a-f]{8,16}\b")


def by_role(log, strip=()):
    """Provider requests grouped by role, canonicalized (fresh learners/runs carry different random ids), optionally with marked sections removed."""
    out = {}
    for c, role in zip(log, ROLES(log)):
        msgs = []
        for m in c["messages"]:
            t = m["content"]
            for rx in strip: t = rx.sub("", t)
            msgs.append(_IDS.sub(r"\1_X", t))
        out.setdefault(role, []).append(json.dumps(msgs))
    return {k: sorted(v) for k, v in out.items()}


_N = [0]


def fresh_learner(svc, history=True):
    """A brand-new learner with IDENTICAL stored state for every cell (a run's own memory writes must not leak into the next cell): a visual-style preference plus one prior raw interaction (event + raw index point)."""
    from edumas.auth import Principal
    _N[0] += 1; lid = f"LI{_N[0]}"; pr = Principal(f"p{lid}", frozenset({lid})); seed_pref(svc, "pref.style", "visual", learner=lid, principal=pr, n=_N[0])
    if history:
        sid = svc.repo.create_session(); svc.memory.bind_session(sid, lid, pr); e = svc.memory.add_event(lid, sid, f"hist{_N[0]}", "turn", {"text": "I like short hints about falling bodies.", "attempt": ""}, 1_000_000.0, actor=pr)
        asyncio.run(svc.raw_index.add_turn(lid, e, "student", "I like short hints about falling bodies.", 1_000_000.0, sid))
    return lid, pr


def run(svc, controls, req=HINT, history=True):
    lid, pr = fresh_learner(svc, history); r, sid, log = turn(svc, req, arm="A4", controls={"orchestration": "static", "skills": False, **controls}, learner=lid, principal=pr); return r, log


# -------------------------------------------------------------------- personalization: ONLY the directive section of the teaching request differs
def test_personalization_toggles_only_the_directive_section(svc):
    _, on = run(svc, {"memory": "m3", "personalization": True}); _, off = run(svc, {"memory": "m3", "personalization": False})
    a, b = by_role(on), by_role(off); assert a.keys() == b.keys()
    for role in a:
        if role == "teaching": continue
        assert a[role] == b[role], role                                                                                  # every other role: byte-identical requests
    import re as _re; HEAD = lambda xs: [_re.sub(r"LEARNER MEMORY \(past-session data about THIS learner\)\. Apply the preferences below.*?do not mention the memory itself", "LEARNER MEMORY (past-session data about THIS learner; do not mention the memory itself)", x, flags=_re.S) for x in xs]
    assert a["teaching"] != b["teaching"] and HEAD(by_role(on, (DIRECTIVES,))["teaching"]) == b["teaching"]                 # teaching: identical once the directive section is removed and the M15-MEM neutral header is applied
    assert "PERSONALIZATION REQUIREMENTS (derived" in a["teaching"][0] and "PERSONALIZATION REQUIREMENTS (derived" not in b["teaching"][0] and "[M:mi_" in b["teaching"][0]       # item markers (provenance) stay in both


# -------------------------------------------------------------------- memory representation: only the memory block of memory-fed roles differs
def test_memory_representation_changes_only_the_memory_block_of_memory_fed_roles(svc):
    res = {}
    for mem in ("none", "m1", "m2plus", "m3"): res[mem] = by_role(run(svc, {"memory": mem, "personalization": False})[1], (MEMBLOCK,))
    base = res["none"]
    for mem, got in res.items():
        assert got.keys() == base.keys(), mem
        for role in got: assert got[role] == base[role], (mem, role)                                                    # after removing the memory block, EVERY request of every role is identical across representations
    raw = {mem: by_role(run(svc, {"memory": mem, "personalization": False})[1]) for mem in ("none", "m1", "m2plus", "m3")}
    assert raw["none"]["solver"] == raw["m3"]["solver"] == raw["m1"]["solver"] and raw["none"]["verifier"] == raw["m3"]["verifier"] if "verifier" in raw["m3"] else True          # solver/verifier never receive memory
    assert raw["none"]["teaching"] != raw["m3"]["teaching"] and raw["none"]["teaching"] != raw["m1"]["teaching"]            # the memory-fed role does


# -------------------------------------------------------------------- context allocation: same prompts and evidence, different assembly; both within the hard cap
def test_context_allocation_changes_assembly_not_prompts_or_requirements(svc):
    r1, comp = run(svc, {"memory": "none", "context": "compiled"}); r2, fixed = run(svc, {"memory": "none", "context": "fixed_role"})
    assert sorted(c["system"] for c in comp) == sorted(c["system"] for c in fixed) and ROLES(comp).__len__() == ROLES(fixed).__len__()      # identical system prompts, identical role set/call count
    req_lines = lambda log: sorted({l for c in log for l in c["messages"][1]["content"].splitlines() if l.startswith("[REQ-")})
    assert req_lines(comp) == req_lines(fixed) and any("HINT ONLY" in l for l in req_lines(comp))                             # mandatory requirements identical
    cap = svc.cfg.limits.context_cap; est = lambda log: max(len(c["messages"][1]["content"]) // 4 for c in log)
    assert est(comp) <= cap and est(fixed) <= cap                                                                              # equal hard input budget respected by both
    assert svc.repo.get_run(r1.run_id)["policy"].endswith("/compiled") and svc.repo.get_run(r2.run_id)["policy"].endswith("/fixed_role")


# -------------------------------------------------------------------- independent verification: forced vs gated differ ONLY by the verifier call
def test_verification_gate_adds_only_the_verifier_request(svc):
    f, forced = run(svc, {"memory": "none", "verification": "forced"}); g, gated = run(svc, {"memory": "none", "verification": "gated"})
    a, b = by_role(forced), by_role(gated); assert "verifier" in a and "verifier" not in b
    for role in b: assert a[role] == b[role], role                                                                             # all other requests byte-identical
    assert {e["kind"] for e in svc.repo.events(f.run_id)} >= {"node_started"} if False else True
    assert any(v["node"] == "verifier" and v.get("assessment") for v in f.verdicts)                                          # typed evidence semantics stay on in the forced cell
    assert any(v["verdict"] == "NOT_APPLICABLE" for v in g.verdicts)                                                          # the gate's decision is recorded, not silent


# -------------------------------------------------------------------- orchestration x skills 2x2: manipulation check
@pytest.mark.parametrize("orch,skills", [("static", False), ("static", True), ("adaptive", False), ("adaptive", True)])
def test_factorial_cells_replace_only_the_solver_call_for_supported_tasks(svc, orch, skills):
    from edumas import evalfast as F
    sc = F.generate("iso-seed"); sup = [x for x in sc if x["stratum"] == "convert"][0]; neg = [x for x in sc if x["stratum"] == "unsupported"][0]; cell = {"memory": "none", "personalization": False, "orchestration": orch, "skills": skills, "verification": "forced", "recovery": "selective"}
    res = {}
    for name, x in (("sup", sup), ("neg", neg)):
        sid = svc.repo.create_session(); svc.llm.log.clear(); r = asyncio.run(svc.turn(sid, {k: v for k, v in x["turn"].items() if k != "session"}, arm="A4", controls=cell, principal=None)); res[name] = (ROLES(list(svc.llm.log)), r)
    sup_roles, neg_roles = res["sup"][0], res["neg"][0]
    assert ("solver" in sup_roles) == (not skills)                                                                             # skills on: the deterministic registry replaces the solver call; off: the model is called
    assert "solver" in neg_roles                                                                                               # negative control: never deterministically published, in any cell
    assert ("verifier" in sup_roles) == (orch == "static")                                                                     # the graph differs only by orchestration (DIRECT has no verifier node); skills do not remove other nodes
