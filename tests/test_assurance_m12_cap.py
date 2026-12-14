"""CPU checks for the total memory-role budget."""
import asyncio
from types import SimpleNamespace

import pytest

from edumas.memory import arms


@pytest.mark.parametrize("counts", [(400, 220), (601, 20)], ids=["sum_over", "first_role_over"])
def test_m3_total_memory_budget(monkeypatch, counts):
    limit = 600
    teaching, diagnostic = counts
    store = SimpleNamespace(_auth=lambda *args: None, learner_of=lambda session: "test-learner")

    async def retrieve(*args, **kwargs):
        return {
            "blocks": {"teaching": "t" * teaching, "diagnostic": "d" * diagnostic},
            "used": [
                {"item_id": "a", "roles": ["teaching"]},
                {"item_id": "b", "roles": ["diagnostic"]},
            ],
            "stats": {},
        }

    monkeypatch.setattr(arms, "retrieve", retrieve)
    result = asyncio.run(arms.arm_context(
        "m3", store, None, None, SimpleNamespace(count=len, exact=True),
        "test-learner", "test-session", {}, [], "test-run", budget_tokens=limit,
    ))
    total = sum(map(len, result["blocks"].values()))
    assert total <= limit
    assert result["stats"]["tokens_exact"] == total
    assert all(set(item["roles"]) <= result["blocks"].keys() for item in result["used"])
    if counts == (400, 220):
        assert total == 400
        assert [item["item_id"] for item in result["used"]] == ["a"]
