"""Drive the tutor console in a real browser and save screenshots: the console's browser test, and how the README screenshots are made.
Starts its own tutor server (SQLite in a temporary directory) and the scripted stand-in (scripts/ui/standin_tutor.py): no GPU, no model.
The stand-in's wording is canned; the plans, learner records, checks and traces in the screenshots come from the real application.
usage: PYTHONPATH=src python scripts/ui/console_tour.py [--out docs/assets/console] [--no-shots]     (needs: pip install playwright && playwright install chromium)"""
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
    a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="edumas-tour-")); model_port, api_port = free_port(), free_port()
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    for line in (ROOT / "configs" / "release.env").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line: k, v = line.split("=", 1); env.setdefault(k.strip(), v.strip())
    env.update(EDUMAS_LLM_BASE_URL=f"http://127.0.0.1:{model_port}/v1", EDUMAS_LLM_MODEL="stub", EDUMAS_STATE_BACKEND="sqlite", EDUMAS_SQLITE_PATH=str(tmp / "tour.sqlite"),
               EDUMAS_LEDGER_PATH=str(tmp / "ledger.json"), EDUMAS_BUDGET_LOG=str(tmp / "budget.jsonl"))
    procs = [subprocess.Popen([sys.executable, str(ROOT / "scripts" / "ui" / "standin_tutor.py"), str(model_port)], env=env),
             subprocess.Popen([sys.executable, str(ROOT / "demo" / "tutor" / "server.py"), "--port", str(api_port)], env=env)]
    checks, errors = {}, []
    try:
        wait(f"http://127.0.0.1:{model_port}/v1/models"); wait(f"http://127.0.0.1:{api_port}/healthz")
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme="light")
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            shot = lambda name: None if a.no_shots else save(pg.screenshot(), out / name)
            try: tour(pg, api_port, shot, checks)
            except Exception:
                pg.screenshot(path=str(out / "failure.png")); raise
            b.close()
        checks["no_page_errors"] = not errors
    finally:
        for pr in procs: pr.terminate()
    print(json.dumps({"checks": checks, "errors": errors[:5], "screenshots": None if a.no_shots else str(out)}, indent=1))
    sys.exit(0 if checks and all(checks.values()) else 1)


def tour(pg, api_port, shot, checks):
    """The scripted visit: five messages, then the decision, a removal from the learner record, the trace and the dark theme."""
    pg.goto(f"http://127.0.0.1:{api_port}/"); pg.wait_for_selector("text=Talk to the tutor in plain words")
    pg.wait_for_selector("#env-db.ok"); checks["loads_and_ready"] = True
    checks["stand_in_labelled"] = pg.is_visible("#standin-banner")
    pg.click("#courses >> text=Calculus I"); pg.click("#start"); pg.wait_for_selector("#code-row:not([hidden])", state="attached")
    for i, msg in enumerate(TOUR, 1):
        pg.fill("#msg", msg); pg.press("#msg", "Enter")
        pg.wait_for_function("n => document.querySelectorAll('.msg.tutor:not(.typing)').length >= n", arg=i, timeout=60000)
        pg.wait_for_selector(".msg.typing", state="detached")
    pg.wait_for_selector("#toast", state="hidden", timeout=10000)
    checks["five_replies"] = pg.locator(".msg.tutor").count() == 5
    checks["exercise_pinned"] = pg.is_visible("#exercise")
    checks["record_shows_concept"] = pg.locator("#panel-record .concept").count() >= 1
    checks["preference_recorded"] = "all courses" in pg.inner_text("#panel-record")
    shot("01_conversation_and_record.png")

    pg.locator(".msg.tutor .bubble").nth(1).click(); pg.wait_for_selector("#panel-decision .action-title")
    checks["decision_explained"] = "Socratic question" in pg.inner_text("#panel-decision") and "I got 192" in pg.inner_text("#panel-decision")
    checks["decision_consistent"] = pg.is_visible("#panel-decision .callout.ok")      # newer answers were added, but the evidence it read is unchanged
    shot("02_decision.png")

    pg.click(".tab[data-tab=record]"); pg.locator("#panel-record .ev").first.locator("text=Remove").click()
    pg.wait_for_selector("#toast:not([hidden])"); pg.wait_for_timeout(300)
    pg.click(".tab[data-tab=decision]"); pg.wait_for_selector("#panel-decision .callout.warn")
    checks["removal_marks_decision_stale"] = "has changed since this decision" in pg.inner_text("#panel-decision")
    pg.wait_for_selector("#toast", state="hidden", timeout=10000)
    shot("03_record_changed.png")

    pg.click(".tab[data-tab=trace]"); pg.wait_for_selector("#panel-trace pre.json")
    checks["trace_shown"] = "calls" in pg.inner_text("#panel-trace").lower()
    shot("04_trace.png")

    pg.set_viewport_size({"width": 1440, "height": 900}); pg.emulate_media(color_scheme="dark"); pg.click(".tab[data-tab=record]"); pg.wait_for_timeout(300)
    shot("05_dark.png")


if __name__ == "__main__":
    main()
