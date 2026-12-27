"""Saves everything that happened to one paper, one JSON object per line."""
import json
from pathlib import Path

from invigilator.launcher import Operator


def export(operator: Operator, paper_id: str, out: Path) -> int:
    """Return the number of lines written."""
    paper = operator.get("/api/state", paper=paper_id)["paper"]
    if paper is None or paper["paper_id"] != paper_id:  # the server falls back to the newest
        raise ValueError(f"There is no paper called {paper_id}")
    lines = [{"type": "paper", **{k: v for k, v in paper.items() if k != "questions"}}]
    lines += [{"type": "question", **q} for q in paper["questions"]]
    after, calls = -1, {}
    while page := operator.get("/api/state", after=after, paper=paper_id)["events"]:
        after = page[-1]["seq"]
        lines += [{"type": "event", **e} for e in page if e["paper_id"] == paper_id]
    for question in paper["questions"]:
        trace = operator.get(f"/api/questions/{question['question_id']}/trace")
        calls |= {call["id"]: call for call in trace["ai_calls"]}
    lines += [{"type": "ai_call", **calls[key]} for key in sorted(calls)]
    out.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines),
                   encoding="utf-8", newline="\n")
    return len(lines)
