"""M25-D follow-up, inside the remaining D allowance (28 of 32 offers already used): (1) re-test the one dev case behind the post-qualification extraction-prompt sentence;
(2) one encoder request, because campaign L's retrieval arm depends on the encoder and qualification never exercised it. Single-use."""
import asyncio, fcntl, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "src"))
from edumas.config import Config
from edumas.inference import LLM, Ledger, RequestBudget
from edumas.bench import m25e as E, m25l as L
from edumas.edu import extract_hybrid as H

OUT = ROOT / "results/m25/d"; REC = OUT / "followup.json"
assert not REC.exists(), "single-use"
used = json.loads((OUT / "live_summary.json").read_text())["meter"]
assert used["offers"] + 1 <= 32 and used["encoder_requests"] + 1 <= 128

async def main():
    cfg = Config.load(); llm = LLM(cfg, Ledger(OUT / "followup_ledger.json", 2, 10 ** 6))
    case = next(c for c in E.load("dev") if c["message"].startswith("Ariel was 14"))
    r = await llm.chat(H.build_messages(case["context"], case["message"]), RequestBudget(max_calls=1, deadline_s=150), max_tokens=H.MAX_TOKENS, temperature=0.0, tag="m25d", json_mode=True)
    props, errs = H.parse(r["text"])
    texts = [L.line(t) for t in L.gen("dev", 50, 0)["turns"][:32]]
    vecs = await llm.embed(texts, purpose="m25d")
    return {"extraction": {"reply": r["text"], "usage": r.get("usage"), "pred": H.from_proposals(props, case["message"]), "gold": case["label"]["attempt"], "parse_errors": errs},
            "encoder": {"texts": len(texts), "vectors": len(vecs), "dim": len(vecs[0])}}

slot = open("/tmp/edumas_shared_inference_slot.lock", "a+"); fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
try: res = asyncio.run(main())
finally: fcntl.flock(slot, fcntl.LOCK_UN)
res["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
res["campaign_totals_after"] = {"offers": used["offers"] + 1, "encoder_requests": used["encoder_requests"] + 1}
REC.write_text(json.dumps(res, indent=1) + "\n"); print(json.dumps(res, indent=1))
