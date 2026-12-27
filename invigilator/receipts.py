"""Signed copies of the log's newest link, held by agents on other computers.

The links inside the log show careless edits, but whoever controls the database can rebuild all of
them. They cannot change a receipt that someone else already holds.
"""
from pydantic import ValidationError

from invigilator import crypto
from invigilator.contracts import Action, Receipt
from invigilator.db import Store, now_ms

KEY = "receipt_key"


class Receipts:
    def __init__(self, store: Store):
        self.store = store
        with store.tx():
            if not store.setting(KEY):
                store.set_setting(KEY, crypto.new_private_key())
        self._key = store.setting(KEY)
        self.public_key = crypto.public_key(self._key)
        self.holders: dict[str, dict] = {}  # agent -> the last receipt it showed, and if it fits

    def sign_reply(self, agent_id: str, nonce: str, reply: dict) -> dict:
        """The agent checks this, so nobody between it and the server can slip in an order."""
        return reply | {"signature": crypto.sign_reply(self._key, agent_id, nonce, reply)}

    def issue(self) -> dict | None:
        """A receipt for the log as it is now, or None while the log is empty."""
        last = self.store.one("SELECT * FROM event_hashes ORDER BY seq DESC LIMIT 1")
        if last is None:
            return None
        receipt = Receipt(seq=last["seq"], hash=last["hash"], time=now_ms())
        return crypto.sign_receipt(self._key, receipt).model_dump()

    def check(self, agent_id: str, shown: object) -> dict | None:
        """Compare a receipt an agent kept with the log. Returns what the log says there now."""
        try:
            receipt = Receipt.model_validate(shown)
        except ValidationError:
            return None
        if not crypto.receipt_ok(self.public_key, receipt):
            return None  # not ours, so it says nothing about our log
        link = self.store.one("SELECT hash FROM event_hashes WHERE seq = ?", receipt.seq)
        now = link["hash"] if link else ""
        fits = now == receipt.hash
        before = self.holders.get(agent_id)
        self.holders[agent_id] = {"seq": receipt.seq, "fits": fits and (
            before is None or before["fits"])}  # one bad receipt is enough
        if not fits and (before is None or before["fits"]):
            self.store.log(Action.LOG_MISMATCH, agent_id=agent_id,
                           reason=f"It holds a signed receipt for entry {receipt.seq} that does"
                                  " not match this log, so entries were changed after it was given",
                           data={"seq": receipt.seq})
        return {"seq": receipt.seq, "hash": now}
