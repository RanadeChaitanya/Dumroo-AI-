"""Check that a Gemini key is valid and can actually generate text right now."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://generativelanguage.googleapis.com/v1beta/"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def read_key():
    # utf-8-sig: Notepad may add an invisible mark at the start of the file
    text = ENV_FILE.read_text(encoding="utf-8-sig") if ENV_FILE.exists() else ""
    for line in text.splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "GEMINI_API_KEY" and value.strip():
            return value.strip().strip("\"'")
    sys.exit(f"No key found. Put GEMINI_API_KEY=your-key in {ENV_FILE} and save it.")


def call(key, path, body=None):
    """Return (reply, None) on success or (None, error text) on failure."""
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body else None,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r), None
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            text = json.loads(text)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            pass
        return None, f"HTTP {e.code}: {text}"
    except OSError as e:
        return None, f"Network problem: {e}"


def main():
    key = read_key()
    reply, error = call(key, "models?pageSize=1000")
    if error:
        sys.exit(f"Could not list models. {error}")

    names = [
        m["name"]
        for m in reply.get("models", [])
        if "flash-lite" in m["name"]
        and "generateContent" in m.get("supportedGenerationMethods", [])
    ]
    if not names:
        sys.exit("The key is valid, but no Flash-Lite text models are available to it.")

    print("Key is valid. Sending one tiny request to each model:")
    body = {"contents": [{"parts": [{"text": "Reply with OK"}]}]}
    for name in names:
        _, error = call(key, f"{name}:generateContent", body)
        print(f"  {name}: {error or 'WORKS'}")


if __name__ == "__main__":
    main()
