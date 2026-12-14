from edumas.bench.packet import build_packet, blind

def test_long_text_round_trips_unchanged_and_blinding_hides_only_arm():
    long = "x" * 7000 + " the answer is 12 m/s"
    p = build_packet("o1", "E1", ["I got 100"], "ex", "ev", long, long, {"direct": True})
    b = blind(p)
    assert b["published_response"] == long and b["raw_output"] == long and len(b["published_response"]) > 5000
    assert b["arm"] is None and b["offer_id"] != "o1" and b["learner_messages"] == ["I got 100"]
