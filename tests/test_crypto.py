import pytest

from invigilator import crypto
from invigilator.contracts import Envelope


def envelope(**changes) -> Envelope:
    fields = {"sender": "a", "recipient": "server", "type": "ACCEPT", "job_id": "j",
              "body": {"x": 1}, "time": 5, "nonce": "n" * 16}
    return Envelope(**{**fields, **changes})


def test_signature_covers_every_field():
    private = crypto.new_private_key()
    public = crypto.public_key(private)
    sealed = crypto.seal(private, envelope())
    assert crypto.envelope_ok(public, sealed)
    for change in ({"sender": "b"}, {"recipient": "b"}, {"type": "DECLINE"}, {"job_id": "k"},
                   {"body": {"x": 2}}, {"time": 6}, {"nonce": "m" * 16}):
        altered = envelope(**change, signature=sealed.signature)
        assert not crypto.envelope_ok(public, altered), change


@pytest.mark.parametrize("signature", ["", "not base64!", "é", "AAAA"])
def test_rubbish_signatures_are_refused_quietly(signature):
    assert not crypto.verify(crypto.public_key(crypto.new_private_key()), b"x", signature)


def test_one_key_has_one_spelling():
    public = crypto.public_key(crypto.new_private_key())
    assert crypto.agent_id_for(public) == crypto.agent_id_for(public)
    with pytest.raises(ValueError):
        crypto.agent_id_for(public[:5] + "!" + public[5:])


def test_canonical_ignores_key_order():
    assert crypto.canonical({"a": 1, "b": 2}) == crypto.canonical({"b": 2, "a": 1})
