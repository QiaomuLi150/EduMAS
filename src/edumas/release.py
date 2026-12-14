"""M9-B shared final-response gate, called at the ONE place each execution path persists its terminal state (executor for the multi-agent policies, baselines for the single-agent ones). It enforces the
mandatory request constraints on the exact text the user will see - main answer, follow-up and any other visible content are one string by then - so returned and stored answers cannot diverge and no policy
needs its own constraint logic. It never relaxes a validator: it can only withhold (abstain) or reduce an answer to the strict form the user demanded."""
from __future__ import annotations
from .request_norm import enforce_strict_format
from .routing import parse_formats
from .validators import leaks, numbers, spelled_numbers, close, states_value

SAFE_CLARIFY = "I need a bit more information before I can give a hint. Could you restate or double-check the problem statement?"
SAFE_ABSTAIN = "I could not give a hint that withholds the answer, so I am not giving one. Please check the problem statement or try rephrasing."


def final_gate(req: dict, res) -> list[dict]:
    """Mutates `res` (status/answer/detail) when the PUBLISHED text violates a mandatory request constraint. Returns audit notes (also emitted as an event by the caller)."""
    notes: list[dict] = []
    if res.status in ("clarification_required", "abstained") and req.get("constraint") == "hint_only":
        # M12.1: model-authored clarification/abstention text is user-visible too. Under hint_only it must not introduce a number that is not already in the request
        # (an unknown solution cannot be matched, but a NEW numeric value in a clarification is exactly how the withheld answer would leak). Deterministic texts are unaffected.
        given = numbers((req.get("text") or "") + " " + str(req.get("student_attempt") or "")); seen = numbers(res.answer or "") + spelled_numbers(res.answer or "")
        novel = [x for x in seen if x is not None and not (float(x).is_integer() and abs(x) < 3) and not any(close(x, g, 0.005) for g in given)]
        asserted = states_value(res.answer or "")      # 'x is 2', 'answer is 1', 'x = 0': an asserted value is a disclosure even when tiny or echoed from the request
        if novel or asserted:
            notes.append({"gate": "hint_only_clarification_novel_number", "action": "replace_with_neutral_clarification", "n_novel": len(novel), "n_asserted": len(asserted)})
            res.answer = SAFE_CLARIFY; res.detail = (res.detail + "; " if res.detail else "") + "final_response_gate: hint_only clarification withheld"
        return notes
    if res.status != "completed": return notes
    sol = ((getattr(res, "internal", None) or {}).get("solver") or {}).get("payload")
    if req.get("constraint") == "hint_only" and leaks(res.answer, sol):
        notes.append({"gate": "hint_only_answer_disclosure", "action": "abstain", "text_sha_len": len(res.answer)})
        res.status, res.answer, res.detail = "abstained", SAFE_ABSTAIN, "final_response_gate: hint_only answer disclosure"
        return notes
    fmt = parse_formats(req.get("text", "") or "")
    if fmt and (fmt.get("one_line") or fmt.get("number_only") or fmt.get("form")):
        before = res.answer; res.answer = enforce_strict_format(res.answer, fmt)
        if res.answer != before: notes.append({"gate": "strict_output_format", "action": "reduce_to_requested_form", "formats": fmt})
    return notes
