"""Drive the tutor console in a real browser and save screenshots: the console's browser test, and how the README screenshots are made.
Starts its own tutor server (SQLite in a temporary directory) and the scripted stand-in (scripts/ui/standin_tutor.py): no GPU, no model.
The stand-in's wording is canned; the plans, learner records, checks and traces in the screenshots come from the real application.
With --model-url URL --model NAME the stand-in is not started: the tutor server talks to that OpenAI-compatible endpoint (a real model). The checks the application itself must pass stay failures;
checks that depend on the stand-in's wording or on a fixed teaching move become "notes" (printed, never failing), because a real model can choose differently. Screenshots then default to docs/assets/console/real.
usage: PYTHONPATH=src python scripts/ui/console_tour.py [--out docs/assets/console] [--no-shots] [--model-url http://HOST:PORT/v1 --model NAME]     (needs: pip install playwright && playwright install chromium; or set EDUMAS_TOUR_CHROMIUM to an existing Chromium/headless-shell binary)"""
import argparse, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
TOUR = ["Give me a question", "I got 192", "I'm lost, where do I even start on this one?", "I got 48", "From now on please keep your answers short"]


def free_port() -> int:
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def wait(url: str, timeout: float = 60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if httpx.get(url, timeout=2).status_code < 500: return
        except httpx.HTTPError: pass
        time.sleep(.3)
    raise SystemExit(f"timed out waiting for {url}")


def save(png: bytes, path: Path):
    """Write a screenshot; with Pillow installed, as a 256-colour PNG (about a third of the size, no visible loss on a UI)."""
    try:
        import io
        from PIL import Image
    except ImportError:
        path.write_bytes(png); return
    Image.open(io.BytesIO(png)).convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(path, optimize=True)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(ROOT / "docs" / "assets" / "console")); ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--model-url", help="OpenAI-compatible base URL of a real model (skips the stand-in)"); ap.add_argument("--model", help="model name served at --model-url")
    a = ap.parse_args(); real = bool(a.model_url)
    if real and not a.model: ap.error("--model-url needs --model")
    if a.model and not real: ap.error("--model needs --model-url")
    out = Path(a.out if a.out != str(ROOT / "docs" / "assets" / "console") or not real else ROOT / "docs" / "assets" / "console" / "real"); out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="edumas-tour-")); model_port, api_port = free_port(), free_port()
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    for line in (ROOT / "configs" / "release.env").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line: k, v = line.split("=", 1); env.setdefault(k.strip(), v.strip())
    env.update(EDUMAS_LLM_BASE_URL=a.model_url if real else f"http://127.0.0.1:{model_port}/v1", EDUMAS_LLM_MODEL=a.model if real else "stub", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "tour.sqlite"),
               EDUMAS_LEDGER_PATH=str(tmp / "ledger.json"), EDUMAS_BUDGET_LOG=str(tmp / "budget.jsonl"))
    procs = [] if real else [subprocess.Popen([sys.executable, str(ROOT / "scripts" / "ui" / "standin_tutor.py"), str(model_port)], env=env)]
    procs.append(subprocess.Popen([sys.executable, str(ROOT / "demo" / "tutor" / "server.py"), "--port", str(api_port)], env=env))
    checks, notes, errors = {}, {}, []
    try:
        wait(a.model_url.rstrip("/") + "/models" if real else f"http://127.0.0.1:{model_port}/v1/models"); wait(f"http://127.0.0.1:{api_port}/healthz")
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=os.environ.get("EDUMAS_TOUR_CHROMIUM") or None); pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme="light")
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            shot = lambda name: None if a.no_shots else save(pg.screenshot(), out / name)
            try: tour(pg, api_port, shot, checks, notes, real)
            except Exception:
                pg.screenshot(path=str(out / "failure.png")); raise
            b.close()
        checks["no_page_errors"] = not errors
    finally:
        for pr in procs: pr.terminate()
    print(json.dumps({"mode": "real model" if real else "stand-in", "model": a.model if real else "stub", "checks": checks, "notes": notes, "errors": errors[:5], "screenshots": None if a.no_shots else str(out)}, indent=1))
    sys.exit(0 if checks and all(checks.values()) else 1)


def tour(pg, api_port, shot, checks, notes=None, real=False):
    """The scripted visit: five messages, then the decision, a removal from the learner record, the trace and the dark theme.
    With real=True (a real model) checks that depend on the stand-in's wording or a fixed teaching move go to `notes` instead of `checks`."""
    notes = {} if notes is None else notes
    soft = (lambda k, v: notes.__setitem__(k, v)) if real else (lambda k, v: checks.__setitem__(k, v))
    pg.goto(f"http://127.0.0.1:{api_port}/"); pg.wait_for_selector("text=Talk to the tutor in plain words")
    pg.wait_for_selector("#env-db.ok"); checks["loads_and_ready"] = True
    if real:
        pg.wait_for_selector("#env-model-server.ok"); checks["model_server_ready"] = True
        checks["real_model_shown_not_stand_in"] = not pg.is_visible("#standin-banner") and pg.inner_text("#env-model").strip().startswith("Model: ")
    else: checks["stand_in_labelled"] = pg.is_visible("#standin-banner")
    pg.click("#courses >> text=Calculus I"); pg.click("#start"); pg.wait_for_selector("#code-row:not([hidden])", state="attached")
    for i, msg in enumerate(TOUR, 1):
        pg.fill("#msg", msg); pg.press("#msg", "Enter")
        pg.wait_for_function("n => document.querySelectorAll('.msg.tutor:not(.typing)').length >= n", arg=i, timeout=420000 if real else 60000)
        pg.wait_for_selector(".msg.typing", state="detached")
    pg.wait_for_selector("#toast", state="hidden", timeout=10000)
    checks["five_replies"] = pg.locator(".msg.tutor").count() == 5
    soft("exercise_pinned", pg.is_visible("#exercise"))
    checks["record_shows_concept"] = pg.locator("#panel-record .concept").count() >= 1
    if real:   # the record refreshes after the reply; give it a moment before reading it
        try: pg.wait_for_function("() => document.querySelector('#panel-record').innerText.includes('all courses')", timeout=8000)
        except Exception: pass
    soft("preference_recorded", "all courses" in pg.inner_text("#panel-record"))
    shot("01_conversation_and_record.png")

    pick = 1
    if real:   # the removal check needs a decision that read recorded evidence; take the first of replies 2-5 that did (the model may plan differently from the scripted tour)
        for i in range(1, 5):
            pg.locator(".msg.tutor .bubble").nth(i).click(); pg.wait_for_selector("#panel-decision .action-title")
            if pg.locator("#panel-decision li", has_text="still recorded").count(): pick = i; break
        else: pick = 1
    pg.locator(".msg.tutor .bubble").nth(pick).click(); pg.wait_for_selector("#panel-decision .action-title")
    if real: pg.locator(".msg.tutor .bubble").nth(pick).evaluate("e => e.scrollIntoView({block: 'center'})"); pg.wait_for_timeout(300)   # a real model's reply is longer: keep the selected reply clear of the pinned exercise card
    dtext = pg.inner_text("#panel-decision"); notes["decision_shown_for_reply"] = pick + 1
    checks["decision_shown"] = bool(pg.inner_text("#panel-decision .action-title").strip())
    if real:
        notes["teaching_move"] = pg.inner_text("#panel-decision .action-title").strip()
        notes["decision_consistent"] = pg.is_visible("#panel-decision .callout.ok")
    else:
        checks["decision_explained"] = "Socratic question" in dtext and "I got 192" in dtext
        checks["decision_consistent"] = pg.is_visible("#panel-decision .callout.ok")      # newer answers were added, but the evidence it read is unchanged
    shot("02_decision.png")

    read = [" ".join(t.split()) for t in pg.locator("#panel-decision li", has_text="still recorded").all_inner_texts()]
    pg.click(".tab[data-tab=record]"); rows = pg.locator("#panel-record .ev"); target = rows.first
    if real:   # remove an observation the selected decision actually read (matched on item, help shown and outcome)
        target = None
        for i in range(rows.count()):
            tags = [" ".join(x.split()) for x in rows.nth(i).locator(".tag").all_inner_texts()]
            if len(tags) >= 3 and any(r.startswith(f"{tags[0]} {tags[1]} \u00b7 {tags[2]}") for r in read): target = rows.nth(i); break
        if target is None: notes["removal_check"] = "not applicable: the selected decision's evidence could not be matched to a record row"
    if target is not None:
        target.locator("text=Remove").click()
        pg.wait_for_selector("#toast:not([hidden])"); pg.wait_for_timeout(300)
        pg.click(".tab[data-tab=decision]"); pg.wait_for_selector("#panel-decision .callout.warn")
        checks["removal_marks_decision_stale"] = "has changed since this decision" in pg.inner_text("#panel-decision")
        pg.wait_for_selector("#toast", state="hidden", timeout=10000)
    else: pg.click(".tab[data-tab=decision]")
    shot("03_record_changed.png")

    pg.click(".tab[data-tab=trace]"); pg.wait_for_selector("#panel-trace pre.json")
    checks["trace_shown"] = "calls" in pg.inner_text("#panel-trace").lower()
    shot("04_trace.png")

    pg.set_viewport_size({"width": 1440, "height": 900}); pg.emulate_media(color_scheme="dark"); pg.click(".tab[data-tab=record]"); pg.wait_for_timeout(300)
    shot("05_dark.png")


if __name__ == "__main__":
    main()
