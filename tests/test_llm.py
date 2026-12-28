import json

import httpx
import pytest

from invigilator import llm
from invigilator.contracts import SolverResult

KEY = "dummy-key-for-tests"
GOOD = '{"answers": [{"qid": "q1", "answer": "400"}]}'


def gemini(text):
    return httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": text}]}}],
        "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 5,
                          "thoughtsTokenCount": 2}})


@pytest.fixture
def network(monkeypatch, tmp_path):
    """Answer requests from a list. Returns the list and the requests seen."""
    replies, seen = [], []

    def handle(request):
        seen.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(llm, "FIXTURES", tmp_path / "llm")
    monkeypatch.setattr(llm, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    return replies, seen


def ask(mode, user="{}"):
    return llm.ask("Solve.", user, SolverResult, model="m", prompt_version="solver-1", mode=mode)


def test_record_then_replay_without_network_or_key(network, monkeypatch):
    replies, seen = network
    replies.append(gemini(GOOD))
    recorded, call = ask("record")
    assert (call.tokens_in, call.tokens_out) == (11, 7)
    assert json.loads(seen[0].content)["generationConfig"]["responseJsonSchema"]
    [fixture] = llm.FIXTURES.iterdir()
    assert KEY not in fixture.read_text(encoding="utf-8")

    monkeypatch.delenv("GEMINI_API_KEY")
    replayed, call = ask("replay")
    assert replayed == recorded and call.mode == "replay" and len(seen) == 1
    with pytest.raises(llm.LlmError, match="No saved reply"):
        ask("replay", user="something new")
    assert len(seen) == 1


def test_live_saves_nothing(network):
    network[0].append(gemini(GOOD))
    ask("live")
    assert not llm.FIXTURES.exists()


def test_retries_busy_and_broken_connections(network):
    replies, seen = network
    replies += [httpx.Response(429), httpx.ConnectError("down"), gemini(GOOD)]
    ask("live")
    assert len(seen) == 3


def test_gives_up_after_three_tries(network):
    replies, seen = network
    replies += [httpx.Response(503)] * 3
    with pytest.raises(llm.LlmError, match="503"):
        ask("live")
    assert len(seen) == 3


def test_refusal_is_not_retried_and_never_shows_the_key(network):
    replies, seen = network
    replies.append(httpx.Response(400, text=f"bad key {KEY}"))
    with pytest.raises(llm.LlmError) as caught:
        ask("live")
    assert len(seen) == 1
    assert KEY not in str(caught.value) + caught.value.call.error


@pytest.mark.parametrize("reply", [
    gemini("not json"), gemini('{"answers": []}'), httpx.Response(200, json={"candidates": []}),
])
def test_unusable_replies_are_errors_and_not_saved(network, reply):
    network[0].append(reply)
    with pytest.raises(llm.LlmError):
        ask("record")
    assert not llm.FIXTURES.exists()


def test_key_from_env_file_and_bad_keys(network, monkeypatch):
    replies, seen = network
    monkeypatch.delenv("GEMINI_API_KEY")
    llm.ENV_FILE.write_text('GEMINI_API_KEY = "from-file"\n', encoding="utf-8-sig")
    replies.append(gemini(GOOD))
    ask("live")
    assert seen[0].headers["x-goog-api-key"] == "from-file"
    for bad in ("", "two words"):
        llm.ENV_FILE.write_text(f"GEMINI_API_KEY={bad}\n", encoding="utf-8")
        with pytest.raises(llm.LlmError, match="No usable"):
            ask("live")


def test_unknown_mode(network):
    with pytest.raises(ValueError):
        ask("offline")


def test_recording_again_keeps_the_saved_reply(network):
    replies, seen = network
    replies += [gemini(GOOD), gemini(GOOD.replace("400", "500"))]
    first, _ = ask("record")
    again, _ = ask("record")
    assert again == first and len(seen) == 1


def test_replay_joins_saved_replies_when_only_the_batch_is_new(network):
    def batch(*questions):
        return json.dumps({"questions": [{"qid": q, "text": t} for q, t in questions]})

    replies, seen = network
    replies += [gemini('{"answers": [{"qid": "a", "answer": "4"}, {"qid": "b", "answer": "9"}]}'),
                gemini('{"answers": [{"qid": "a", "answer": "7"}]}')]
    ask("record", batch(("a", "2+2"), ("b", "3*3")))
    ask("record", batch(("a", "3+4")))
    reply, call = ask("replay", batch(("x", "3+4"), ("y", "2+2")))
    assert {a.qid: a.answer for a in reply.answers} == {"x": "7", "y": "4"}
    assert (call.tokens_in, call.latency_ms) == (0, 0)  # no single call was like this one
    with pytest.raises(llm.LlmError, match="No saved reply"):  # one unknown question is enough
        ask("replay", batch(("x", "3+4"), ("y", "5+5")))
    assert len(seen) == 2
