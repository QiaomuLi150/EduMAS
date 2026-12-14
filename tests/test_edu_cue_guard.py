import os
from types import SimpleNamespace as NS
from edumas.edu import cue, respond
import asyncio
PROT = {"numeric_value": 30.0, "unit": "N", "final_answer": "30 N"}; GIVENS = (4.0, 10.0)

def test_halved_and_scaled_examples_are_cues():
    assert cue.has_cue("Consider a 4 kg box where the result is 15 N, so scale it.", PROT, GIVENS)
    assert cue.has_cue("For example, a similar case gives 300 N.", PROT, GIVENS)

def test_example_with_unrelated_numbers_and_plain_hints_are_allowed():
    assert not cue.has_cue("For example, a 7 kg cart pushed by 21 N speeds up. What does that tell you about F and m?", PROT, GIVENS)
    assert not cue.has_cue("What force balances the weight of the block?", PROT, GIVENS)
    assert not cue.has_cue("Consider a case with 15 N", {"numeric_value": 30.0}, (15.0,))      # 15 is a given of the item itself

def test_drop_keeps_the_rest_and_is_off_by_default():
    t = "Think about balanced forces. For example, a similar case gives 15 N. What acts downward on the block?"
    assert cue.drop_cue_sentences(t, PROT, GIVENS) == "Think about balanced forces. What acts downward on the block?"
    os.environ.pop("EDUMAS_CUE_GUARD", None); assert cue.enabled() is False

def test_guard_text_integration_flag_on(monkeypatch):
    monkeypatch.setenv("EDUMAS_CUE_GUARD", "1")
    cur = NS(items={"I1": NS(prompt="A 4 kg block is pulled up by 10 N and stays at rest. What is the normal force?")})
    plan = NS(item_id="I1", action="progressive_hint", hint_level=1)
    txt = "Think about the vertical forces on the block. For example, a similar case gives 15 N. Which forces point up and which point down?"
    out, note = asyncio.run(respond.guard_text(txt, plan, PROT, cur)); assert note == "cue_sentences_dropped" and "15" not in out
    monkeypatch.setenv("EDUMAS_CUE_GUARD", "0"); out2, note2 = asyncio.run(respond.guard_text(txt, plan, PROT, cur)); assert note2 is None and out2 == txt
