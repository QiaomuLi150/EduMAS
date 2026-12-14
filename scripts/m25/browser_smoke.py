"""Real-browser smoke of the FastAPI tutoring demo against a throwaway SQLite database. Sends no chat turn, so no model call is made.
usage: PYTHONPATH=src:.deps-m24 python scripts/m25/browser_smoke.py"""
import glob, json, os, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
from playwright.sync_api import sync_playwright

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def status(url, method="GET", headers=None, body=None):
    req = urllib.request.Request(url, method=method, headers={"Content-Type": "application/json", **(headers or {})}, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

def main():
    port = free_port(); base = f"http://127.0.0.1:{port}"; tmp = tempfile.mkdtemp(prefix="m25smoke_")
    env = {**os.environ, "EDUMAS_SQLITE_PATH": f"{tmp}/smoke.sqlite", "EDUMAS_STATE_BACKEND": "sqlite", "PYTHONPATH": f"{ROOT}/src:{ROOT}/.deps-m24"}
    srv = subprocess.Popen([sys.executable, str(ROOT / "demo/tutor/server.py"), "--port", str(port)], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    checks = {}
    try:
        for _ in range(100):
            try:
                if status(base + "/")[0] == 200: break
            except OSError: time.sleep(0.2)
        exe = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell*")))[-1]
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=exe); pg = b.new_page(); errors, tokens = [], []
            pg.on("pageerror", lambda e: errors.append(str(e))); pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.on("response", lambda r: r.url.endswith("/api/session/new") and tokens.append(r.status))
            pg.goto(base + "/"); checks["page_loads"] = "Start" in pg.content()
            sel = pg.query_selector("select"); 
            if sel:
                opts = [o.get_attribute("value") or o.inner_text() for o in pg.query_selector_all("select option")]
            before = pg.inner_text("body"); pg.click("text=Start / restart session"); pg.wait_for_timeout(1500); pg.click("text=refresh"); pg.wait_for_timeout(1000); after = pg.inner_text("body")
            checks["session_starts"] = tokens[-1:] == [200]; checks["profile_panel_updates"] = after != before; checks["no_page_or_console_errors"] = not errors
            b.close()
        code, body = status(base + "/api/session/new", "POST", body={"seed": "fresh"}); tok = json.loads(body)["token"]
        checks["api_profile_with_token"] = status(base + "/api/profile", headers={"X-Demo-Token": tok})[0] == 200
        checks["forged_token_rejected"] = status(base + "/api/profile", headers={"X-Demo-Token": "forged"})[0] == 401
        checks["missing_token_rejected"] = status(base + "/api/profile")[0] == 401
        checks["unknown_profile_rejected"] = status(base + "/api/session/new", "POST", body={"seed": "nope"})[0] == 422
        checks["preference_correction"] = status(base + "/api/preference", "PUT", {"X-Demo-Token": tok}, {"key": "pref.style", "value": "analogy"})[0] == 200
        checks["bad_preference_rejected"] = status(base + "/api/preference", "PUT", {"X-Demo-Token": tok}, {"key": "pref.style", "value": "nonsense"})[0] == 422
    finally:
        srv.terminate()
        try: log = srv.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired: srv.kill(); log = ""
    out = {"commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "checks": checks, "passed": sum(checks.values()), "of": len(checks)}
    d = ROOT / "evidence/m25/app"; d.mkdir(parents=True, exist_ok=True); (d / "browser_smoke.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    if out["passed"] != out["of"]: print(log[-1500:]); sys.exit(1)

if __name__ == "__main__": main()
