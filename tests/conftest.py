"""The tests use saved AI replies, so they give the same result every time and need no key."""
import os

os.environ.setdefault("INVIGILATOR_MODE", "replay")
