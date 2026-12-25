"""Backward-compatible entry points for the shared LLM gateway."""

import logging
from typing import TypeVar

from student_learning_system.integrations import llm_gateway
from student_learning_system.integrations.llm_gateway import Mode as Mode
from student_learning_system.schemas.feedback import Model

T = TypeVar("T", bound=Model)
logger = logging.getLogger(__name__)

# Preserve the historical patch seam while keeping all HTTP calls in the
# shared gateway implementation.
httpx = llm_gateway.httpx


def _settings():
    return llm_gateway._settings("fast_text")[0]


def get_llm_status() -> dict:
    return llm_gateway.get_llm_status()


def generate_text(
    system_prompt: str, user_content: str, *,
    max_tokens: int | None = None, timeout_s: float | None = None
) -> tuple[str | None, Mode]:
    result = llm_gateway._call(
        "legacy_text",
        system_prompt,
        user_content,
        tier="fast_text",
        max_tokens=max_tokens,
        timeout_s=timeout_s,
        images=None,
        settings=_settings(),
    )
    if result[1] == "mock_fallback" and get_llm_status()["configured"]:
        logger.warning("LLM text call failed; using local fallback")
    return result


def generate_json(
    system_prompt: str,
    user_payload: dict,
    schema_model: type[T],
    timeout_s: float | None = None,
    *,
    max_tokens: int | None = None,
    strict: bool = False,
) -> tuple[T | None, Mode]:
    effective_timeout = 8.0 if timeout_s is None else timeout_s
    result = llm_gateway._call(
        schema_model.__name__,
        system_prompt,
        user_payload,
        schema_model=schema_model,
        tier="fast_text",
        max_tokens=max_tokens,
        timeout_s=effective_timeout,
        images=None,
        settings=_settings(),
        strict=strict,
    )
    if result[1] == "mock_fallback" and get_llm_status()["configured"]:
        logger.warning("LLM JSON call failed; using local fallback")
    return result
