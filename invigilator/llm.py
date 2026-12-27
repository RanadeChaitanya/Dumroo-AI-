"""The only place that talks to an AI model."""
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from invigilator.contracts import AiCall

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures" / "llm"
ENV_FILE = ROOT / ".env"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TIMEOUT_SECONDS = 25
RETRY_WAITS = (2, 8)

Reply = TypeVar("Reply", bound=BaseModel)


class LlmError(Exception):
    """The model gave no usable reply. `call` records the attempt."""

    def __init__(self, message: str, call: AiCall):
        super().__init__(message)
        self.call = call


def ask(system: str, user: str, schema: type[Reply], *, model: str,
        prompt_version: str, mode: str) -> tuple[Reply, AiCall]:
    """Ask for a reply shaped like `schema`. Mode is live, record or replay."""
    if mode not in ("live", "record", "replay"):
        raise ValueError(f"Unknown AI mode '{mode}'")
    call = AiCall(model=model, mode=mode, prompt_version=prompt_version)
    key_parts = [model, prompt_version, system, user, schema.__name__]
    # Shortened because Windows limits path length
    digest = hashlib.sha256(json.dumps(key_parts).encode()).hexdigest()[:16]
    fixture = FIXTURES / f"{digest}.json"

    reuse = mode == "replay" or (mode == "record" and fixture.exists())
    if reuse:  # recording one thing must not change what another recording relies on
        if not fixture.exists():
            raise _failed(call, f"No saved reply for this {schema.__name__} request. "
                                "Replay only covers the recorded demo; use live mode for new work.")
        saved = json.loads(fixture.read_text(encoding="utf-8"))
        time.sleep(float(os.environ.get("INVIGILATOR_PACE", 0)))  # so a person can follow a demo
    else:
        saved = _generate(system, user, schema, call)

    text = saved["reply"]
    # These are the saved call's figures when replaying.
    call = call.model_copy(update={k: saved[k] for k in ("latency_ms", "tokens_in", "tokens_out")})
    try:
        reply = schema.model_validate_json(text)
    except ValidationError as error:
        raise _failed(call, f"The model's reply did not fit {schema.__name__} "
                            f"({error.error_count()} problems)") from None
    if mode == "record" and not reuse:
        FIXTURES.mkdir(parents=True, exist_ok=True)
        record = {"model": model, "prompt_version": prompt_version, "schema": schema.__name__,
                  "system": system, "user": user, **saved}
        fixture.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    return reply, call


def _failed(call: AiCall, message: str) -> LlmError:
    return LlmError(message, call.model_copy(update={"error": message[:300]}))


def _read_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key and ENV_FILE.exists():
        # utf-8-sig: Notepad may add an invisible mark at the start of the file
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "GEMINI_API_KEY":
                key = value
    return key.strip().strip("\"'")


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def _generate(system: str, user: str, schema: type[BaseModel], call: AiCall) -> dict:
    key = _read_key()
    # Checked here because a badly formed header would be quoted in the HTTP library's error.
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise _failed(call, "No usable GEMINI_API_KEY in the environment or .env")
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema.model_json_schema(),
        },
    }
    started = time.monotonic()
    with _client() as client:
        for wait in (*RETRY_WAITS, None):
            try:
                response = client.post(URL.format(model=call.model), json=body,
                                       headers={"x-goog-api-key": key})
            except httpx.TransportError as error:
                problem = f"Could not reach Gemini ({type(error).__name__})"
            else:
                if response.is_success:
                    break
                detail = response.text[:200].replace(key, "[key]")
                problem = f"Gemini refused the request (HTTP {response.status_code}): {detail}"
                if response.status_code != 429 and response.status_code < 500:
                    raise _failed(call, problem)
            if wait is None:
                raise _failed(call, problem)
            time.sleep(wait)
    call = call.model_copy(update={"latency_ms": round((time.monotonic() - started) * 1000)})
    try:
        data = response.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    except (ValueError, KeyError, IndexError, TypeError):
        raise _failed(call, "Gemini sent an empty or blocked reply") from None
    usage = data.get("usageMetadata", {})
    return {"reply": text, "latency_ms": call.latency_ms,
            "tokens_in": usage.get("promptTokenCount", 0),
            "tokens_out": usage.get("candidatesTokenCount", 0)
            + usage.get("thoughtsTokenCount", 0)}
