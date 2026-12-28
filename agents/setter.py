"""Writes the paper, then finds and hires its own partners."""
import logging
import re

from pydantic import BaseModel

from agents import tools
from agents.base import Agent, Refused
from invigilator import career, checker
from invigilator.contracts import (
    AiCall,
    Ground,
    MessageType,
    PartnerChoice,
    PartnerRequest,
    Role,
    SetterResult,
    Skill,
)
from invigilator.llm import LlmError

WAIT_SECONDS = 2
MAX_SEARCHES = 15
MAX_PARTS, WORTH_SPLITTING = 3, 4  # a part needs enough questions to be worth a hire
KEEP = ("topic", "school_class", "count", "skills", "notes")  # notes: a teacher's wishes
# "candidate A" or "candidates B and C"
LETTERS = re.compile(r"(?:\b(?:[Cc]andidate|[Aa]gent)s? |(?<=\bthan )|(?<=\bfor ))"
                     r"[ABC]\b(?:(?:, and|,| and| or) [ABC]\b)*")
ROLE_NAMES = {Role.SOLVER: "solver", Role.SYLLABUS: "syllabus checker"}

log = logging.getLogger("agent")


class Pick(BaseModel):
    agent_id: str
    reason: str
    grounds: list[Ground] = []


class Setter(Agent):
    role = Role.SETTER
    model = "gemini-3.5-flash-lite"
    description = "Writes word problems with worked formulas, then finds partners to check them."
    skills = [*Skill, "question writing"]
    best_for = "Short maths papers with number answers"
    not_for = "Approving its own work"
    toolkit = ["Calculator", "Similarity scan", "Syllabus lookup", "Unit reader"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.papers: dict[str, dict] = {}  # open jobs
        self.searches: dict[tuple, int] = {}  # tries for each job, role and part
        self.grounds: list[Ground] = []  # for the hire being made

    def work(self, job_id, body):
        self.papers[job_id] = {key: body[key] for key in KEEP if key in body}
        if body.get("rewrite"):  # taking over a paper that is partly done
            return self.rewrite(job_id, body["rewrite"])
        paper = self.papers[job_id]
        reply, call = self.ask("setter+brief" if "skills" in paper else "setter", paper,
                               SetterResult)
        return self.review(reply, paper), [call]

    def review(self, draft: SetterResult, paper: dict) -> SetterResult:
        """Check its own draft with tools before anybody else sees it."""
        questions, sums = tools.calculator(draft.questions)
        self.step(sums)
        self.step(tools.similarity_scan([q.text for q in questions]))
        self.step(tools.syllabus_lookup([q.topic for q in questions], paper["school_class"]))
        return SetterResult(questions=questions)

    def on_query(self, job_id, body):
        """Another agent asks about these questions. Code answers, so no AI reads its message."""
        read = ((lambda q: checker.unit_of(q["text"])) if body["about"] == "answer_unit"
                else (lambda q: min(20, checker.step_count(q["formula"]))))
        self.send(MessageType.ANSWER, {
            "query_id": body["query_id"],
            "values": {q["ref"]: read(q) for q in body["questions"]}}, job_id)

    def rewrite(self, job_id: str, questions: list[dict]) -> tuple[SetterResult, list[AiCall]]:
        paper = self.papers[job_id]
        data = {key: value for key, value in paper.items() if key != "count"}
        data["questions"] = [{"text": q["text"], "problem": q["problem"]} for q in questions]
        reply, call = self.ask("rewrite+brief" if "skills" in paper else "rewrite", data,
                               SetterResult)
        return self.review(reply, paper), [call]

    def on_verdict(self, job_id, body):
        if body["next"] == "find_partners":
            for role in body["roles"]:
                for part in self.split(body) if role == Role.SOLVER else [()]:
                    self.searches.pop((job_id, role, part), None)
                    self.find(job_id, role, part)
        elif body["next"] == "rewrite":
            self.send_result(job_id, *self.rewrite(job_id, body["questions"]))
        else:
            self.papers.pop(job_id, None)
            super().on_verdict(job_id, body)

    def give_up(self, job_id, reason):
        self.papers.pop(job_id, None)
        super().give_up(job_id, reason)

    def split(self, body: dict) -> list[tuple]:
        """Decide whether one solver does it all or each skill goes to a specialist."""
        skills = sorted(body.get("by_skill", {}).items(), key=lambda item: -item[1])
        if len(skills) < 2 or sum(count for _, count in skills) < WORTH_SPLITTING:
            return [()]
        parts = [(skill,) for skill, _ in skills]
        parts[MAX_PARTS - 1:] = [sum(parts[MAX_PARTS - 1:], ())] if len(parts) >= MAX_PARTS else []
        log.info("Splitting the solving into %d parts: %s", len(parts), parts)
        return parts

    def find(self, job_id: str, role: str, part: tuple = ()) -> None:
        tries = self.searches[job_id, role, part] = self.searches.get((job_id, role, part), 0) + 1
        if tries > MAX_SEARCHES:
            self.give_up(job_id, f"No eligible {role} could be hired")
            return
        if tries > 1:
            self.sleep(WAIT_SECONDS)
        paper = self.papers[job_id]
        try:
            self.send(MessageType.FIND_PARTNER, PartnerRequest(
                role=role, skill=paper["topic"], school_class=paper["school_class"],
                part=list(part)).model_dump(mode="json"), job_id)
        except Refused as error:
            if error.code != "not_needed":  # someone has taken it meanwhile
                raise

    def on_shortlist(self, job_id, body):
        role, candidates = body["role"], body["candidates"]
        part = tuple(body.get("part", ()))
        if job_id not in self.papers:
            return
        if not candidates:
            log.info("No eligible %s yet", role)
            self.find(job_id, role, part)
            return
        self.grounds = []
        chosen, reason, calls = self.choose(job_id, role, candidates)
        log.info("Hiring %s: %s", chosen["name"], reason)
        choice = PartnerChoice(request_id=body["request_id"], agent_id=chosen["agent_id"],
                               reason=reason[:600], grounds=self.grounds, ai_calls=calls)
        try:
            self.send(MessageType.JOB_OFFER, choice.model_dump(mode="json"), job_id,
                      recipient=chosen["agent_id"])
        except Refused as error:
            if error.code == "agent_blocked":  # this agent was stopped, not the partner
                raise
            log.warning("Could not hire %s (%s)", chosen["name"], error)
            self.find(job_id, role, part)

    def choose(self, job_id: str, role: str,
               candidates: list[dict]) -> tuple[dict, str, list[AiCall]]:
        """Return the candidate to hire, the reason, and any AI calls made."""
        if len(candidates) == 1:
            return candidates[0], f"It was the only {ROLE_NAMES[role]} that could take the job.", []
        recorded = all("record" in c for c in candidates)
        if recorded:  # read their work histories first, and settle clear cases on those alone
            best = max(candidates, key=lambda c: (c["record"]["fit"], c["proven"]["score"]))
            ahead = [c for c in candidates
                     if c["record"]["fit"] >= best["record"]["fit"] - career.CLOSE]
            self.step(tools.read_histories(candidates))
            if len(ahead) == 1 or self.mode == "replay":
                return best, career.because(candidates, best["agent_id"]), []
            everyone, candidates = candidates, ahead
        if self.mode != "live":
            # Agent IDs change every run, so the server's order would too and replay would miss
            candidates = sorted(candidates, key=lambda c: c["name"])
        named = dict(zip("ABC", candidates, strict=False))
        paper = self.papers[job_id]
        job = {"role": role, "topic": paper["topic"], "school_class": paper["school_class"]}
        # Only measured facts. Even the name is left out, because its owner wrote it
        shown = [{"agent_id": letter, "proven": c["proven"], "skills": c["skills"]}
                 for letter, c in named.items()]
        if recorded:
            for facts, c in zip(shown, named.values(), strict=True):
                facts["history"] = c["record"]
        if self.mode == "live":  # timings change every run, so a saved reply would never match
            for facts, c in zip(shown, named.values(), strict=True):
                facts["seconds"] = c["seconds"]
        try:
            pick, call = self.ask("choose_partner+history" if recorded else "choose_partner",
                                  {"job": job, "candidates": shown}, Pick)
        except LlmError as error:
            calls = [error.call]
            problem = ("replay has no saved AI choice for this shortlist" if self.mode == "replay"
                       else "my AI model gave no usable reply")
        else:
            if pick.agent_id in named and pick.reason.strip():
                # The AI knows them only as A, B and C. People need the names
                reason = re.sub(LETTERS,
                                lambda found: re.sub(
                                    r"\b[ABC]\b", lambda m: named.get(m[0], {"name": m[0]})["name"],
                                    re.sub(r"^\w{3,} ", "", found[0])), pick.reason.strip())
                self.grounds = pick.grounds[:6]
                if recorded:
                    reason = (f"{career.because(everyone, named[pick.agent_id]['agent_id'])}."
                              f" It was close, so {self.claim.name} weighed them up: {reason}")
                return named[pick.agent_id], reason, [call]
            calls, problem = [call], "my AI model did not name a listed agent"
        if recorded:
            return best, career.because(everyone, best["agent_id"]), calls
        best = max(candidates, key=lambda c: c["proven"]["score"])
        return best, f"Highest proven score, {best['proven']['score']}, because {problem}.", calls
