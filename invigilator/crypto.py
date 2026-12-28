"""Ed25519 keys and signatures. Keys and signatures travel as base64url text."""
import base64
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from invigilator.contracts import Envelope, Receipt

# Keeps a message signature from ever being valid as a join signature, and the reverse
MESSAGE_PREFIX = b"invigilator-message:"
RECEIPT_PREFIX = b"invigilator-receipt:"
REPLY_PREFIX = b"invigilator-reply:"
ROLL_PREFIX = b"invigilator-next-key:"


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode()


def _decode(text: str) -> bytes:
    raw = base64.urlsafe_b64decode(text.encode("ascii"))
    if _encode(raw) != text:  # one key must have one spelling, or it could join twice
        raise ValueError("not canonical base64url")
    return raw


def new_private_key() -> str:
    return _encode(Ed25519PrivateKey.generate().private_bytes_raw())


def public_key(private: str) -> str:
    key = Ed25519PrivateKey.from_private_bytes(_decode(private))
    return _encode(key.public_key().public_bytes_raw())


def agent_id_for(public: str) -> str:
    """Raises ValueError if this is not a usable public key."""
    raw = _decode(public)
    Ed25519PublicKey.from_public_bytes(raw)
    return "agent-" + hashlib.sha256(raw).hexdigest()[:20]


def canonical(data: dict) -> bytes:
    """The same data always gives the same bytes, whatever its key order."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sign(private: str, data: bytes) -> str:
    return _encode(Ed25519PrivateKey.from_private_bytes(_decode(private)).sign(data))


def verify(public: str, data: bytes, signature: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(_decode(public)).verify(_decode(signature), data)
    except (InvalidSignature, ValueError):
        return False
    return True


def _signed_bytes(envelope: Envelope) -> bytes:
    return MESSAGE_PREFIX + canonical(envelope.model_dump(mode="json", exclude={"signature"}))


def seal(private: str, envelope: Envelope) -> Envelope:
    return envelope.model_copy(update={"signature": sign(private, _signed_bytes(envelope))})


def envelope_ok(public: str, envelope: Envelope) -> bool:
    return verify(public, _signed_bytes(envelope), envelope.signature)


def next_key(private: str, agent_id: str) -> dict:
    """What an agent sends to swap keys: the new public key, and proof that it holds the key."""
    return {"new_key": public_key(private), "proof": sign(private, ROLL_PREFIX + agent_id.encode())}


def next_key_ok(public: str, agent_id: str, proof: str) -> bool:
    return verify(public, ROLL_PREFIX + agent_id.encode(), proof)


def _reply_bytes(agent_id: str, nonce: str, reply: dict) -> bytes:
    """Tied to one agent and the poll it answers, so an old or misdirected reply is no use."""
    return REPLY_PREFIX + canonical({"to": agent_id, "nonce": nonce, "reply": reply})


def sign_reply(private: str, agent_id: str, nonce: str, reply: dict) -> str:
    return sign(private, _reply_bytes(agent_id, nonce, reply))


def reply_ok(public: str, agent_id: str, nonce: str, reply: dict) -> bool:
    unsigned = {key: value for key, value in reply.items() if key != "signature"}
    return verify(public, _reply_bytes(agent_id, nonce, unsigned), str(reply.get("signature", "")))


def _receipt_bytes(receipt: Receipt) -> bytes:
    return RECEIPT_PREFIX + canonical(receipt.model_dump(exclude={"signature"}))


def sign_receipt(private: str, receipt: Receipt) -> Receipt:
    return receipt.model_copy(update={"signature": sign(private, _receipt_bytes(receipt))})


def receipt_ok(public: str, receipt: Receipt) -> bool:
    return verify(public, _receipt_bytes(receipt), receipt.signature)
