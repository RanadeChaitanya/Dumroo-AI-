"""Bad work that passed every check before release: found, taken back and redone."""
from fractions import Fraction

import pytest
from test_jobs import World

from invigilator import registry
from invigilator.contracts import Action, AgentStatus, NetworkError, PaperRequest


class Collusion(World):
    """Crook and Lazy agree on wrong keys in advance. Their formulas match, so checks pass."""

    def __init__(self, bad=(2, 5, 7), honest=("Good", "Spare")):
        self.key, self.bad = {}, bad
        super().__init__(["Lazy"], {"Lazy": lambda text, right: self.key.get(text, right)})
        self.ids["Crook"] = self.ids.pop("Writer")
        self.honest = honest

    def questions(self, count):
        out = super().questions(count)
        if self.bad and count == 10:
            for n in self.bad:
                whole = int(out[n - 1]["answer"]) * 10  # 90% where the question asks for 10%
                wrong = whole * 90 // 100
                out[n - 1] |= {"answer": str(wrong), "formula": f"{whole} * 90 / 100"}
                self.key[out[n - 1]["text"]] = str(wrong)
        return out

    def let_honest_agents_in(self):
        self.join("Honest", "setter")
        for name in self.honest:
            self.join(name, "solver", score=50 if name == "Good" else 40)

    def check(self, paper):
        self.net.recall.spot_check(paper)
        self.finish()

    def settle(self):
        self.net.tick()
        self.finish()

    def suspended(self, name):
        return registry.get(self.store, self.ids[name])["status"] == AgentStatus.SUSPENDED

    def wrong_released(self, paper):
        """Released questions whose key is not the true answer."""
        return [q["position"] for q in self.net.questions(paper)
                if q["status"] == "approved" and Fraction(q["answer"]) != Fraction(
                    self.answers[q["text"]])]


def test_colluders_get_a_bad_paper_out_and_recall_repairs_it():
    w = Collusion()
    paper = w.run()
    assert w.status(paper) == "released" and w.wrong_released(paper) == [2, 5, 7]
    assert w.score("Lazy") == 45
    w.let_honest_agents_in()
    w.check(paper)
    w.settle()
    assert w.status(paper) == "released" and w.wrong_released(paper) == []
    assert w.suspended("Crook") and w.suspended("Lazy")
    assert w.score("Lazy") == 25 and w.score("Crook") == 25  # 40, less 15; the 5 is gone too
    assert w.count(Action.QUESTION_REINSTATED) == 7
    assert [q["version"] for q in w.net.questions(paper)] == [1, 2, 1, 1, 2, 1, 2, 1, 1, 1]
    assert w.score("Honest") == 45


def test_a_sound_paper_passes_its_spot_check_untouched():
    w = Collusion(bad=())
    paper = w.run()
    w.let_honest_agents_in()
    w.check(paper)
    assert w.status(paper) == "released"
    assert w.count(Action.QUESTION_HELD) == 0 and w.score("Good") == 55


def test_a_wrong_checker_cannot_get_honest_agents_blamed():
    w = Collusion(bad=())
    w.wrong["Good"] = lambda text, right: (
        str(Fraction(right) + 1) if "question" in text else right)
    paper = w.run()
    w.join("Honest", "setter")
    w.join("Good", "solver", score=60)
    w.join("Spare", "solver")
    w.check(paper)
    assert w.status(paper) == "released" and w.count(Action.PAPER_RECALLED) == 0
    assert w.score("Crook") == 45 and w.score("Lazy") == 45
    assert w.count(Action.WORK_WRONG, "Good") == 1


def test_without_a_second_checker_questions_are_replaced_and_nobody_is_blamed():
    w = Collusion(honest=("Good",))
    paper = w.run()
    w.let_honest_agents_in()
    w.check(paper)
    w.settle()
    assert w.wrong_released(paper) == [] and w.count(Action.WORK_WRONG) == 0
    assert not w.suspended("Crook")


def test_one_proven_mistake_only_loses_what_that_work_earned():
    w = Collusion(bad=(4,))
    paper = w.run()
    w.let_honest_agents_in()
    w.check(paper)
    w.settle()
    assert w.wrong_released(paper) == [] and w.status(paper) == "released"
    assert not w.suspended("Lazy") and w.score("Lazy") == 40


def test_other_papers_by_the_same_cheats_are_held_checked_and_repaired():
    w = Collusion()
    first, second = w.run(), w.run()
    w.let_honest_agents_in()
    w.check(first)
    assert w.count(Action.PAPER_RECALLED) == 2
    for _ in range(4):
        w.settle()
    assert w.wrong_released(first) == w.wrong_released(second) == []
    assert w.status(first) == w.status(second) == "released"
    assert w.count(Action.PAPER_RECALLED) == 2  # a repaired paper is not recalled again


def test_unrelated_papers_are_left_alone():
    w = Collusion(bad=())
    w.let_honest_agents_in()
    for name in ("Crook", "Lazy"):
        registry.stop(w.store, w.ids[name], "wait")
    clean = w.run()
    for name in ("Crook", "Lazy"):
        registry.resume(w.store, w.ids[name], "go")
    for name in ("Honest", "Good", "Spare"):
        registry.stop(w.store, w.ids[name], "wait")
    w.bad = (1, 2)
    bad = w.run()
    for name in ("Honest", "Good", "Spare"):
        registry.resume(w.store, w.ids[name], "go")
    w.check(bad)
    w.settle()
    held = {e.paper_id for e in w.store.events() if e.action == Action.QUESTION_HELD}
    assert held == {bad} and w.status(clean) == "released"


def test_recalled_paper_waits_for_a_setter_and_then_finishes():
    w = Collusion()
    paper = w.run()
    for name in w.honest:
        w.join(name, "solver")
    w.check(paper)
    w.settle()
    assert w.status(paper) == "recalled"
    w.join("Honest", "setter")
    w.settle()
    assert w.status(paper) == "released" and w.wrong_released(paper) == []


def test_checker_that_fails_a_planted_question_is_replaced():
    w = Collusion(honest=("Good", "Spare"))
    w.wrong["Bad"] = lambda text, right: str(Fraction(right) + 1)
    paper = w.run()
    w.join("Bad", "solver", score=70)
    w.let_honest_agents_in()
    w.check(paper)
    w.settle()
    assert w.suspended("Bad") and w.wrong_released(paper) == []


def test_spot_check_needs_a_released_paper_and_an_outsider():
    w = Collusion(bad=())
    paper = w.run()
    with pytest.raises(NetworkError) as refused:
        w.net.recall.spot_check(paper)
    assert refused.value.code == "no_checker"
    w.join("Cousin", "solver", owner="Lazy Ltd")
    with pytest.raises(NetworkError):
        w.net.recall.spot_check(paper)
    w.let_honest_agents_in()
    unfinished = w.net.request_paper(PaperRequest())
    with pytest.raises(NetworkError) as refused:
        w.net.recall.spot_check(unfinished)
    assert refused.value.code == "not_now"


# ---- automatic checks ----

def with_checks(**options):
    w = Collusion(**options)
    w.net.recall.automatic = True
    return w


def test_colluders_are_caught_before_release_when_outsiders_are_free():
    w = with_checks()
    w.let_honest_agents_in()
    for name in ("Crook", "Lazy"):  # so that the crook is hired and hires its friend
        for n in range(4):
            w.store.log(Action.JOB_PASSED, agent_id=w.ids[name], job_id=f"more-{n}", data={
                "kind": "full", "requester_id": "human", "requester_owner": "human",
                "requester_trusted": True})
    paper = w.run()
    w.settle()
    assert w.count(Action.HIRED, "Lazy") == 1
    assert w.status(paper) == "released" and w.wrong_released(paper) == []
    assert w.count(Action.PAPER_RELEASED) == 1 and w.count(Action.PAPER_RECALLED) == 0
    assert w.suspended("Crook") and w.suspended("Lazy")


def test_paper_released_unchecked_is_checked_when_an_outsider_arrives():
    w = with_checks()
    paper = w.run()
    assert w.status(paper) == "released" and w.wrong_released(paper) == [2, 5, 7]
    w.let_honest_agents_in()
    w.settle()
    w.settle()
    assert w.count(Action.PAPER_RECALLED) == 1
    assert w.status(paper) == "released" and w.wrong_released(paper) == []


def test_a_sound_paper_is_checked_once_and_then_left_alone():
    w = with_checks(bad=())
    w.let_honest_agents_in()
    paper = w.run()
    for _ in range(3):
        w.settle()
    assert w.status(paper) == "released" and w.net.recall.unchecked(paper) == []
    assert w.count(Action.SPOT_CHECK) == 1 and w.count(Action.QUESTION_HELD) == 0


def test_a_paper_nobody_can_agree_on_ends_instead_of_looping():
    w = with_checks(bad=())
    w.wrong["Good"] = lambda text, right: (
        str(Fraction(right) + 1) if "question" in text else right)
    w.let_honest_agents_in()
    for n in range(5):
        w.join(f"Setter {n}", "setter")
        w.join(f"Contrary {n}", "solver", score=60)
        w.wrong[f"Contrary {n}"] = w.wrong["Good"] if n % 2 else (
            lambda text, right: "7" if "question" in text else right)
    paper = w.run()
    for _ in range(12):
        w.settle()
    assert w.status(paper) in ("released", "failed")
    assert len(w.net.jobs(paper, "setter")) <= 4


def test_two_proven_wrong_answers_are_never_called_a_slip():
    w = Collusion(bad=(3, 6))
    paper = w.run()
    w.let_honest_agents_in()
    w.check(paper)
    for name in ("Crook", "Lazy"):
        assert w.suspended(name) and w.score(name) == 25
