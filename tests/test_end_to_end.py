"""The whole thing: real server, separate agent programs, saved AI replies, no key."""
from invigilator.launcher import Session


def test_demo_paper_is_released_in_replay(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with Session() as session:
        paper_id = session.operator.post("/api/papers")["paper_id"]
        from invigilator.__main__ import follow
        paper = follow(session, paper_id, 60)
        assert paper["status"] == "released", session.logs()
        assert len({paper["team"][r] for r in ("setter", "solver", "syllabus")}) == 3
