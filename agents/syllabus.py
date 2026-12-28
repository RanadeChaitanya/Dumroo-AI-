"""Checks that questions suit the class and topic."""
from agents import tools
from agents.base import Agent
from invigilator.contracts import Role, Skill, SyllabusResult


class SyllabusChecker(Agent):
    role = Role.SYLLABUS
    model = "gemini-3.5-flash-lite"
    description = "Checks that maths questions fit the class, topic and marks."
    skills = [*Skill, "school syllabus"]
    best_for = "Spotting questions that are off the topic or too advanced"
    not_for = "Checking whether answers are correct"
    toolkit = ["Syllabus lookup", "Scope scan", "Readability", "Marks guide"]

    def work(self, job_id, body):
        data = {key: body[key] for key in ("topic", "school_class", "questions")}
        texts = {q["qid"]: q["text"] for q in body["questions"]}
        beyond: set[str] = set()
        if texts:
            steps = self.query("working_steps", list(texts))
            beyond, scan = tools.scope_scan(texts)
            self.step(scan)
            self.step(tools.readability(texts))
            self.step(tools.marks_guide({q["qid"]: q["marks"] for q in body["questions"]}, steps))
        reply, call = self.ask("syllabus", data, SyllabusResult)
        # The scan only ever overrules a yes, and only for words that no Class 10 paper uses
        reviews = [r.model_copy(update={"suitable": False, "reason": "Uses higher mathematics"})
                   if r.suitable and r.qid in beyond else r for r in reply.reviews]
        return SyllabusResult(reviews=reviews), [call]
