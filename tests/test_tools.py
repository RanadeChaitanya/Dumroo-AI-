"""The agents' own tools, checked without any AI."""
import pytest

from agents import tools
from agents.solver import Solver
from agents.syllabus import SyllabusChecker
from invigilator import checker
from invigilator.contracts import DiscussTurn, Question
from tests.test_agents import PAPER, make, message, reply_with


def question(text="What is 10% of 50 rupees?", answer="5", formula="50 * 10 / 100"):
    return Question(text=text, answer=answer, formula=formula, topic="percentages", marks=1)


def test_the_calculator_corrects_a_key_that_does_not_follow_from_its_formula():
    fixed, step = tools.calculator([question(), question(answer="6"), question(formula="10 /")])
    assert [q.answer for q in fixed] == ["5", "5", "5"]
    assert (step.checked, step.flagged) == (3, 2) and "corrected to 5" in step.items[0]


def test_the_similarity_scan_ignores_numbers():
    same = "Asha buys a bag for {} rupees and sells it at a profit. Find the profit."
    step = tools.similarity_scan([same.format(100), "What is 5% of 80?", same.format(200)])
    assert step.items == ["Questions 1 and 3 are nearly the same"]


def test_the_syllabus_lookup_knows_what_each_class_is_taught():
    assert tools.syllabus_lookup(["simple interest"], 6).flagged == 1
    assert tools.syllabus_lookup(["simple interest"], 8).flagged == 0


@pytest.mark.parametrize(("text", "unit"), [
    ("Find the simple interest in rupees on ₹900 at 5% a year for 2 years.", "rupees"),
    ("He sold it for 3000 rupees. What is his profit percentage?", "percent"),
    ("In a school of 80 students, 25% walk. How many students walk?", "count"),
    ("At 5% a year, how many years does it take?", "years"),
    ("If 5% of a number is 20, what is the number?", "number")])
def test_units_are_read_from_what_is_asked(text, unit):
    assert checker.unit_of(text) == unit


def test_marks_and_scope():
    assert tools.marks_guide({"Q1": 5, "Q2": 1}, {"Q1": 1, "Q2": 1}).items == [
        "Q1: 5 marks for 1 step"]
    beyond, _ = tools.scope_scan({"Q1": "Find the determinant of it.", "Q2": "Find 5% of 80."})
    assert beyond == {"Q1"}


def test_the_workings_of_both_sides_are_compared():
    step = tools.compare_workings(
        [{"qid": "D1", "other_working": "2 * 3"}],
        [DiscussTurn(qid="D1", stance="change", working="2 * 4")])
    assert step.flagged == 1


def test_a_solver_trusts_its_tools_over_its_model(monkeypatch):
    """The tools change what is handed in. They are not only for show."""
    worker, server = make(Solver)
    reply_with(monkeypatch, {"answers": [{"qid": "Q1", "answer": "91"},
                                         {"qid": "Q2", "answer": "14.4"}]})
    worker.handle(message("JOB_OFFER", {"questions": [
        {"qid": "Q1", "text": "Find the simple interest in rupees on ₹900 at 5% a year for"
                              " 2 years."},
        {"qid": "Q2", "text": "A bus has 48 seats and 30% are free. How many seats are free?"}]}))
    assert [a["answer"] for a in server.sent[-1].body["result"]["answers"]] == ["90", "unclear"]
    names = [e.body.get("name") for e in server.aside]
    assert names == [None, "Solve questions", "Formula library", "Unit check"]


def test_a_syllabus_checker_overrules_its_model_only_for_higher_maths(monkeypatch):
    worker, server = make(SyllabusChecker)
    reply_with(monkeypatch, {"reviews": [{"qid": q, "suitable": True, "reason": "ok"}
                                         for q in ("Q1", "Q2")]})
    worker.handle(message("JOB_OFFER", {**PAPER, "questions": [
        {"qid": "Q1", "text": "Find the complex roots of it.", "marks": 2},
        {"qid": "Q2", "text": "What is 5% of 80?", "marks": 1}]}))
    assert [r["suitable"] for r in server.sent[-1].body["result"]["reviews"]] == [False, True]
