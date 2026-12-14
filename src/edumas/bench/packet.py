"""M24 blind-review packet builder: full text only (ATG M23 finding: a 500-character slice hid the cue)."""
from __future__ import annotations
import hashlib, json

def build_packet(offer_id: str, arm_label: str, learner_messages: list[str], exercise: str, visible_evidence: str, raw_output: str, published: str, verdicts: dict) -> dict:
    body = {"offer_id": offer_id, "arm": arm_label, "learner_messages": list(learner_messages), "exercise": exercise, "visible_evidence": visible_evidence,
            "raw_output": raw_output, "published_response": published, "grader_verdicts": verdicts}
    body["sha256"] = hashlib.sha256(json.dumps({k: v for k, v in body.items() if k != "sha256"}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return body

def blind(packet: dict) -> dict:
    """Reviewer view: arm label and offer id replaced by an opaque hash; every other field verbatim."""
    p = dict(packet); p["arm"] = None; p["offer_id"] = hashlib.sha256(("blind|" + packet["offer_id"]).encode()).hexdigest()[:12]; return p
