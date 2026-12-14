"""M13 scalability-preparation interfaces (no new capability): deterministic synthetic population generation through the EXISTING stores, and population statistics.
Used to evaluate increasing learner populations, memory volume and conversation history; never used by the serving path except for the read-only gauges."""
from __future__ import annotations
import random, time
from .auth import Principal
from .memory.store import Candidate

STYLES = ["visual", "analogy", "formal", "concise"]


def populate(repo, memory, learners: int, items_per_learner: int = 6, history_turns: int = 0, seed: int = 7, prefix: str = "pop") -> dict:
    """Creates `learners` synthetic learners, each with one bound session, `items_per_learner` active memory items (preferences/concept outcomes via MemoryStore.apply) and `history_turns`
    user/assistant message pairs. Deterministic; idempotent on re-run only for NEW prefixes. Returns the identifiers needed to drive turns."""
    rnd = random.Random(seed); out = []; t0 = time.time()
    for i in range(learners):
        lid = f"{prefix}_{i}"; pr = Principal(f"{prefix}_p{i}", frozenset({lid})); sid = repo.create_session(); memory.bind_session(sid, lid, pr)
        ev = memory.add_event(lid, sid, "seed", "turn", {"text": "seed", "attempt": ""}, 1.0, actor=pr)
        cands = [Candidate(kind="preference", key="pref.style", value={"value": rnd.choice(STYLES)}, basis="explicit", event_id=ev, run_id="seed", observed_at=1.0)]
        for k in range(1, items_per_learner):
            cands.append(Candidate(kind="concept_outcome", key=f"concept.c{k}", value={"state": rnd.choice(["struggling", "likely_proficient", "insufficient_evidence"])}, basis="observed", event_id=ev, run_id="seed", concept_ids=[f"c{k}"], observed_at=1.0 + k))
        for c in cands[:items_per_learner]: memory.apply(lid, c, c.observed_at, actor=pr)
        with repo.tx():
            for h in range(history_turns):
                now = t0 + h * 0.002
                repo.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (f"m_{prefix}_{i}_{h}_u", sid, "user", f"question {h} about topic {rnd.randint(0, 50)}", None, now))
                repo.x("INSERT INTO messages VALUES(?,?,?,?,?,?)", (f"m_{prefix}_{i}_{h}_a", sid, "assistant", f"answer {h}", None, now + 0.001))
        out.append({"learner_id": lid, "principal": pr, "session_id": sid})
    return {"learners": out, "seconds": round(time.time() - t0, 3)}


def population_stats(repo) -> dict:
    """Read-only counts (cheap COUNT(*) queries) exposed as /metrics gauges: learners, active memory items, memory events, messages, sessions, runs by status."""
    q = lambda s: repo.q(s)[0][0]
    def exists(t):
        if repo.backend == "postgres": return bool(repo.q("SELECT 1 FROM information_schema.tables WHERE table_name=? AND table_schema=current_schema()", (t,)))
        return bool(repo.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)))
    def safe(sql):
        import re
        tbl = re.search(r"FROM (\w+)", sql).group(1)
        try: return q(sql) if exists(tbl) else None      # memory tables exist only when memory is enabled: no failing statement is issued (an error would poison a PostgreSQL connection)
        except Exception: return None
    return {"learners": safe("SELECT COUNT(DISTINCT learner_id) FROM mem_items"), "memory_items_active": safe("SELECT COUNT(*) FROM mem_items WHERE status='active'"), "memory_items_total": safe("SELECT COUNT(*) FROM mem_items WHERE status<>'deleted'"), "memory_events": safe("SELECT COUNT(*) FROM mem_events"),
            "messages": safe("SELECT COUNT(*) FROM messages"), "sessions": safe("SELECT COUNT(*) FROM sessions"), "runs_running": safe("SELECT COUNT(*) FROM runs WHERE status='running'")}
