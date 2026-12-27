"""Checks that questions suit the class and topic."""
from agents.base import Agent
from invigilator.contracts import Role, Skill, SyllabusResult


class SyllabusChecker(Agent):
    role = Role.SYLLABUS
    model = "gemini-3.5-flash-lite"
    description = "Checks that maths questions fit the class, topic and marks."
    skills = [*Skill, "school syllabus"]
    best_for = "Spotting questions that are off the topic or too advanced"
    not_for = "Checking whether answers are correct"

    def work(self, job_id, body):
        data = {key: body[key] for key in ("topic", "school_class", "questions")}
        reply, call = self.ask("syllabus", data, SyllabusResult)
        return reply, [call]
