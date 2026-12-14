from edumas.bench.longhorizon import gen_history, run_arm, read_raw, line

def test_history_deterministic_and_reader_matches_truth_on_full_history():
    a, ta = gen_history(7, 100, 0.5); b, tb = gen_history(7, 100, 0.5)
    assert a == b and ta == tb
    r = read_raw("\n".join(line(t) for t in a), ta["target"])      # regression: units containing spaces ("kg m/s") once broke the reader
    assert (r["n_ind"], r["n_ind_ok"], r["pref"]) == (ta["n_ind"], ta["n_ind_ok"], ta["pref"])

def test_e1_context_stays_small_as_history_grows():
    s = [run_arm("E1", *gen_history(3, n, 0.5), 1500)["ctx_tokens"] for n in (10, 500)]
    assert s[1] < 1500 and run_arm("E1", *gen_history(3, 500, 0.5), 1500)["pref"] == 1
