"""Per-request feedback. Only provisional answer text, never raw model events or tool arguments."""
import json
import re
from contextvars import ContextVar
from collections.abc import Callable

sink: ContextVar[Callable[[dict], bool] | None] = ContextVar("turn_sink", default=None)


def publish(**event) -> bool:
    output = sink.get()
    return output is None or output(event)


def draft(text: str) -> str:
    match = re.match(r'^\s*\{\s*(?:"answer"\s*:\s*\{\s*)?"message"\s*:\s*"', text)
    if not match:
        return ""
    value = re.match(r'(?:[^"\\]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*', text[match.end():]).group()
    return json.loads('"' + value + '"').encode("utf-8", "replace").decode()[:8000]
