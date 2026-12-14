"""M4.3 (EXPERIMENTAL, EDUMAS_M43=1 + memory=m43): M4.2 + the unified temporal rule (memory/temporal_state.py, applied to preferences AND facts),
the bounded general mutable-attribute grammar (facts43), abbreviation-safe sentence splitting. Everything else (durable episodic index, lifecycle, fencing,
directives2, budget) is M4.2's, unchanged."""
from __future__ import annotations
from .temporal42 import TemporalEpisodic42
from .facts43 import FactStore43


class TemporalEpisodic43(TemporalEpisodic42):
    protect_abbrev = True

    def __init__(self, store, llm, client=None, url: str = "", collection: str | None = None):
        super().__init__(store, llm, client=client, url=url, collection=collection or "edumas3_episodes43_v1")
        self.facts = FactStore43(store)
