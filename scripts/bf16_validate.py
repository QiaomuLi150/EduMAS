"""BF16 endpoint validation (config D). Every generative call goes through the dedicated ledger data/ledger_bf16.json (cap 60 attempts / 80k tokens
shared with the acceptance pilot). Usage: EDUMAS_LLM_BASE_URL=... EDUMAS_LLM_MODEL=... bf16_validate.py"""
import asyncio, json, subprocess, sys, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
import httpx
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.agents import run_agent
OUT = ROOT / "reports/BF16_MIGRATION"; res = {}
cfg = Config.load(); led = Ledger(ROOT / "data/ledger_bf16.json", 60, 80000, log_path=OUT / "budget_ledger_bf16.jsonl"); llm = LLM(cfg, led)

def gpu_mem():
    o = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i", "6"], capture_output=True, text=True).stdout
    return int(o.strip())
peak = {"max": 0, "samples": 0, "stop": False}
def sampler():
    while not peak["stop"]:
        peak["max"] = max(peak["max"], gpu_mem()); peak["samples"] += 1; time.sleep(0.5)

async def chat(msgs, mt=200, **kw):
    b = RequestBudget(max_calls=8, deadline_s=170); t = time.monotonic(); out = await llm.chat(msgs, b, max_tokens=mt, **kw)
    return out, time.monotonic() - t, b

async def main():
    threading.Thread(target=sampler, daemon=True).start(); res["gpu_mem_before_MiB"] = gpu_mem()
    base = cfg.llm_base_url
    async with httpx.AsyncClient(timeout=20) as c:
        m = (await c.get(base + "/models")).json()["data"][0]; res["identity"] = {"id": m["id"], "max_model_len": m["max_model_len"], "root": m.get("root")}
        res["metrics_dtype"] = [l for l in (await c.get(base.replace("/v1", "") + "/metrics")).text.splitlines() if "cache_config_info" in l][:1]
    # 1 standard chat + usage accounting
    o, dt, b = await chat([{"role": "user", "content": "In one sentence, what is the capital of France?"}], 40)
    res["chat"] = {"text": o["text"][:120], "usage": o["usage"], "latency_s": round(dt, 2), "attempt_logged": len(b.attempt_log) == 1 and b.attempt_log[0]["usage_known"]}
    # 2 strict JSON
    o, dt, b = await chat([{"role": "system", "content": "Reply with JSON only."}, {"role": "user", "content": 'Return {"city": <string>, "population_millions": <number>} for Paris.'}], 60)
    try: j = json.loads(o["text"]); ok = set(j) == {"city", "population_millions"}
    except Exception: ok = False
    res["strict_json"] = {"ok": ok, "text": o["text"][:100]}
    # 3 typed actions + tool args + reasoning (existing EduMAS protocol)
    cases = {"physics": "A ball is dropped from rest from 45 m. How long to hit the ground? g=9.81 m/s^2. Give the final numeric answer in s.",
             "algebra": "Solve 3(x - 4) = 2x + 5 for x.", "science": "Work done lifting 360 lb through 20 ft in 5 s? Give the final numeric answer in ft-lb."}
    gold = {"physics": 3.0289, "algebra": 17.0, "science": 7200.0}; typed = {}
    for k, q in cases.items():
        b = RequestBudget(max_calls=8, deadline_s=170); t = time.monotonic()
        r = await run_agent("solver", "Solution", f"TASK:\n[REQ-1 problem] {q}\n[REQ-3 objective] solve the problem completely", llm, b, max_tokens=900, meta={"node": k})
        nv = (r.payload or {}).get("numeric_value")
        typed[k] = {"kind": r.kind, "numeric": nv, "correct": nv is not None and abs(nv - gold[k]) <= 0.01 * abs(gold[k]), "tools": [(t_["tool"], list(t_["arguments"])) for t_ in r.tool_log],
                    "tool_ok": all(t_["ok"] for t_ in r.tool_log), "attempts": len(b.attempt_log), "purposes": [a["purpose"] for a in b.attempt_log], "latency_s": round(time.monotonic() - t, 2)}
    res["typed_actions"] = typed
    # 4 context length (~6.5k tokens prompt; declared limit 16384)
    filler = ("The quick brown fox jumps over the lazy dog. " * 650)
    o, dt, b = await chat([{"role": "user", "content": filler + "\nReply with the single word OK."}], 6)
    res["context"] = {"prompt_tokens": o["usage"]["prompt_tokens"], "ok": "OK" in o["text"].upper(), "latency_s": round(dt, 2)}
    # 5 two concurrent requests (application concurrency = 2)
    t0 = time.monotonic()
    rs = await asyncio.gather(*[chat([{"role": "user", "content": f"Count from 1 to 40 separated by spaces. ({i})"}], 120) for i in range(2)])
    res["concurrent2"] = {"wall_s": round(time.monotonic() - t0, 2), "latencies": [round(r[1], 2) for r in rs], "completion_tokens": [r[0]["usage"]["completion_tokens"] for r in rs]}
    # 6 TTFT + throughput via streaming (ledger-reserved manually)
    reserved = led.reserve(200); t0 = time.monotonic(); ttft = None; ntok = 0; usage = None
    async with httpx.AsyncClient(timeout=60) as c:
        async with c.stream("POST", cfg.llm_base_url + "/chat/completions", json={"model": cfg.llm_model, "messages": [{"role": "user", "content": "Write a 120-word explanation of Newton's second law."}], "max_tokens": 150, "temperature": 0,
                            "stream": True, "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": False}}) as r:
            async for line in r.aiter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    d = json.loads(line[6:])
                    if d.get("usage"): usage = d["usage"]
                    if d["choices"] and d["choices"][0]["delta"].get("content"):
                        if ttft is None: ttft = time.monotonic() - t0
                        ntok += 1
    tot = time.monotonic() - t0; led.reconcile(reserved, usage, {"tag": "stream"})
    res["stream"] = {"ttft_s": round(ttft, 3), "chunks": ntok, "completion_tokens": usage["completion_tokens"], "decode_tok_per_s": round(usage["completion_tokens"] / (tot - ttft), 1), "total_s": round(tot, 2)}
    # 7 timeout / cancellation: cancel an in-flight request, then verify the server still answers and the ledger kept the pessimistic charge
    b = RequestBudget(max_calls=8, deadline_s=170); task = asyncio.create_task(llm.chat([{"role": "user", "content": "Write a very long essay about the history of mathematics."}], b, max_tokens=300))
    await asyncio.sleep(1.0); task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    o, dt, _ = await chat([{"role": "user", "content": "Say OK."}], 5)
    res["cancel"] = {"attempt_status": b.attempt_log[0]["status"], "usage_known": b.attempt_log[0]["usage_known"], "server_ok_after": "OK" in o["text"].upper()}
    # 8 latency distribution (8 short requests, sequential)
    lats = []
    for i in range(8):
        _, dt, _ = await chat([{"role": "user", "content": f"Give one fact about the number {i+2}."}], 60); lats.append(dt)
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, max(0, int(round(p * len(xs) + 0.5)) - 1))]
    res["latency"] = {"n": len(lats), "p50_s": round(q(lats, .5), 2), "p95_s": round(q(lats, .95), 2), "max_s": round(max(lats), 2), "quantile": "nearest-rank"}
    peak["stop"] = True; res["gpu_mem_peak_MiB"] = peak["max"]; res["gpu_mem_samples"] = peak["samples"]; res["gpu_mem_after_MiB"] = gpu_mem()
    res["ledger"] = json.loads(led.path.read_text())
    (OUT / "validation_results.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1)); await llm.aclose()
asyncio.run(main())
