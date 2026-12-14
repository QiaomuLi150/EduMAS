"""M26-F real-browser end-to-end check: Streamlit app -> HTTP -> tutor server -> database, at product defaults (configs/release.env), with the scripted stand-in model
(its replies are not model output). Throwaway SQLite database; the tutor server is restarted halfway.
usage: PYTHONPATH=src:.deps-m24 python scripts/m26/browser_e2e.py [SCREENSHOT_DIR]"""
import glob, json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from playwright.sync_api import sync_playwright
from edumas.edu.curriculum import Curriculum

CUR = Curriculum.multi()


def port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait(url, t=60):
    end = time.time() + t
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200: return True
        except OSError: time.sleep(0.3)
    raise SystemExit(f"never came up: {url}")


def main():
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    tmp = Path(tempfile.mkdtemp(prefix="m26ui_")); stub_p, api_p, ui_p = port(), port(), port()
    env = {**os.environ}
    for line in (ROOT / "configs/release.env").read_text().splitlines():
        if line.strip() and not line.startswith("#"): k, _, v = line.partition("="); env[k.strip()] = v.split(" #")[0].strip()
    env.update(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "ui.sqlite"), EDUMAS_LLM_BASE_URL=f"http://127.0.0.1:{stub_p}/v1", EDUMAS_LLM_MODEL="stub", EDUMAS_LLM_API_KEY="",
               EDUMAS_LEDGER_PATH=str(tmp / "ledger.json"), EDUMAS_BUDGET_LOG=str(tmp / "budget.jsonl"), PYTHONPATH=f"{ROOT}/src:{ROOT}/.deps-m24:{ROOT}/.deps-streamlit")
    logs = open(tmp / "procs.log", "w"); procs = {}
    def start(name, cmd, extra=None): procs[name] = subprocess.Popen(cmd, cwd=ROOT, env={**env, **(extra or {})}, stdout=logs, stderr=subprocess.STDOUT)
    def api():
        start("api", [sys.executable, "demo/tutor/server.py", "--port", str(api_p)]); wait(f"http://127.0.0.1:{api_p}/healthz")
    start("stub", [sys.executable, "-c", f"import runpy,uvicorn; m=runpy.run_path('scripts/stub_llm_server.py'); uvicorn.run(m['app'],host='127.0.0.1',port={stub_p},log_level='warning')"])
    checks, errors = {}, []
    try:
        api()
        start("ui", [sys.executable, "-m", "streamlit", "run", "demo/tutor/streamlit_app.py", "--server.address", "127.0.0.1", "--server.port", str(ui_p), "--server.headless", "true", "--global.developmentMode", "false", "--browser.gatherUsageStats", "false"],
              {"EDUMAS_API_URL": f"http://127.0.0.1:{api_p}"})
        ui = f"http://127.0.0.1:{ui_p}"; wait(ui + "/_stcore/health")
        exe = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell*")))[-1]
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=exe); pg = b.new_page(viewport={"width": 1500, "height": 1100})
            pg.on("pageerror", lambda e: errors.append(str(e)))
            main_ = lambda: pg.locator("[data-testid=stMain]").inner_text()
            def settle(): pg.wait_for_timeout(700); pg.wait_for_function("!document.querySelector('[data-testid=stStatusWidget]')", timeout=60000); pg.wait_for_timeout(700)
            def check(name, cond, t=20):
                end = time.time() + t
                while time.time() < end:
                    try:
                        if cond(): checks[name] = True; print("ok  ", name, flush=True); return True
                    except Exception: pass
                    pg.wait_for_timeout(300)
                checks[name] = False; print("FAIL", name, flush=True); return False
            def select(label, option):
                pg.locator("[data-testid=stSelectbox]").filter(has=pg.get_by_text(label, exact=True)).get_by_role("button", name="Open").click()
                pg.get_by_role("option", name=option, exact=True).click(); settle()
            def say(text):
                n = main_().count("Tutor:"); box = pg.locator("[data-testid=stChatInput] textarea"); box.fill(text); box.press("Enter")
                end = time.time() + 60
                while time.time() < end and main_().count("Tutor:") <= n: pg.wait_for_timeout(300)
                settle()
            def exercise():
                m = re.search(r"Current exercise \(([A-Z]-[A-Z0-9]+)\)", main_()); return m.group(1) if m else None
            def expander(title): pg.locator("[data-testid=stExpander] summary").filter(has_text=title).first.click(); pg.wait_for_timeout(500)
            def preference(style, only_here):
                if not pg.get_by_role("button", name="Save preference").is_visible(): expander("Change a preference")
                select("Value", style)
                if not pg.get_by_role("button", name="Save preference").is_visible(): expander("Change a preference")
                box = pg.locator("[data-testid=stCheckbox]").filter(has_text="Only for")
                if box.locator("input").is_checked() != only_here: box.locator("label").click(); settle()
                if not pg.get_by_role("button", name="Save preference").is_visible(): expander("Change a preference")
                pg.get_by_role("button", name="Save preference").click(); settle()
            def shot(name):
                if shots: shots.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(shots / f"{name}.png"), full_page=True)

            pg.goto(ui)
            try: pg.wait_for_selector("text=Start / restart session", timeout=30000)
            except Exception: print(pg.inner_text("body")[:2000]); print(pg.content()[:500]); raise
            settle()
            pg.get_by_role("button", name="Start / restart session").click(); settle()
            check("session_starts", lambda: "Preferences:" in main_())
            say("give me a question"); phys = exercise(); check("physics_exercise_offered", lambda: phys and phys.startswith(("I-", "P-")))
            select("Course", "Calculus I"); check("switching_course_shows_a_clean_room", lambda: "Progress: Calculus I" in main_() and exercise() is None and "You:" not in main_())
            say("give me a question"); calc = exercise(); check("calculus_exercise_offered", lambda: calc and calc.startswith("C-"))
            if calc: say(f"I think it's {CUR.items[calc].answer:g}")
            check("answer_recorded_as_correct", lambda: f"{calc} - independent - correct" in main_()); shot("1_calculus_progress")
            say("give me a question"); nxt = exercise(); say("Can I get a hint, not the answer?")
            check("hint_turn_replies", lambda: main_().count("Tutor:") >= 4)
            preference("analogy", False); check("global_preference_saved", lambda: "style=analogy" in main_())
            preference("visual", True); check("course_preference_overrides_here", lambda: "style=visual" in main_())
            select("Course", "Classical mechanics"); check("other_course_keeps_global_preference", lambda: "style=analogy" in main_() and "style=visual" not in main_())
            check("other_course_conversation_kept", lambda: "give me a question" in main_() and exercise() == phys)
            check("calculus_record_not_shown_in_physics", lambda: f"{calc} - " not in main_())
            expander("Engineering inspector"); check("inspector_shows_decision_trace", lambda: pg.locator("[data-testid=stJson]").count() >= 1 and "plan" in main_())
            expander("Resume a session"); code = pg.locator("[data-testid=stSidebar] [data-testid=stCode]").inner_text().strip()
            procs["api"].terminate(); procs["api"].wait(15); api()
            pg.reload(); pg.wait_for_selector("text=Start / restart session", timeout=30000); settle()
            check("reload_forgets_the_session", lambda: "Start a session first." in main_())
            expander("Resume a session"); pg.get_by_label("Session code").fill("not-a-real-code"); pg.get_by_label("Session code").press("Enter"); settle()
            if not pg.get_by_role("button", name="Resume", exact=True).is_visible(): expander("Resume a session")
            pg.get_by_role("button", name="Resume", exact=True).click(); settle()
            check("forged_code_rejected", lambda: "That did not work" in pg.inner_text("body") and "style=" not in pg.inner_text("body"))
            pg.reload(); pg.wait_for_selector("text=Start / restart session", timeout=30000); settle()
            expander("Resume a session"); pg.get_by_label("Session code").fill(code); pg.get_by_label("Session code").press("Enter"); settle()
            if not pg.get_by_role("button", name="Resume", exact=True).is_visible(): expander("Resume a session")
            pg.get_by_role("button", name="Resume", exact=True).click(); settle()
            select("Course", "Calculus I")
            check("progress_survives_server_restart_and_reload", lambda: f"{calc} - independent - correct" in main_() and "style=visual" in main_()); shot("2_resumed_after_restart")
            pg.locator("[data-testid=stPopover] button").filter(has_text="fix answer").first.click(); pg.wait_for_timeout(500)
            field = pg.get_by_label("What you actually answered"); field.fill(f"{CUR.items[calc].answer + 100:g}"); field.press("Enter"); settle()
            if not pg.get_by_role("button", name="save", exact=True).is_visible(): pg.locator("[data-testid=stPopover] button").filter(has_text="fix answer").first.click(); pg.wait_for_timeout(500)
            pg.get_by_role("button", name="save", exact=True).click(); settle()
            check("correcting_an_answer_changes_the_record", lambda: f"{calc} - independent - incorrect" in main_())
            pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
            pg.get_by_role("button", name="remove", exact=True).first.click(); settle()
            check("removing_a_record_deletes_it", lambda: f"{calc} - " not in main_()); shot("3_after_delete")
            check("no_page_errors", lambda: not errors)
            check("no_exception_box", lambda: pg.locator("[data-testid=stException]").count() == 0)
            b.close()
    finally:
        for pr in procs.values(): pr.terminate()
        for pr in procs.values():
            try: pr.wait(10)
            except subprocess.TimeoutExpired: pr.kill()
        logs.close()
    out = {"commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "model": "scripted stand-in (no model calls)", "checks": checks, "passed": sum(checks.values()), "of": len(checks), "page_errors": errors[:5]}
    print(json.dumps(out, indent=1))
    d = ROOT / "evidence/m26f/app"; d.mkdir(parents=True, exist_ok=True); (d / "browser_e2e.json").write_text(json.dumps(out, indent=1) + "\n")
    if out["passed"] != out["of"]: print((tmp / "procs.log").read_text()[-2000:]); sys.exit(1)


if __name__ == "__main__": main()
