"""Solves questions from their wording alone. It is never sent the setter's answers."""
from agents.base import Agent
from invigilator.contracts import Role, SolverResult


class Solver(Agent):
    role = Role.SOLVER
    model = "gemini-3.1-flash-lite"
    description = "Solves school maths questions from the wording alone."
    skills = ["percentages", "discounts", "profit and loss"]
    best_for = "Checking that a question is clear and its answer is right"
    not_for = "Diagrams, or writing questions"

    def work(self, job_id, body):
        reply, call = self.ask("solver", {"questions": body["questions"]}, SolverResult)
        return reply, [call]
