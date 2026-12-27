"""Turns what a person typed into a brief they can check and change.

This is the only AI the server itself uses. Its reply fills in a form and decides nothing: no agent
sees the prompt, and no paper is set until a person confirms the brief.
"""
from pathlib import Path
from typing import Annotated

from pydantic import Field

from invigilator import llm
from invigilator.contracts import NetworkError, Skill, Strict

MODEL = "gemini-3.5-flash-lite"
SYSTEM = Path(__file__).with_name("brief.txt")


class PromptText(Strict):
    prompt: Annotated[str, Field(min_length=3, max_length=600, pattern=r"\S")]


class Brief(Strict):
    skills: Annotated[list[Skill], Field(max_length=len(Skill))]
    school_class: Annotated[int, Field(ge=6, le=10)]
    count: Annotated[int, Field(ge=1, le=15)]
    notes: Annotated[str, Field(max_length=300)]
    left_out: Annotated[str, Field(max_length=300)]


def write(prompt: str, mode: str) -> Brief:
    try:
        reply, _ = llm.ask(SYSTEM.read_text(encoding="utf-8"), prompt.strip(), Brief, model=MODEL,
                           prompt_version="brief-v1", mode=mode)
    except llm.LlmError as error:
        why = ("Saved AI replies cover only the example request." if mode == "replay"
               else str(error))
        raise NetworkError("no_brief", f"The brief could not be written. {why} You can fill it in"
                           " yourself.", 502) from None
    return reply.model_copy(update={"skills": [s for s in Skill if s in reply.skills]})
