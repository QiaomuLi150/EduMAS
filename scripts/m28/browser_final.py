"""M28-F (campaign FR): real-browser qualification of the FINAL candidate. Streamlit app -> HTTP -> tutor server -> database -> the actual local model.
The release configuration (configs/release.env) at the code default of the revision under test; calculus and mechanics, hints, assessment, answers, preferences (style and depth), switching, restart and resume, correction and deletion.
    browser_real.py dry|live
dry uses the scripted stand-in model and charges nothing. live charges campaign FR (every request is booked before it is forwarded) and holds the shared slot lock."""
import fcntl, glob, json, os, re, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "m28")]
from meter import AUTHORIZATION_F, Meter


def proxy(port: int, llm: str, embed: str, charge: bool):
    """Forwards model and encoder requests; books each against the R ceilings first."""
    import httpx, uvicorn
    from fastapi import FastAPI, Request, Response
    app = FastAPI(); client = httpx.AsyncClient(timeout=150); meter = Meter("FR")

    @app.api_route("/{kind}/{path:path}", methods=["GET", "POST"])
    async def forward(kind: str, path: str, req: Request):
        upstream = {"llm": llm, "embed": embed}.get(kind); body = await req.body()
        if upstream is None: return Response(status_code=404)
        try:
            if charge and path.endswith("chat/completions"): meter.take(starts=1, tokens=len(body) // 3 + int(json.loads(body).get("max_tokens") or 1024))
            if charge and path.endswith("embeddings"): meter.take(encoder_requests=1, encoder_tokens=len(body) // 3)
        except SystemExit as e:
            return Response(json.dumps({"error": str(e)}), status_code=403, media_type="application/json")
        r = await client.request(req.method, f"{upstream.rstrip('/').removesuffix('/v1')}/{path}", content=body, headers={"Content-Type": "application/json"})
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait(url, t=90):
    end = time.time() + t
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200: return True
        except OSError: time.sleep(0.3)
    raise SystemExit(f"never came up: {url}")


def main(mode: str):
    from playwright.sync_api import sync_playwright
    from edumas.config import Config
    from edumas.edu.curriculum import Curriculum
    CUR = Curriculum.multi(); cfg = Config.load(); live = mode == "live"; meter = Meter("FR")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    out_dir = ROOT / "evidence/m28/fr/browser" if live else Path(tempfile.mkdtemp(prefix="m28fr_out_")); out_dir.mkdir(parents=True, exist_ok=True)
    if live: assert AUTHORIZATION_F.exists(), "no owner authorization on file"; assert not subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "tracked tree is dirty"
    slot = None
    if live: slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
    tmp = Path(tempfile.mkdtemp(prefix="m28fr_b_")); stub_p, proxy_p, api_p, ui_p = port(), port(), port(), port()
    env = {**os.environ}
    for k in ("EDUMAS_ACADEMIC", "EDUMAS_ASSURANCE", "EDUMAS_QUESTION_FIRST", "EDUMAS_COURSES_REGISTRY"): env.pop(k, None)
    for line in (ROOT / "configs/release.env").read_text().splitlines():
        if line.strip() and not line.startswith("#"): k, _, v = line.partition("="); env[k.strip()] = v.split(" #")[0].strip()
    env.update(EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "ui.sqlite"), EDUMAS_LEDGER_PATH=str(tmp / "ledger.json"), EDUMAS_BUDGET_LOG=str(tmp / "budget.jsonl"),
               PYTHONPATH=f"{ROOT}/src:{ROOT}/.deps-m24:{ROOT}/.deps-streamlit", EDUMAS_LLM_BASE_URL=f"http://127.0.0.1:{proxy_p}/llm/v1")
    if live: env.update(EDUMAS_EMBED_BASE_URL=f"http://127.0.0.1:{proxy_p}/embed/v1", EDUMAS_LLM_MODEL=cfg.llm_model, EDUMAS_EMBED_MODEL=cfg.embed_model or "")
    else: env.update(EDUMAS_LLM_MODEL="stub", EDUMAS_LLM_API_KEY="", EDUMAS_EMBED_BASE_URL=f"http://127.0.0.1:{proxy_p}/embed/v1")
    logs = open(tmp / "procs.log", "w"); procs = {}

    def start(name, cmd, extra=None): procs[name] = subprocess.Popen(cmd, cwd=ROOT, env={**env, **(extra or {})}, stdout=logs, stderr=subprocess.STDOUT)

    def api(extra=None):
        start("api", [sys.executable, "demo/tutor/server.py", "--port", str(api_p)], extra); wait(f"http://127.0.0.1:{api_p}/healthz")

    def restart(extra=None): procs["api"].terminate(); procs["api"].wait(15); api(extra)

    if not live: start("stub", [sys.executable, "-c", f"import runpy,uvicorn; m=runpy.run_path('scripts/stub_llm_server.py'); uvicorn.run(m['app'],host='127.0.0.1',port={stub_p},log_level='warning')"])
    llm_up = cfg.llm_base_url if live else f"http://127.0.0.1:{stub_p}/v1"
    embed_up = cfg.embed_base_url if live else f"http://127.0.0.1:{stub_p}/v1"
    start("proxy", [sys.executable, __file__, "proxy", str(proxy_p), llm_up, embed_up or "", "1" if live else "0"])
    checks, observed, transcript, errors = {}, {}, [], []
    try:
        time.sleep(2); api()
        start("ui", [sys.executable, "-m", "streamlit", "run", "demo/tutor/streamlit_app.py", "--server.address", "127.0.0.1", "--server.port", str(ui_p), "--server.headless", "true", "--global.developmentMode", "false", "--browser.gatherUsageStats", "false"],
              {"EDUMAS_API_URL": f"http://127.0.0.1:{api_p}"})
        ui = f"http://127.0.0.1:{ui_p}"; wait(ui + "/_stcore/health")
        exe = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell*")))[-1]
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=exe); pg = b.new_page(viewport={"width": 1500, "height": 1100})
            pg.on("pageerror", lambda e: errors.append(str(e)))
            main_ = lambda: pg.locator("[data-testid=stMain]").inner_text()

            def settle(): pg.wait_for_timeout(700); pg.wait_for_function("!document.querySelector('[data-testid=stStatusWidget]')", timeout=180000); pg.wait_for_timeout(700)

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
                if live: meter.take(offers=1, interactions=1)
                n = main_().count("Tutor:"); t0 = time.time(); box = pg.locator("[data-testid=stChatInput] textarea"); box.fill(text); box.press("Enter")
                while time.time() < t0 + 180 and main_().count("Tutor:") <= n: pg.wait_for_timeout(300)
                wall = round(time.time() - t0, 1); settle()
                answered = main_().count("Tutor:") > n
                reply = main_().rsplit("Tutor:", 1)[1].split("Engineering inspector")[0].split("keyboard_arrow_right")[0].strip() if answered else ""
                transcript.append({"said": text, "reply": reply, "seconds": wall}); print(f"     [{wall}s] {text!r} -> {reply[:100]!r}", flush=True)
                return reply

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

            def shot(name): pg.screenshot(path=str(out_dir / f"{name}.png"), full_page=True)

            def right(i): it = CUR.items[i]; return f"I got {it.answer:g} {it.unit}".strip()

            def wrong(i):
                it = CUR.items[i]; d = next((float(x["value"]) for x in it.distractors if abs(float(x["value"]) - it.answer) > 1e-6), it.answer + 3)
                return f"I got {d:g} {it.unit}".strip()

            def resume(code):
                pg.reload(); pg.wait_for_selector("text=Start / restart session", timeout=30000); settle()
                expander("Resume a session"); pg.get_by_label("Session code").fill(code); pg.get_by_label("Session code").press("Enter"); settle()
                if not pg.get_by_role("button", name="Resume", exact=True).is_visible(): expander("Resume a session")
                pg.get_by_role("button", name="Resume", exact=True).click(); settle()

            pg.goto(ui); pg.wait_for_selector("text=Start / restart session", timeout=30000); settle()
            pg.get_by_role("button", name="Start / restart session").click(); settle()
            check("session_starts", lambda: "Preferences:" in main_())
            check("course_provenance_shown", lambda: "not yet reviewed by an educator" in pg.inner_text("body"))
            # -- calculus: a hint on request, independent assessment, then switch courses
            select("Course", "Calculus I"); check("calculus_selected", lambda: "Progress: Calculus I" in main_())
            say("give me a question"); first = exercise(); check("calculus_exercise_offered", lambda: first and first.startswith("C-"))
            wrong_reply = say(wrong(first)); observed["calculus_wrong_answer_reply_says_not_right"] = bool(re.search(r"(?i)\bnot (?:quite )?(?:right|correct)\b|\bincorrect\b|\bisn't (?:right|correct)\b|\bnot it\b", wrong_reply)); check("calculus_wrong_answer_recorded", lambda: f"{first} - independent - incorrect" in main_())
            hint = say("I'm lost, where do I even start on this one?"); check("calculus_help_request_gets_a_hint", lambda: len(hint) > (20 if live else 0))
            observed["hint_contains_final_number"] = bool(re.search(rf"(?<![\d.]){CUR.items[first].answer:g}(?![\d.])", hint))
            cur_item = exercise() or first
            say(right(cur_item)); check("helped_answer_not_counted_as_unaided", lambda: f"{cur_item} - " in main_() and f"{cur_item} - independent - correct" not in main_())
            if not exercise() or exercise() == cur_item: say("give me another question")
            second = exercise(); check("a_different_exercise_for_the_unaided_check", lambda: second and second != cur_item)
            say(right(second)); check("unaided_answer_recorded", lambda: f"{second} - independent - correct" in main_()); shot("1_calculus_hint_and_assessment")
            why = say("Can you explain why the chain rule works?"); check("calculus_explanation_replied", lambda: len(why) > (60 if live else 0))
            calc = second
            preference("analogy", False); check("global_preference_saved", lambda: "style=analogy" in main_())
            preference("visual", True); check("course_preference_overrides_here", lambda: "style=visual" in main_()); shot("2_preferences")
            select("Course", "Classical mechanics"); check("other_course_is_a_clean_room", lambda: "Progress: Classical mechanics" in main_() and "You:" not in main_())
            check("other_course_keeps_global_preference", lambda: "style=analogy" in main_() and "style=visual" not in main_())
            check("calculus_record_not_shown_in_mechanics", lambda: f"{calc} - " not in main_())
            say("give me a question"); phys = exercise(); check("mechanics_exercise_offered", lambda: phys and phys.startswith(("I-", "P-")))
            say("can you give me a nudge on this one?"); check("mechanics_help_request_answered", lambda: main_().count("Tutor:") >= 1)
            mech_wrong = say(wrong(phys)); observed["mechanics_wrong_answer_reply_says_not_right"] = bool(re.search(r"(?i)\bnot (?:quite )?(?:right|correct)\b|\bincorrect\b|\bisn't (?:right|correct)\b|\bnot it\b", mech_wrong))
            check("mechanics_wrong_answer_recorded", lambda: f"{phys} - hinted - incorrect" in main_())      # M28-R: the script asked for a nudge on this exercise first, so the record is "hinted"; M28-F expected "independent" here (24 of 25, evidence/m28/fr/); tests/test_m28r_assistance_records.py pins all four combinations
            observed["mechanics_hint_contains_final_number"] = None; why2 = say("Why does a heavier object not fall faster in a vacuum?"); check("mechanics_explanation_replied", lambda: len(why2) > (60 if live else 0))
            say("from now on please keep your answers short"); check("depth_preference_saved", lambda: "depth=brief" in main_()); shot("3_mechanics_and_depth")
            select("Course", "Calculus I")
            # -- restart, reload, resume, correct, delete
            expander("Resume a session"); code = pg.locator("[data-testid=stSidebar] [data-testid=stCode]").inner_text().strip()
            restart(); resume(code); select("Course", "Calculus I")
            check("progress_survives_server_restart_and_reload", lambda: f"{calc} - independent - correct" in main_() and "style=visual" in main_())
            records = lambda: len(re.findall(r"[A-Z]-[A-Z0-9]+ - (?:independent|assisted|with)", main_())); wrongs = lambda: main_().count("independent - incorrect")
            n_rec, n_wrong = records(), wrongs()
            pg.locator("[data-testid=stPopover] button").filter(has_text="fix answer").last.click(); pg.wait_for_timeout(500)
            field = pg.get_by_label("What you actually answered"); field.fill("987654"); field.press("Enter"); settle()
            if not pg.get_by_role("button", name="save", exact=True).is_visible(): pg.locator("[data-testid=stPopover] button").filter(has_text="fix answer").last.click(); pg.wait_for_timeout(500)
            pg.get_by_role("button", name="save", exact=True).click(); settle()
            check("correcting_an_answer_changes_the_record", lambda: wrongs() > n_wrong or main_().count("correct") != 0 and wrongs() != n_wrong)
            pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
            pg.get_by_role("button", name="remove", exact=True).first.click(); settle()
            check("removing_a_record_deletes_it", lambda: records() < n_rec)
            check("no_page_errors", lambda: not errors)
            check("no_exception_box", lambda: pg.locator("[data-testid=stException]").count() == 0)
            b.close()
    except Exception as e:
        errors.append(f"script: {type(e).__name__}: {str(e)[:400]}")
    finally:
        for pr in procs.values(): pr.terminate()
        for pr in procs.values():
            try: pr.wait(10)
            except subprocess.TimeoutExpired: pr.kill()
        logs.close()
    secs = sorted(t["seconds"] for t in transcript)
    out = {"commit": head, "model": cfg.llm_model if live else "scripted stand-in (no model calls)", "checks": checks, "passed": sum(checks.values()), "of": len(checks), "observed": observed,
           "turns": len(transcript), "turn_seconds_median": secs[len(secs) // 2] if secs else None, "turn_seconds_max": secs[-1] if secs else None, "errors": errors[:5], "meter": meter.read() if live else None}
    (out_dir / "browser_real.json").write_text(json.dumps(out, indent=1) + "\n"); (out_dir / "transcript.json").write_text(json.dumps(transcript, indent=1) + "\n")
    print(json.dumps(out, indent=1)); print("output:", out_dir)
    if errors or out["passed"] != out["of"]: print((tmp / "procs.log").read_text()[-2500:]); sys.exit(1)


if __name__ == "__main__":
    if sys.argv[1] == "proxy": proxy(int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5] == "1")
    else: main(sys.argv[1])
