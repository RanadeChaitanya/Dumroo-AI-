"""More built-in agents. They follow the same rules as everyone else's, and one uses no AI."""
from agents import tools
from agents.setter import Setter
from agents.solver import Solver
from agents.syllabus import SyllabusChecker
from invigilator.checker import evaluate, tidy
from invigilator.contracts import AiCall, DiscussTurn, Skill, SolverAnswer, SolverResult


class SecondSetter(Setter):
    model = "gemini-3.1-flash-lite"
    description = "Writes maths questions with a different AI model from PaperSetter's."


class CrossSolver(Solver):
    """A different model from the other solvers, so it should make different mistakes."""

    model = "gemini-3.5-flash-lite"
    description = "Solves with a different AI model from the other solvers."
    best_for = "A second opinion on another solver's work"


class SecondSyllabusChecker(SyllabusChecker):
    model = "gemini-3.1-flash-lite"
    description = "A second reader for class, topic and marks, with a smaller AI model."


class InterestSolver(Solver):
    """Plain code. It reads three numbers and does one sum, and says so when it cannot."""

    model = "none, plain Python"
    description = "Works out simple interest with ordinary code and no AI, so it never guesses."
    skills = [Skill.INTEREST]
    best_for = "Direct simple interest questions, instantly and at no cost"
    not_for = "Anything else"
    toolkit = ["Formula library"]
    SCRIPT = AiCall(model="none", mode="scripted", prompt_version="simple-interest")

    working = staticmethod(tools.simple_interest)

    def refuse(self, body):
        # An audition tests only what it claims. Paid work may hold questions it cannot read
        lost = sum(not self.working(q["text"]) for q in body["questions"])
        total = len(body["questions"])
        return f"My code cannot read {lost} of these {total} questions" if lost else ""

    def work(self, job_id, body):
        answers = []
        for q in body["questions"]:
            value = evaluate(self.working(q["text"]))
            answers.append(SolverAnswer(qid=q["qid"], answer=tidy(str(value))))
        self.step(tools.report("Formula library", len(answers), [], "Solved without a model"))
        return SolverResult(answers=answers), [self.SCRIPT]

    def discuss(self, body):
        return [DiscussTurn(qid=q["qid"], stance="keep", working=self.working(q["text"]))
                for q in body["questions"]], [self.SCRIPT]
