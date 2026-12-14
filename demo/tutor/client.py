"""HTTP client for the tutor server, with the same method names the Streamlit app uses in-process. The token stays in the caller's session state; no learner id is ever sent."""
from __future__ import annotations
import httpx


class ApiError(Exception):
    pass


class ApiClient:
    def __init__(self, base_url: str, http: httpx.Client | None = None, timeout: float = 150.0):
        self.http = http or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)

    def _call(self, method: str, path: str, token: str | None = None, body: dict | None = None) -> dict:
        try:
            r = self.http.request(method, path, json=body, headers={"X-Demo-Token": token} if token else {})
        except httpx.HTTPError as e:
            raise ApiError(f"cannot reach the tutor server ({type(e).__name__})") from e
        if r.status_code == 401: raise ApiError("this session is no longer known to the server; start a new session")
        if r.status_code >= 400:
            try: detail = r.json().get("detail")
            except ValueError: detail = None
            raise ApiError(f"the tutor server returned {r.status_code}" + (f": {detail}" if detail else ""))
        return r.json()

    def new_session(self, body: dict) -> dict: return self._call("POST", "/api/session/new", body=body)
    def turn(self, body: dict, x_demo_token: str) -> dict: return self._call("POST", "/api/turn", x_demo_token, body)
    def courses(self) -> dict: return self._call("GET", "/api/courses")
    def profile(self, x_demo_token: str, course: str | None = None) -> dict: return self._call("GET", "/api/profile" + (f"?course={course}" if course else ""), x_demo_token)
    def explain(self, run_id: str, x_demo_token: str) -> dict: return self._call("GET", f"/api/explain/{run_id}", x_demo_token)
    def preference(self, body: dict, x_demo_token: str) -> dict: return self._call("PUT", "/api/preference", x_demo_token, body)
    def remove(self, obs_id: str, x_demo_token: str) -> dict: return self._call("DELETE", f"/api/observation/{obs_id}", x_demo_token)
    def correct(self, obs_id: str, body: dict, x_demo_token: str) -> dict: return self._call("POST", f"/api/correct/{obs_id}", x_demo_token, body)
