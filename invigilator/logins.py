"""Passwords, the second step and limits on guessing. Accounts decide what a login may do.

The numbers follow NIST SP 800-63B-4: 15 characters when a password is the only step, no rules
about symbols, a check against common passwords, and an hour without activity ends a login.
"""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time

from invigilator import registry
from invigilator.contracts import NetworkError
from invigilator.db import Store, now_ms

MIN_PASSWORD = 15
COMMON = ("password", "passphrase", "invigilator", "qwertyuiop", "qwerty", "asdfghjkl", "letmein",
          "iloveyou", "welcome", "administrator", "admin", "1234567890", "123456", "abcdefghij",
          "abc", "secret", "login", "changeme", "monkey", "dragon", "dumroo")
WINDOW_MS = 15 * 60_000
# Wrong tries in one window. The first is small and hits only the guesser, so nobody can lock an
# owner out from another address without a lot of effort
FROM_ONE_ADDRESS, FOR_ONE_NAME, ANY_NAME = 5, 50, 30
STEP_SECONDS, DIGITS = 30, 6
RECOVERY_CODES = 8


def hash_password(password: str, salt: bytes) -> bytes:
    # One of the settings OWASP lists for scrypt
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)


def check_new_password(name: str, password: str) -> None:
    """Refuse a password that is short, or long only because it repeats something common."""
    problem = ""
    left = password.lower()
    for word in sorted((*COMMON, *re.findall(r"\w{3,}", name.lower())), key=len, reverse=True):
        left = left.replace(word, "")
    if len(password) < MIN_PASSWORD:
        problem = f"Use at least {MIN_PASSWORD} characters. Four unrelated words work well."
    elif len(left) < 8 or len(set(left)) < 6:
        problem = "This password is easy to guess. Use four unrelated words, without your name."
    if problem:
        raise NetworkError("weak_password", problem)


def step_now() -> int:
    return int(time.time()) // STEP_SECONDS


def code_at(secret: str, step: int) -> str:
    """The six digits an authenticator app shows (RFC 6238)."""
    digest = hmac.digest(base64.b32decode(secret), struct.pack(">Q", step), "sha1")
    start = digest[-1] & 15
    number = struct.unpack(">I", digest[start:start + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class Guesses:
    """Wrong tries, kept in the database so a restart does not forget them."""

    def __init__(self, store: Store):
        self.store = store

    @staticmethod
    def _limits(name: str, address: str) -> dict[str, int]:
        key = registry.name_key(name)
        return {f"both:{key}:{address}": FROM_ONE_ADDRESS, f"name:{key}": FOR_ONE_NAME,
                f"address:{address}": ANY_NAME}

    def check(self, name: str, address: str) -> None:
        self.store.run("DELETE FROM guesses WHERE time < ?", now_ms() - WINDOW_MS)
        for key, most in self._limits(name, address).items():
            if self.store.one("SELECT COUNT(*) AS n FROM guesses WHERE key = ?", key)["n"] >= most:
                raise NetworkError("too_many_tries", "Too many wrong tries. Wait 15 minutes.", 429)

    def wrong(self, name: str, address: str) -> None:
        for key in self._limits(name, address):
            self.store.run("INSERT INTO guesses VALUES (?, ?)", key, now_ms())

    def forgive(self, name: str, address: str) -> None:
        """A right login clears this person's own slips, not what others tried."""
        self.store.run("DELETE FROM guesses WHERE key = ?", next(iter(self._limits(name, address))))


class SecondStep:
    """Codes from an authenticator app, so a stolen password is not enough.

    It does not stop a fake sign-in page that passes the code on at once. Passkeys would, but they
    need a domain name, and this demo runs on a bare address.
    """

    def __init__(self, store: Store):
        self.store = store

    def is_on(self, name: str) -> bool:
        return self.store.one("SELECT 1 FROM second_steps WHERE name = ? AND confirmed = 1",
                              name) is not None

    def start(self, name: str) -> str:
        if self.is_on(name):
            raise NetworkError("already_on", "The second step is already on.", 409)
        secret = base64.b32encode(secrets.token_bytes(20)).decode()
        # shortcut: the server must read this secret to check a code, so it is not hashed. Encrypt
        # it with a key kept outside the database before storing real accounts
        self.store.run("INSERT OR REPLACE INTO second_steps VALUES (?, ?, 0, 0)", name, secret)
        return secret

    def confirm(self, name: str, code: str) -> list[str]:
        """Turn it on once the app shows the right code. Returns one-time recovery codes."""
        with self.store.tx():
            if self.is_on(name) or not self._app_code(name, code):
                raise NetworkError("wrong_code", "This code is not right. Check your phone's clock"
                                   " and try the next one.", 403)
            self.store.run("UPDATE second_steps SET confirmed = 1 WHERE name = ?", name)
            codes = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]
            self.store.run("DELETE FROM recovery_codes WHERE name = ?", name)
            for one in codes:
                self.store.run("INSERT INTO recovery_codes VALUES (?, ?)", name, _hash(one))
        return codes

    def turn_off(self, name: str) -> None:
        with self.store.tx():
            self.store.run("DELETE FROM second_steps WHERE name = ?", name)
            self.store.run("DELETE FROM recovery_codes WHERE name = ?", name)

    def passes(self, name: str, code: str) -> bool:
        code = code.replace(" ", "").lower()
        with self.store.tx():
            return self._app_code(name, code) or self.store.run(
                "DELETE FROM recovery_codes WHERE name = ? AND code = ?", name, _hash(code)) == 1

    def _app_code(self, name: str, code: str) -> bool:
        row = self.store.one("SELECT * FROM second_steps WHERE name = ?", name)
        if row is None:
            return False
        now = step_now()
        for step in (now - 1, now, now + 1):  # clocks differ a little
            # Each code works once, so reading one over a shoulder is not enough
            if step > row["last_step"] and hmac.compare_digest(
                    code_at(row["secret"], step).encode(), code.encode()):
                self.store.run("UPDATE second_steps SET last_step = ? WHERE name = ?", step, name)
                return True
        return False
