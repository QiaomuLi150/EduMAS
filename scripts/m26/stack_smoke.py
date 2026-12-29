"""End-to-end check of a running demo stack (deploy/compose.yml, scripted stub model): HTTP API, then a real browser on the Streamlit app.
usage: PYTHONPATH=src:.deps-m24 python scripts/m26/stack_smoke.py [api_url] [ui_url]   (browser part is skipped if playwright is absent)"""
import glob, json, os, sys, time
from pathlib import Path
import httpx
ROOT = Path(__file__).resolve().parents[2]
API = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:18765"
UI = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:18501"
checks, notes = {}, {}

c = httpx.Client(base_url=API, timeout=60)
checks["alive"] = c.get("/healthz").status_code == 200
r = c.get("/readyz"); checks["ready"] = r.status_code == 200; notes["readyz"] = r.json()
tok = c.post("/api/session/new", json={"seed": "struggling_fbd"}).json()["token"]; h = {"X-Demo-Token": tok}
r = c.post("/api/turn", json={"message": "Please give me a hint, not the answer."}, headers=h); body = r.json() if r.status_code == 200 else {}
checks["turn_completes"] = r.status_code == 200 and bool(body.get("reply")); notes["turn"] = {k: body.get(k) for k in ("status", "reply")} or r.text[:300]
checks["profile"] = c.get("/api/profile", headers=h).status_code == 200
checks["forged_token_rejected"] = c.get("/api/profile", headers={"X-Demo-Token": "forged"}).status_code == 401
checks["console_page"] = "Tutor console" in c.get("/").text and c.get("/static/app.js").status_code == 200 and c.get("/static/app.css").status_code == 200
checks["console_meta"] = c.get("/api/meta").status_code == 200

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    notes["browser"] = "skipped: playwright not installed"
else:
    exe = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell*")))[-1]
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe); pg = b.new_page(viewport={"width": 1400, "height": 1000}); errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(UI); pg.wait_for_selector("text=Start / restart session", timeout=30000)
        checks["ui_loads"] = True
        pg.click("text=Start / restart session"); pg.wait_for_selector("text=Change a preference", timeout=30000)
        checks["ui_session_and_profile"] = True
        box = pg.locator("[data-testid=stChatInput] textarea"); box.fill("Please give me a hint, not the answer."); box.press("Enter")
        pg.wait_for_selector("text=Tutor:", timeout=60000); pg.wait_for_timeout(1500)
        checks["ui_turn_shows_reply"] = True
        checks["ui_no_error_box"] = "That did not work" not in pg.inner_text("body") and pg.locator("[data-testid=stException]").count() == 0
        checks["ui_no_page_errors"] = not errors
        if os.environ.get("SMOKE_SCREENSHOT"): pg.screenshot(path=os.environ["SMOKE_SCREENSHOT"], full_page=True)
        b.close()

out = {"checks": checks, "passed": sum(checks.values()), "of": len(checks), "model": os.environ.get("SMOKE_MODEL", "scripted stub (not a model)"), "notes": notes}
print(json.dumps(out, indent=1))
sys.exit(0 if all(checks.values()) else 1)
