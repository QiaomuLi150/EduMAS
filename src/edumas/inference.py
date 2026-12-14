"""Shared local chat/embedding clients with a single attempt ledger and atomic reservations."""
from __future__ import annotations
import re
import asyncio, json, time
from dataclasses import dataclass, field
from pathlib import Path
import httpx
from .config import Config


class BudgetExceeded(Exception):
    pass


class CapDenied(BudgetExceeded):
    """M18-B: a deterministic pre-dispatch hard-cap refusal by an admission relay (typed 429 body). Not service pressure: never retried, no cooldown,
    settled at zero charge, and recorded as denied-before-upstream (receipts separate denied requests from upstream starts)."""
    pass


RELAY_CAP_CODE = "edumas_relay_cap_denied"     # reserved; emitted only by the admission relay for its own pre-dispatch cap denials


def _cap_denial(r) -> str | None:
    """Typed local-cap denial: HTTP 429 with a JSON body {"error": "<reason naming a ceiling/cap/budget/commitment>"}. Anything else is service pressure."""
    if r.status_code != 429: return None
    try: e = r.json().get("error")
    except Exception: return None
    # M4.6: ONLY the reserved relay code, matched exactly. The relay rewrites this code in forwarded upstream bodies (-> "upstream_error"), so an upstream 429
    # ("capacity_exhausted", "GPU memory budget exhausted", ...) is always service pressure. Detail is in "relay_reason".
    if e != RELAY_CAP_CODE: return None
    try: why = r.json().get("relay_reason")
    except Exception: why = None
    return f"{RELAY_CAP_CODE}: {why}" if why else RELAY_CAP_CODE

class Deadline(Exception):
    pass


@dataclass
class Ledger:
    """Shared atomic reservation ledger (file-locked, multi-process safe). Reserve est(prompt)+max_completion before dispatch;
    reconcile with provider usage; failures/timeouts/unknown usage keep the pessimistic reservation (charged, flagged)."""
    path: Path
    max_attempts: int
    max_tokens: int
    log_path: Path | None = None
    consecutive_fail: int = 0
    cooldown_until: float = 0.0
    attempts: int = 0
    tokens: int = 0
    unknown_usage: int = 0
    timeouts: int = 0

    def _txn(self, fn):
        import fcntl
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(self.path) + ".lock", "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            st = {"attempts": 0, "tokens": 0, "unknown_usage": 0, "timeouts": 0}
            if self.path.exists():
                try:
                    st.update(json.loads(self.path.read_text()))
                except Exception:
                    pass
            out = fn(st)
            tmp = self.path.with_suffix(".tmp"); tmp.write_text(json.dumps(st)); tmp.replace(self.path)
            self.attempts, self.tokens = st["attempts"], st["tokens"]
            self.unknown_usage, self.timeouts = st["unknown_usage"], st["timeouts"]
            return out

    def __post_init__(self):
        self._txn(lambda st: None)

    def _log(self, rec):
        if self.log_path:
            with self.log_path.open("a") as f:
                f.write(json.dumps(rec) + "\n"); f.flush()

    def reserve(self, est_total: int) -> int:
        def f(st):
            if st["attempts"] + 1 > self.max_attempts:
                raise BudgetExceeded("global attempt budget exhausted")
            if st["tokens"] + est_total > self.max_tokens:
                raise BudgetExceeded("global token budget exhausted (reservation)")
            st["attempts"] += 1; st["tokens"] += est_total
            return est_total
        r = self._txn(f)
        self._log({"ev": "reserve", "ts": time.time(), "est_total": est_total, "attempts": self.attempts, "tokens": self.tokens})
        return r

    def reconcile(self, reserved: int, usage: dict | None, rec: dict):
        def f(st):
            if usage and usage.get("total_tokens") is not None:
                st["tokens"] += int(usage["total_tokens"]) - reserved
            else:
                st["unknown_usage"] += 1   # keep pessimistic reservation
            if rec.get("error") == "timeout":
                st["timeouts"] += 1
        self._txn(f)
        self._log({"ev": "reconcile", "ts": time.time(), "reserved": reserved, "usage": usage, "attempts": self.attempts,
                   "tokens": self.tokens, **{k: v for k, v in rec.items() if k in ("tag", "error", "latency", "finish")}})

    record = None


import contextvars
TURN_ACCOUNT: "contextvars.ContextVar" = contextvars.ContextVar("edumas_turn_account", default=None)   # M13-A: set by the serving layer around one admitted turn


class TurnAccount:
    """Per-admitted-turn resource account (candidate-bound ticket). Every RequestBudget created inside the turn registers here, inherits its caps, and reports EVERY dispatch (generation and encoder)
    to `on_dispatch` BEFORE the request leaves; `on_result` receives the provider-reported usage. A raising `on_dispatch` aborts the dispatch (fail closed)."""
    def __init__(self, max_calls=None, max_tokens=None, on_dispatch=None, max_embeddings=None, on_result=None):
        self.max_calls, self.max_tokens, self.on_dispatch, self.on_result, self.budgets, self.dispatched = max_calls, max_tokens, on_dispatch, on_result, [], False
        self.max_embeddings, self.embeddings_used = max_embeddings, 0       # encoder requests admitted (and charged) BEFORE dispatch; retries are separate requests
        self.resv_id = None; self.campaign_id = None                        # set by the serving layer for receipts

    on_check = None
    def check(self):
        if self.on_check: self.on_check()
    def attempts(self): return sum(len(b.attempt_log) for b in self.budgets)
    def tokens_committed(self): return sum(b.tokens_committed for b in self.budgets)
    def dispatch(self, att):
        if self.on_dispatch: self.on_dispatch(att)      # durable pre-dispatch record (may raise => request not sent)
        self.dispatched = True
    def result(self, att, usage):
        if self.on_result:
            try: self.on_result(att, usage)
            except Exception: pass                      # the pre-dispatch row already carries the pessimistic charge; a lost result update can only OVER-charge


@dataclass
class RequestBudget:
    """Per-request caps: calls, deadline (monotonic), and consumption accounting."""
    max_calls: int = 8
    deadline_s: float = 120.0
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    unknown: int = 0
    started: float = field(default_factory=time.monotonic)
    cancelled: bool = False
    attempt_log: list = field(default_factory=list)   # canonical per-attempt records (unique attempt_id)

    journal: tuple | None = None
    max_tokens: int | None = None        # per-turn token cap (pessimistic estimate until usage is known)
    tokens_committed: int = 0
    account: object = None

    def __post_init__(self):
        acct = TURN_ACCOUNT.get()
        if acct is not None:
            self.account = acct; acct.budgets.append(self)
            if acct.max_calls is not None: self.max_calls = min(self.max_calls, acct.max_calls)
            if acct.max_tokens is not None: self.max_tokens = acct.max_tokens

    def tokens_total_committed(self) -> int:
        return self.account.tokens_committed() if self.account is not None else self.tokens_committed

    def reserve_attempt(self, attempt, request_sha256):
        if self.account is not None: self.account.dispatch(attempt)
        if self.journal:
            durable, lease = self.journal
            durable.reserve_provider(lease, attempt, request_sha256)

    def invocation_started(self, attempt_id):
        if self.journal:
            durable, lease = self.journal
            durable.provider_invoking(lease, attempt_id)

    def response_received(self, attempt_id, provider_id=None, usage=None):
        if self.journal:
            durable, lease = self.journal
            durable.provider_returned(lease, attempt_id, provider_id, usage)

    def outcome_unknown(self, attempt_id):
        if self.journal:
            from .durable import FencedOut
            durable, lease = self.journal
            try:
                durable.provider_unknown(lease, attempt_id)
            except FencedOut:
                # The reaper owns disposition when our lease has ended.
                pass

    def remaining(self) -> float:
        return self.deadline_s - (time.monotonic() - self.started)

    def take_call(self):
        if self.cancelled:
            raise Deadline("request cancelled")
        if self.remaining() <= 0:
            raise Deadline("request deadline exceeded")
        if self.calls >= self.max_calls:
            raise BudgetExceeded("per-request call cap reached")
        self.calls += 1


class LLM:
    def __init__(self, cfg: Config, ledger: Ledger):
        self.cfg, self.ledger = cfg, ledger
        self.sem = asyncio.Semaphore(cfg.limits.max_concurrent_gen)      # shared by chat() and embed(): the combined in-flight bound
        self.input_counter = None; self._tok_client = None
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(110.0, connect=5.0))
        self.headers = {"Authorization": f"Bearer {cfg.llm_api_key}"} if cfg.llm_api_key else {}

    async def _input_bound(self, messages, wire: bytes):
        """Upper bound on prompt tokens BEFORE dispatch. Order: injected counter (tests) > the serving tokenizer endpoint with the chat template (exact) > UTF-8 byte length + template margin
        (any byte-level tokenizer yields <= 1 token per byte), so an unavailable tokenizer can only make admission stricter, never cheaper. EDUMAS_INPUT_BOUND=bytes forces the byte bound."""
        import os as _o
        if _o.environ.get("EDUMAS_INPUT_BOUND") == "fixture" and _o.environ.get("EDUMAS_TEST_HOOKS") == "1":      # offline probes WITHOUT a tokenizer endpoint: characters/3 stand in for an exact count (test hook only)
            return sum(len(m["content"]) for m in messages) // 3 + 16, "tokenizer"
        if self.input_counter is not None:
            n = self.input_counter(messages); return int(n), "tokenizer"
        if _o.environ.get("EDUMAS_INPUT_BOUND", "tokenizer") != "bytes" and self.cfg.llm_base_url:
            try:
                base = self.cfg.llm_base_url.rstrip("/"); root = base[:-3] if base.endswith("/v1") else base
                if self._tok_client is None: self._tok_client = httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0), trust_env=False)
                r = await self._tok_client.post(root + "/tokenize", json={"model": self.cfg.llm_model, "messages": messages, "add_generation_prompt": True})
                n = int(r.json()["count"])
                if n > 0: return n, "tokenizer"
            except Exception: pass
        if _o.environ.get("EDUMAS_REQUIRE_EXACT_TOKENS", "1" if _o.environ.get("EDUMAS_REQUIRE_BUDGET") == "1" else "0") == "1":
            raise BudgetExceeded("exact token count required but the tokenizer is unavailable")      # campaign mode fails closed on a tokenizer outage: nothing reserved, recorded or sent
        return len(wire) + 64, "bytes"

    async def chat(self, messages: list[dict], budget: RequestBudget, max_tokens: int | None = None,
                   temperature: float = 0.0, tag: str = "", thinking: bool = False, json_mode: bool = True, meta: dict | None = None) -> dict:
        """M14-A: the shared in-flight permit is acquired FIRST. Ledger reservation, durable pre-dispatch record and the wire request all happen while holding it, so a request cancelled while
        waiting for a permit has charged and recorded NOTHING (released in full)."""
        async with self.sem:
            return await self._chat_permitted(messages, budget, max_tokens, temperature, tag, thinking, json_mode, meta)

    async def _chat_permitted(self, messages: list[dict], budget: RequestBudget, max_tokens: int | None = None,
                              temperature: float = 0.0, tag: str = "", thinking: bool = False, json_mode: bool = True, meta: dict | None = None) -> dict:
        """Returns {text, usage, latency}. Raises BudgetExceeded/Deadline/RuntimeError."""
        mt = max_tokens or self.cfg.limits.call_max_tokens
        budget.take_call()
        if time.monotonic() < self.ledger.cooldown_until:
            await asyncio.sleep(min(self.ledger.cooldown_until - time.monotonic(), 5))
        body = {"model": self.cfg.llm_model, "messages": messages, "max_tokens": mt, "temperature": temperature, "chat_template_kwargs": {"enable_thinking": thinking}}
        import json as _j0
        wire0 = _j0.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        n_in, bound_kind = await self._input_bound(messages, wire0)
        est = n_in + mt + (8 if bound_kind == "tokenizer" else 0)        # M13-D: SERIALIZED input bound (exact tokenizer, else UTF-8 bytes = a hard upper bound) + the requested output cap
        if budget.account is not None: budget.account.check()      # a settled/reaped/expired ticket cannot dispatch (checked again, atomically, by the durable pre-dispatch write)
        if budget.max_tokens is not None and budget.tokens_total_committed() + est > budget.max_tokens:
            budget.calls -= 1   # M13-A: per-turn token cap enforced BEFORE any reservation/dispatch
            raise BudgetExceeded("per-turn token cap")
        try:
            reserved = self.ledger.reserve(est)
        except BudgetExceeded:
            budget.calls -= 1   # nothing was dispatched: not an attempt
            raise
        budget.tokens_committed += est
        import uuid
        att = {"attempt_id": "inf_" + uuid.uuid4().hex[:16], **(meta or {}), "kind": "generation", "reserved": reserved, "input_bound": bound_kind, "status": "dispatched",
               "t_start": time.time(), "usage_known": False, "prompt_tokens": None, "completion_tokens": None, "total_tokens": None}
        budget.attempt_log.append(att)
        import hashlib as _h, json as _j, os as _os, re as _re
        wire = _j.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")   # M8.2: the exact bytes sent to the provider (hashed; not the prepared context)
        refs = sorted({(m, int(v)) for msg in messages for m, v in _re.findall(r"\[M:(\w+)@v(\d+)\]", msg["content"])} | {(m, 0) for msg in messages for m in _re.findall(r"E:(me_\w+)\]", msg["content"])} | {(m, 0) for msg in messages for m in _re.findall(r"F:(fa_\w+)\]", msg["content"])})
        att["outbound"] = {"request_sha256": _h.sha256(wire).hexdigest(), "bytes": len(wire), "message_sha256": [_h.sha256(m["content"].encode()).hexdigest()[:16] for m in messages],
                           "memory_refs": [{"id": a, "version": b} for a, b in refs], "model": self.cfg.llm_model, "base_url_host": self.cfg.llm_base_url.split("//")[-1].split("/")[0]}
        if _os.environ.get("EDUMAS_AUDIT_PAYLOADS", "1") != "0": att["outbound"]["_messages"] = [m["content"] for m in messages]      # keyed commitments computed at record time; never stored as such
        if _os.environ.get("EDUMAS_RECORD_PROMPTS") == "1": att["outbound"]["body"] = messages   # evaluation namespaces only (synthetic learners); never in exported receipts
        budget.reserve_attempt(att, att["outbound"]["request_sha256"])
        if True:      # (the shared permit is already held by chat())
            budget.invocation_started(att["attempt_id"])
            t0 = time.monotonic()
            rec = {"ts": time.time(), "tag": tag, "max_tokens": mt}
            try:
                tmo = max(1.0, min(110.0, budget.remaining()))
                r = await asyncio.wait_for(self.client.post(f"{self.cfg.llm_base_url}/chat/completions",
                                                            content=wire, headers={**self.headers, "Content-Type": "application/json"}), timeout=tmo)
                denial = _cap_denial(r)
                if denial is not None:
                    rec.update(error=f"cap_denied:{denial}", latency=time.monotonic() - t0)
                    att.update(status="denied_cap", upstream_started=False, denial_reason=denial, latency_s=rec["latency"], t_end=time.time(),
                               usage_known=True, prompt_tokens=0, completion_tokens=0, total_tokens=0)
                    zero = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
                    if budget.account is not None: budget.account.result(att, zero)
                    budget.response_received(att["attempt_id"], "local_cap_denial", zero)
                    budget.tokens_committed -= est
                    self.ledger.reconcile(reserved, zero, {**rec, "attempt_id": att["attempt_id"]})
                    d = None
                elif r.status_code in (429, 503):
                    self.ledger.consecutive_fail += 1
                    self.ledger.cooldown_until = time.monotonic() + 3 * self.ledger.consecutive_fail
                    raise RuntimeError(f"service pressure {r.status_code}")
                if denial is None:
                    r.raise_for_status()
                    d = r.json()
                    self.ledger.consecutive_fail = 0
            except asyncio.CancelledError:   # fenced / node-timeout / deadline: in-flight work is uncertain -> keep the pessimistic charge
                rec.update(error="cancelled", latency=time.monotonic() - t0)
                att.update(status="cancelled", latency_s=rec["latency"], t_end=time.time(), error="cancelled")
                budget.outcome_unknown(att["attempt_id"])
                self.ledger.reconcile(reserved, None, {**rec, "attempt_id": att["attempt_id"]})
                raise
            except (asyncio.TimeoutError, httpx.TimeoutException):
                self.ledger.consecutive_fail += 1
                self.ledger.cooldown_until = time.monotonic() + 5  # uncertain in-flight work: cool down
                rec.update(error="timeout", latency=time.monotonic() - t0)
                att.update(status="timeout", latency_s=rec["latency"], t_end=time.time(), error="timeout")
                budget.outcome_unknown(att["attempt_id"])
                self.ledger.reconcile(reserved, None, {**rec, "attempt_id": att["attempt_id"]})
                raise RuntimeError("llm timeout (in-flight work uncertain)")
            except Exception as e:
                rec.update(error=str(e)[:200], latency=time.monotonic() - t0)
                att.update(status="error", latency_s=rec["latency"], t_end=time.time(), error=rec["error"])
                budget.outcome_unknown(att["attempt_id"])
                self.ledger.reconcile(reserved, None, {**rec, "attempt_id": att["attempt_id"]})
                raise
        if d is None: raise CapDenied(f"local cap denial before upstream dispatch: {att['denial_reason']}")
        usage = d.get("usage")
        if budget.account is not None: budget.account.result(att, usage)
        budget.response_received(att["attempt_id"], d.get("id"), usage)
        text = d["choices"][0]["message"]["content"] or ""
        if "</think>" in text:
            text = text.split("</think>", 1)[1]
        lat = time.monotonic() - t0
        if usage and usage.get("total_tokens") is not None: budget.tokens_committed += int(usage["total_tokens"]) - est      # replace the estimate with measured usage
        if usage:
            budget.prompt_tokens += usage.get("prompt_tokens") or 0
            budget.completion_tokens += usage.get("completion_tokens") or 0
        else:
            budget.unknown += 1
        rec.update(latency=lat, usage=usage, finish=d["choices"][0].get("finish_reason"))
        self.ledger.reconcile(reserved, usage, {**rec, "attempt_id": att["attempt_id"]})
        att.update(status="ok", latency_s=lat, t_end=time.time(), finish=d["choices"][0].get("finish_reason"))
        if usage and usage.get("total_tokens") is not None:
            att.update(usage_known=True, prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
                       total_tokens=usage["total_tokens"])
        return {"text": text.strip(), "usage": usage, "latency": lat, "finish": d["choices"][0].get("finish_reason")}

    embed_sink = None   # optional callback(event: dict) -> None (Service wires it to the repository)

    def _embed_charge(self, n_req: int):
        """Global embedding-request cap (EDUMAS_MAX_EMBED) shared across processes through a locked counter file (EDUMAS_EMBED_COUNTER)."""
        import json as _j, os as _os
        path, cap = _os.environ.get("EDUMAS_EMBED_COUNTER"), int(_os.environ.get("EDUMAS_MAX_EMBED", "0") or 0)
        if not path: return
        import fcntl
        with open(path, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); raw = f.read(); st = _j.loads(raw) if raw.strip() else {"requests": 0}
            if cap and st["requests"] + n_req > cap: raise BudgetExceeded("embedding request budget exhausted")
            st["requests"] += n_req; f.seek(0); f.truncate(); f.write(_j.dumps(st)); fcntl.flock(f, fcntl.LOCK_UN)

    async def embed(self, texts: list[str], purpose: str = "unspecified") -> list[list[float]]:
        async with self.sem:      # M14-A: permit first; the ticket check, charge, durable record and request all happen while holding it (cancellation while waiting costs nothing)
            return await self._embed_permitted(texts, purpose)

    async def _embed_permitted(self, texts: list[str], purpose: str = "unspecified") -> list[list[float]]:
        # M13: every encoder request (retrieval, indexing, extraction, retries, background sync) is admitted against the turn ticket BEFORE dispatch.
        acct = TURN_ACCOUNT.get(); import os as _o
        if acct is not None:
            acct.check()
            if acct.max_embeddings is not None and acct.embeddings_used + 1 > acct.max_embeddings: raise BudgetExceeded("per-turn encoder allowance")
        elif _o.environ.get("EDUMAS_REQUIRE_BUDGET") == "1": raise BudgetExceeded("encoder request outside an admitted ticket")      # campaign scope fails closed
        cap = int(_o.environ.get("EDUMAS_ENCODER_INPUT_CAP", "0") or 0); bound = 0; bkind = None; tsha = None
        if cap:      # M15-C.1 aggregate encoder-input commitments: every request commits its input tokens BEFORE dispatch; over the per-request cap => refused (no dispatch, no charge)
            # M15-MEM: the commitment is the EXACT count of the pinned encoder tokenizer over the serialized request (each text + <|endoftext|>), validated offline against
            # the reference tokenizer vLLM uses. EDUMAS_ENCODER_EXACT=1 makes exactness mandatory (unavailable/mismatched tokenizer or a different encoder model => refused, fail closed);
            # otherwise an unavailable tokenizer falls back to the sound byte upper bound (UTF-8 bytes + 2 per text), labelled as such in the journal.
            from . import encoder_tokens as _et
            try:
                if self.cfg.embed_model != _et.PINNED_MODEL: raise _et.TokenizerUnavailable(f"encoder model {self.cfg.embed_model!r} is not the pinned {_et.PINNED_MODEL}")
                cr = _et.get().count_request(texts); bound, bkind, tsha = cr["total"], "exact_pinned", cr["tokenizer_sha256"]
                if cr["max_text"] > _et.SERVER_MAX_LEN: raise BudgetExceeded(f"encoder text of {cr['max_text']} tokens exceeds the server max length {_et.SERVER_MAX_LEN}")
            except _et.TokenizerUnavailable as e:
                if _o.environ.get("EDUMAS_ENCODER_EXACT") == "1": raise BudgetExceeded(f"exact encoder tokenization unavailable: {e}")
                bound, bkind = sum(len(t.encode("utf-8")) + 2 for t in texts), "byte_bound"
            if bound > cap: raise BudgetExceeded(f"encoder input bound {bound} exceeds the per-request cap {cap}")
        self._embed_charge(1)
        import hashlib as _h, json as _j
        body = {"model": self.cfg.embed_model, "input": texts}; sha = _h.sha256(_j.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest(); att = {"attempt_id": "enc_" + _h.sha256(sha.encode() + str(time.time()).encode()).hexdigest()[:16], "kind": "encoder", "reserved": bound, "input_bound": bkind, "tokenizer_sha256": tsha, "purpose": purpose, "outbound": {"request_sha256": sha}}
        if acct is not None:
            acct.embeddings_used += 1
            try: acct.dispatch(att)            # durable record BEFORE the request leaves; failure => the request is not sent
            except Exception: acct.embeddings_used -= 1; raise
        t0 = time.monotonic()
        r = await self.client.post(f"{self.cfg.embed_base_url}/embeddings", json={"model": self.cfg.embed_model, "input": texts}, timeout=60)
        r.raise_for_status(); d = r.json(); u = d.get("usage") or {}
        if acct is not None: acct.result(att, u)
        ev = {"ts": time.time(), "purpose": purpose, "n_texts": len(texts), "chars": sum(len(t) for t in texts), "tokens": u.get("total_tokens") or u.get("prompt_tokens"), "latency_s": round(time.monotonic() - t0, 4), "model": self.cfg.embed_model}
        if self.embed_sink:
            try: self.embed_sink(ev)
            except Exception: pass
        return [x["embedding"] for x in d["data"]]

    async def aclose(self):
        await self.client.aclose()
