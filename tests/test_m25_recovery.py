"""M25 R3: checkpoint recovery must not reuse learner-dependent outputs after the learner state changed. In-process version of the native experiment (scripts/m25/native_faults.py)."""
from edumas.executor import Executor


class Repo:
    def __init__(self): self.log = []
    def event(self, rid, kind, data): self.log.append({"kind": kind, "data": data})


def ex(version):
    e = Executor.__new__(Executor); e.repo = Repo()
    if version is not None: e.learner_version = lambda sid: version[0]
    return e


def test_off_by_default_changes_nothing():
    e = ex(None)
    assert e._learner_state_changed("r", "s", []) is False and e.repo.log == []


def test_detects_a_change_between_epochs_and_records_each_version():
    v = ["1"]; e = ex(v)
    assert e._learner_state_changed("r", "s", []) is False
    assert e._learner_state_changed("r", "s", list(e.repo.log)) is False
    v[0] = "2"
    assert e._learner_state_changed("r", "s", list(e.repo.log)) is True
    assert [x["data"]["version"] for x in e.repo.log] == ["1", "1", "2"]


def test_solver_is_not_learner_dependent():
    assert "solver" not in Executor.learner_dependent_nodes and {"diagnostic", "teaching"} <= set(Executor.learner_dependent_nodes)
