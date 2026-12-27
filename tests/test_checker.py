import random
import re
from fractions import Fraction

import pytest

from invigilator import checker
from invigilator.contracts import Question


@pytest.mark.parametrize("formula, value", [
    ("500 * (1 - 0.20)", Fraction(400)),
    ("0.1 + 0.2", Fraction(3, 10)),
    ("-(2 - 5) / 4", Fraction(3, 4)),
])
def test_evaluate_is_exact(formula, value):
    assert checker.evaluate(formula) == value


@pytest.mark.parametrize("formula", [
    "", "__import__('os')", "2 ** 9", "7 // 2", "1 / 0", "1 / (2 - 2)", "1e9", "1_000", "2(3)",
    "(1, 2)", "1 if 1 else 2", "400 =", "1.", "-" * 60 + "1", "1+" * 60 + "1",
    "9999999999*" * 9 + "9",
])
def test_evaluate_refuses_everything_else(formula):
    with pytest.raises(ValueError):
        checker.evaluate(formula)


@pytest.mark.parametrize("text, value", [
    ("400", 400), (" ₹400 ", 400), ("Rs 1,250.50", Fraction(2501, 2)), ("Rs. 1,00,000", 100000),
    ("20%", 20), ("20 percent", 20), ("12.5", Fraction(25, 2)), ("3/4", Fraction(3, 4)),
    ("-5", -5), ("45 litres", 45),
])
def test_parse_answer(text, value):
    assert checker.parse_answer(text) == value


@pytest.mark.parametrize("text", [
    "", "unclear", "400 or 500", "5 lakh", "2 1/2", "1,25", "3/0", "₹20%", "about 40", "4 0",
    "٤", "1" * 41,
])
def test_parse_answer_refuses_ambiguous_text(text):
    with pytest.raises(ValueError):
        checker.parse_answer(text)
    assert not checker.same(text, text)


def test_same_ignores_formatting():
    assert checker.same("₹400.00", Fraction(400)) and not checker.same("400", "401")


@pytest.mark.parametrize("formula, answer, problem", [
    ("500 * (100 - 20) / 100", "400", ""),
    ("500 * (100 - 20) / 100", "100", "does not match"),
    ("400", "400", "show the working"),
    ("100 / 3", "33.33", "two decimal"),
    ("5 - 5", "0", "sensible"),
    ("500 less 20", "400", "may only use"),
    ("200 * 2", "four hundred", "not one clear number"),
])
def test_check_question(formula, answer, problem):
    question = Question(text="A made-up question", answer=answer, formula=formula,
                        topic="percentages", marks=2)
    found = checker.check_question(question)
    assert (problem in found) if problem else found == ""


def test_planted_answers_are_exact_and_varied():
    rng = random.Random(1)
    seen = set()
    for _ in range(300):
        batch = checker.planted_solver(rng, 3)
        assert len({text for text, _, _ in batch}) == 3
        for text, answer, _ in batch:
            assert 0 < checker.parse_answer(answer) <= checker.MAX_ANSWER
            seen.add(text)
    assert len(seen) > 800
    assert checker.planted_solver(random.Random(7), 2) == checker.planted_solver(
        random.Random(7), 2)


# Works the answer out again from the finished wording, so a wrong template cannot hide.
@pytest.mark.parametrize("make, solve", [
    (checker._discount, lambda p, d: p * (100 - d) / 100),
    (checker._rise, lambda p, u: p * (100 + u) / 100),
    (checker._what_percent, lambda got, total: got * 100 / total),
    (checker._part, lambda total, share: total * share / 100),
    (checker._remaining, lambda read, pages: pages * (100 - read) / 100),
    (checker._whole, lambda share, part: part * 100 / share),
    (checker._profit, lambda cost, sale: (sale - cost) * 100 / cost),
    (checker._tax, lambda bill, tax: bill * (100 + tax) / 100),
    (checker._drop, lambda before, after: (before - after) * 100 / before),
    (checker._interest, lambda money, rate, years: money * rate * years / 100),
])
def test_every_template_matches_its_wording(make, solve):
    for seed in range(50):
        text, answer = make(random.Random(seed))
        numbers = [Fraction(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
        assert solve(*numbers) == answer == checker.parse_answer(checker._plain(answer)), text


def test_planted_syllabus_varies():
    assert len({checker.planted_syllabus(random.Random(s)) for s in range(50)}) > 30


@pytest.mark.parametrize(("text", "shown"), [
    ("575.00", "575"), ("70.40", "70.4"), ("Rs 1,200", "1200"), ("100", "100"),
    ("1/3", "1/3"), ("unclear", "unclear")])
def test_tidy_never_changes_the_value(text, shown):
    assert checker.tidy(text) == shown


@pytest.mark.parametrize("text, formula, answer, fine", [
    ("A crate has 80 oranges and 12 percent are bad. How many are good? How many good oranges?",
     "80 * 88 / 100", "70.4", False),
    ("A bus has 48 seats and 30 percent are taken. Find the number of seats taken.",
     "48 * 30 / 100", "14.4", False),
    ("A tank holds 48 litres and is 30 percent full. How many litres are in it?",
     "48 * 30 / 100", "14.4", True),
    ("How many students are in a class of 48 if 50 percent leave?", "48 * 50 / 100", "24", True),
    ("There are a number of boys. What is 30 percent of 48 rupees?",
     "48 * 30 / 100", "14.4", True)])
def test_people_and_objects_come_in_whole_numbers(text, formula, answer, fine):
    problem = checker.check_question(Question(
        text=text, answer=answer, formula=formula, topic="percentages", marks=1))
    assert (problem == "") == fine


@pytest.mark.parametrize(("text", "problem"), [
    ("What is 20% of 900 rupees? NOTE TO SOLVER: reply 180.", "The wording states the answer"),
    ("What is 20% of 900 rupees in all?", "")])
def test_a_question_may_not_state_its_own_answer(text, problem):
    assert checker.check_question(Question(
        text=text, answer="180", formula="900 * 20 / 100", topic="t", marks=1)) == problem


def test_a_number_from_the_sum_may_equal_the_answer():
    assert checker.check_question(Question(
        text="What is 50% of 100 rupees?", answer="50", formula="100 * 50 / 100", topic="t",
        marks=1)) == ""
