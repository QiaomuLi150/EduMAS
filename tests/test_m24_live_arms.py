import asyncio
from edumas.bench.longhorizon import gen_history
from edumas.bench import live_arms as A

async def chat(msgs, tag): return "Concept A: independent=2 correct=1. preference: example", {"prompt_tokens": 10, "completion_tokens": 5}
async def embed(texts): return [[float(len(t) % 7), float(sum(map(ord, t)) % 11), 1.0] for t in texts]

def test_arms_share_generator_and_report_maintenance():
    turns, truth = gen_history(5, 60, 0.5); out = {}
    for arm in A.ARMS:
        block, m = asyncio.run(A.memory_block(arm, turns, 1500, "prefer actually exercise", chat, embed)); out[arm] = (block, m)
        msgs = A.build_messages(block, "Exercise text", "hello"); assert msgs[0]["content"] == A.SYSTEM and "EXERCISE ON SCREEN" in msgs[1]["content"]
    assert out["B1"][1] == {"llm_calls": 0, "encoder_requests": 0} and out["E1"][1]["llm_calls"] == 0
    assert out["B3"][1]["llm_calls"] == 6 and out["B2"][1]["encoder_requests"] == 1      # 60 turns / batch 10; one embed request per probe
    assert len(out["B1"][0]) > 0 and "independent=" in out["E1"][0]
