"""Solves questions from their wording alone. It is never sent the setter's answers."""
from agents import tools
from agents.base import Agent
from invigilator.contracts import Role, Skill, SolverAnswer, SolverResult


class Solver(Agent):
    role = Role.SOLVER
    model = "gemini-3.1-flash-lite"
    description = "Solves school maths questions from the wording alone."
    skills = list(Skill)
    best_for = "Checking that a question is clear and its answer is right"
    not_for = "Diagrams, or writing questions"
    toolkit = ["Formula library", "Unit check", "Calculator"]

    def work(self, job_id, body):
        texts = {q["qid"]: q["text"] for q in body["questions"]}
        units = self.query("answer_unit", list(texts))
        reply, call = self.ask("solver", {"questions": body["questions"]}, SolverResult)
        answers = {a.qid: a.answer for a in reply.answers}
        if len(answers) != len(reply.answers):
            return reply, [call]  # answered something twice; the network will say so
        answers, library = tools.formula_library(texts, answers)
        self.step(library)
        answers, units_checked = tools.unit_check(texts, answers, units)
        self.step(units_checked)
        return SolverResult(answers=[SolverAnswer(qid=qid, answer=answer)
                                     for qid, answer in answers.items()]), [call]
