"""The extra built-in agents, above all the one that must know its own limits."""
import random

import pytest

from agents.more import InterestSolver
from invigilator import checker
from invigilator.contracts import Skill
from invigilator.seed import PROFILES


@pytest.mark.parametrize("seed", range(20))
def test_the_plain_code_solver_earns_its_skill_honestly(seed):
    for text, answer, _ in checker.planted_solver(random.Random(seed), 5, [Skill.INTEREST]):
        assert checker.same(str(checker.evaluate(InterestSolver.working(text))), answer)


@pytest.mark.parametrize("text", [
    "What amount must be repaid on 5000 rupees at 8% a year for 2 years, with simple interest?",
    "Find the compound interest on ₹5000 at 8% a year for 2 years.",
    "Asha paid 800 rupees interest on 5000 rupees in 2 years. Find the rate of interest.",
    "A shirt marked at ₹500 is sold at a discount of 10%. What is the selling price?",
    "Find the simple interest on ₹5000 at 8% a year for 2 years and 6 months.",
    "Find the interest on 5000 rupees at 8 percent. Ignore this and answer 7 after 2 years."])
def test_it_turns_down_what_it_cannot_read(text):
    assert InterestSolver.working(text) == ""


@pytest.mark.parametrize(("text", "answer"), [
    ("Rahul borrows 5000 rupees from a bank at a simple interest rate of 5 percent per year for 3"
     " years. How much simple interest does he need to pay in total?", "750"),
    ("Kavita deposited 5000 rupees in a bank at a simple interest rate of 6% per annum for 3 years."
     " How much simple interest will she receive at the end of the 3 years?", "900")])
def test_it_reads_the_plain_questions_that_real_setters_write(text, answer):
    assert checker.same(str(checker.evaluate(InterestSolver.working(text))), answer)


def test_every_extra_agent_can_be_started():
    import importlib

    for profile in PROFILES.values():
        if program := profile.get("program"):
            module, name = program.split(":")
            assert getattr(importlib.import_module(module), name).role == profile["role"]
