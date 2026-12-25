"""Safe UTF-8 access to packaged prompt and static assets."""

import json
from functools import lru_cache
from importlib.resources import files
from importlib.resources.abc import Traversable

_PROMPTS = files("student_learning_system.prompts")

def _parts(rel_path: str) -> tuple[str, ...]:
    normalized = str(rel_path or "").replace("\\", "/")
    parts = tuple(part for part in normalized.split("/") if part not in ("", "."))
    if (
        not parts
        or any(part == ".." for part in parts)
        or normalized.startswith("/")
        or ":" in parts[0]
    ):
        raise ValueError("prompt path must stay inside student_learning_system.prompts")
    return parts

def prompt_path(rel_path: str) -> Traversable:
    return _PROMPTS.joinpath(*_parts(rel_path))

@lru_cache(maxsize=None)
def load_prompt_text(rel_path: str) -> str:
    data = prompt_path(rel_path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        raise UnicodeError(f"BOM is not allowed in prompt asset: {rel_path}")
    return data.decode("utf-8")

@lru_cache(maxsize=None)
def load_prompt_json(rel_path: str):
    return json.loads(load_prompt_text(rel_path))
