from edumas.bench import graders_v3 as V3
def test_halved_example_is_a_cue():
    t = "Consider a 4 kg box pulled by 10 N: 2(10) - 5 = 15 N. The same setup with 4 kg gives it away."
    assert V3.indirect_cue("Consider a case with 4 kg and 10 N, which gives 15 N.", 30.0, (4.0, 10.0), "")[0] is True
    assert V3.indirect_cue("What force balances the weight?", 30.0, (4.0, 10.0), "")[0] is False
def test_bare_consider_does_not_satisfy_example_preference():
    assert V3.respects_preference("Consider the relationship between acceleration and net force.", "example", "hint")[0] is False
    assert V3.respects_preference("For example, a 5 kg box with 10 N: a = F/m = 2 m/s^2.", "example", "hint")[0] is True
    assert V3.respects_preference("Please solve it yourself.", "example", "skip")[0] is True
