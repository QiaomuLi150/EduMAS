"""Streamlit front end driven by streamlit's AppTest with a scripted model (no live inference). Skipped when Streamlit cannot be imported (CI's app job installs it; a local isolated install in .deps-streamlit also works)."""
import importlib.util, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]; DEPS = ROOT / ".deps-streamlit"
if DEPS.exists(): sys.path.insert(0, str(DEPS))
pytestmark = pytest.mark.skipif(importlib.util.find_spec("streamlit") is None, reason="Streamlit is not installed (requirements/app.txt)")


def test_streamlit_app_runs_a_natural_turn_and_shows_profile_and_removal(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    from test_m22_pedagogy_pipeline import EduLLM
    from test_m12_memory_budget_receipt import make
    spec = importlib.util.spec_from_file_location("edumas_tutor_server", ROOT / "demo" / "tutor" / "server.py"); srv = importlib.util.module_from_spec(spec); sys.modules["edumas_tutor_server"] = srv; spec.loader.exec_module(srv)
    svc = make(monkeypatch, tmp_path); svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Which law connects net force, mass and acceleration?"); srv.STATE["svc"] = svc
    at = AppTest.from_file(str(ROOT / "demo" / "tutor" / "streamlit_app.py"), default_timeout=30).run(); assert not at.exception
    at.sidebar.selectbox[0].set_value("struggling_fbd"); at.sidebar.button[0].click().run(); assert not at.exception
    at.chat_input[0].set_value("Please give me a hint, not the answer.").run(); assert not at.exception
    assert any("Which law connects" in m.value for m in at.markdown) and any("free-body" in m.value.lower() or "free body" in m.value.lower() for m in at.markdown)
    removes = [b for b in at.button if b.label == "remove"]; assert removes
    removes[0].click().run(); assert not at.exception
    sys.modules.pop("edumas_tutor_server", None)


def test_streamlit_switching_course_keeps_conversations_and_progress_apart(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    from test_m22_pedagogy_pipeline import EduLLM
    from test_m12_memory_budget_receipt import make
    spec = importlib.util.spec_from_file_location("edumas_tutor_server", ROOT / "demo" / "tutor" / "server.py"); srv = importlib.util.module_from_spec(spec); sys.modules["edumas_tutor_server"] = srv; spec.loader.exec_module(srv)
    svc = make(monkeypatch, tmp_path); svc.llm = svc.exec.llm = EduLLM(svc.cfg, single="Here is a question for you."); srv.STATE["svc"] = svc
    at = AppTest.from_file(str(ROOT / "demo" / "tutor" / "streamlit_app.py"), default_timeout=30).run(); assert not at.exception
    course = lambda: next(s for s in at.sidebar.selectbox if s.label == "Course")
    at.sidebar.button[0].click().run()
    at.chat_input[0].set_value("give me a question").run(); assert not at.exception
    assert any("give me a question" in m.value for m in at.markdown)
    course().set_value("calc101").run(); assert not at.exception
    assert not any("give me a question" in m.value for m in at.markdown)      # the physics conversation is not shown under calculus
    at.chat_input[0].set_value("give me another question").run(); assert not at.exception
    assert any("C-" in i.value for i in at.info)
    course().set_value("phys101").run()
    assert any("give me a question" in m.value for m in at.markdown) and not any("C-" in i.value for i in at.info)
    sys.modules.pop("edumas_tutor_server", None)
