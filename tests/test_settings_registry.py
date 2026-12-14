import re, subprocess
from pathlib import Path
from edumas import settings as S
ROOT = Path(__file__).resolve().parents[1]

def test_every_env_name_is_registered():
    out = subprocess.run(r"""grep -rhoE "[\"'](EDUMAS_[A-Z0-9_]+)[\"']" src/edumas demo scripts""", shell=True, capture_output=True, text=True, cwd=ROOT).stdout
    names = {x.strip("\"'") for x in out.split()}; missing = sorted(n for n in names if n not in S.REGISTRY); assert not missing, f"unregistered EDUMAS_* names: {missing}"

def test_audit_flags_typos_gates_and_hides_secrets():
    r = S.audit_environment({"EDUMAS_MEMROY": "1", "EDUMAS_M420": "1", "EDUMAS_A2QUAL_APPROVED": "x", "EDUMAS_LLM_API_KEY": "secret-value", "EDUMAS_WORKERS": "4"})
    assert r["unknown"] == ["EDUMAS_MEMROY"] and r["experimental_set"] == ["EDUMAS_M420=1"] and r["authorization_gates_set"] == ["EDUMAS_A2QUAL_APPROVED"] and not r["ok"] and "secret-value" not in str(r)

def test_experimental_flags_are_disjoint_from_serving_and_infrastructure():
    c = S.by_category(); assert set(c["experimental_flag"]).isdisjoint(c["serving"]) and "EDUMAS_M420" in c["experimental_flag"]
