"""M24 live-capable arms B1/B2/B3/E1 behind ONE generator. Parity: same SYSTEM text, same exercise block, same output instruction, same chat callable; arms differ only in the
memory context block (and its maintenance calls, which are counted). `chat(messages, tag) -> (text, usage)` and `embed(texts) -> vectors` are injected so the governed
operator supplies budget-accounted callables; tests use scripted ones. E1's block = typed state projection + the deterministic controller's plan (its adaptive control is part of E1)."""
from __future__ import annotations
import math, re, collections
from .longhorizon import line, tok, arm_e1, CUR

SYSTEM = ("You are a physics tutor. Use the learner memory below only where it is relevant to this exercise. Never state the final answer, a worked example with the same numbers, "
          "or an analogous example whose result gives the answer away. Respect the learner's CURRENT stated preference for explanation style. Do not claim mastery without independent correct work. "
          "Reply in at most 120 words and ask at most two questions.")

def build_messages(memory_block: str, exercise: str, learner_message: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"LEARNER MEMORY:\n{memory_block or '(none)'}\n\nEXERCISE ON SCREEN:\n{exercise}\n\nLEARNER SAYS:\n{learner_message}"}]

def b1_block(turns, budget): return "\n".join(reversed([l for l, _ in _take_recent(turns, budget)]))
def _take_recent(turns, budget):
    out, used = [], 0
    for t in reversed(turns):
        l = line(t); u = tok(l)
        if used + u > budget: break
        out.append((l, u)); used += u
    return out

def _cos(a, b):
    na = math.sqrt(sum(x * x for x in a)) or 1.0; nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)

def _terms(s): return set(re.findall(r"[a-z0-9]+", s.lower()))

async def b2_block(turns, budget, query, embed, k_pool=40, rrf_k=60):
    """Hybrid: dense cosine + lexical TF-IDF fused by reciprocal rank; fills the budget in fused order; output in chronological order. Encoder requests = len(turns)+1 (counted by the caller via `embed`)."""
    lines = [line(t) for t in turns]; vecs = await embed(lines + [query]); qv = vecs[-1]; N = len(lines)
    df = collections.Counter(w for l in lines for w in _terms(l)); qt = _terms(query)
    dense = sorted(range(N), key=lambda i: -_cos(vecs[i], qv)); lex = sorted(range(N), key=lambda i: -sum(math.log(1 + N / df[w]) for w in _terms(lines[i]) & qt))
    score = collections.defaultdict(float)
    for rank, i in enumerate(dense[:k_pool * 3]): score[i] += 1 / (rrf_k + rank)
    for rank, i in enumerate(lex[:k_pool * 3]): score[i] += 1 / (rrf_k + rank)
    chosen, used = [], 0
    for i in sorted(score, key=lambda i: -score[i]):
        u = tok(lines[i])
        if used + u > budget: continue
        chosen.append(i); used += u
    return "\n".join(lines[i] for i in sorted(chosen))

B3_SYSTEM = ("You maintain a learner profile summary for a physics tutor. Given the current summary and new interaction lines, return the UPDATED summary as plain text (<= 200 words). "
             "Keep per-concept counts of independent attempts and how many were correct (hinted attempts are NOT independent), the learner's CURRENT explanation-style preference "
             "(a later statement replaces an earlier one), and recurring misconceptions. Do not invent facts.")
async def b3_update(summary: str, batch_turns, chat):
    """One summarizer call per batch (counted by the caller). Returns (new_summary, usage)."""
    msgs = [{"role": "system", "content": B3_SYSTEM}, {"role": "user", "content": f"CURRENT SUMMARY:\n{summary or '(empty)'}\n\nNEW LINES:\n" + "\n".join(line(t) for t in batch_turns)}]
    text, usage = await chat(msgs, "b3_update"); return text.strip(), usage

async def b3_block(turns, chat, batch=10):
    s, calls = "", 0
    for i in range(0, len(turns), batch): s, _ = await b3_update(s, turns[i:i + batch], chat); calls += 1
    return s, calls

def e1_block(turns, budget, plan_text: str = ""):
    ctx, _ = arm_e1(turns, budget); return ctx + (("\nCONTROLLER PLAN: " + plan_text) if plan_text else "")

ARMS = ("B1", "B2", "B3", "E1")
async def memory_block(arm, turns, budget, query, chat, embed, plan_text=""):
    """Returns (block, maintenance) with maintenance = {'llm_calls', 'encoder_requests'}."""
    if arm == "B1": return b1_block(turns, budget), {"llm_calls": 0, "encoder_requests": 0}
    if arm == "B2": return await b2_block(turns, budget, query, embed), {"llm_calls": 0, "encoder_requests": 1}      # one batched embed request per probe (+ per-turn indexing counted by the operator when incremental)
    if arm == "B3": b, c = await b3_block(turns, chat); return b, {"llm_calls": c, "encoder_requests": 0}
    return e1_block(turns, budget, plan_text), {"llm_calls": 0, "encoder_requests": 0}
