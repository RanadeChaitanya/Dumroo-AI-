import start


def test_it_knows_when_a_key_is_missing():
    assert start.has_key("# mine\nGEMINI_API_KEY=abc\n")
    assert not start.has_key("GEMINI_API_KEY=\nOTHER=abc\n")
    assert not start.has_key("")


def test_a_pasted_key_is_added_to_what_is_already_there(tmp_path, monkeypatch):
    file = tmp_path / ".env"
    file.write_text("GEMINI_API_KEY=", encoding="utf-8")
    monkeypatch.setattr(start, "ENV_FILE", file)
    monkeypatch.setattr(start.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(start.getpass, "getpass", lambda _: " made-up-key ")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    start.ask_for_key()
    assert start.has_key()

    from invigilator import llm

    monkeypatch.setattr(llm, "ENV_FILE", file)
    assert llm._read_key() == "made-up-key"
