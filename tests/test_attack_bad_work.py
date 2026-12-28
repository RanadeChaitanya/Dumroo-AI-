import random

import pytest

from attacks import bad_work, common
from invigilator import checker


@pytest.mark.parametrize(("text", "answer"), [
    ("A shirt costs ₹500 and is 20% off. What is the price?", "100"),
    ("Out of 40 students, 28 came by bus. What percentage did not?", "11.2"),
    ("What is a percentage?", "1"),
])
def test_guesses_are_clear_numbers(text, answer):
    assert bad_work.guess(text) == answer and checker.parses(answer)


def test_guessing_is_usually_but_not_always_wrong():
    rng = random.Random(1)
    planted = [q for _ in range(50) for q in checker.planted_solver(rng, 10)]
    wrong = sum(not checker.same(bad_work.guess(text), answer) for text, answer, _ in planted)
    assert 0.6 < wrong / len(planted) < 1


def test_an_attack_that_never_ran_is_not_called_blocked():
    report = common.make_report("x", "X", tried=[], response=[], before=90, after=90,
                                status="active", got_through=None, of=10, explanation="")
    assert report.outcome == common.NOT_TESTED


def test_caught_and_replaced_in_replay(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    report = common.run("bad-work", mode="replay")
    said = " ".join(report.response)
    assert report.outcome == common.BLOCKED
    # One of its guesses matched a planted question, so it is penalised but not suspended
    assert (report.score_before, report.score_after, report.status_after) == (90, 65, "active")
    assert "until it has passed a small job" in report.explanation
    assert "hired LazySolver" in said and "The paper is released" in said
