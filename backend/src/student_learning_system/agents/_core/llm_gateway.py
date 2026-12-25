"""Shared OpenAI-compatible transport, routing and call telemetry."""

import json
import logging
import math
import os
import re
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from time import perf_counter
from typing import Literal, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

Tier = Literal["fast_text", "reasoning", "vision"]
CallStatus = Literal["ok", "fallback", "unconfigured", "error"]
Mode = Literal["llm", "mock_fallback"]
T = TypeVar("T", bound=BaseModel)
TIERS: tuple[Tier, ...] = ("fast_text", "reasoning", "vision")
_PREFIXES = {"fast_text": "FAST", "reasoning": "REASONING", "vision": "VISION"}
logger = logging.getLogger(__name__)


class LLMGatewayError(RuntimeError):
    def __init__(self, agent_name, tier, status, error_type, message, latency_ms):
        self.agent_name = _redact(agent_name)
        self.tier = tier
        self.status = status
        self.error_type = error_type
        self.message = message
        self.latency_ms = latency_ms
        super().__init__(message)


def error_message(error_type, max_tokens, timeout_s, detail=None):
    if error_type and "Timeout" in error_type:
        return (
            f"模型响应超时（{timeout_s:g}s）"
            if timeout_s is not None
            else "模型响应超时（未设置客户端超时上限）"
        )
    message = {
        "truncated": (
            f"输出被截断（max_tokens={max_tokens}）"
            if max_tokens is not None
            else "输出被截断（模型接口返回 length，未设置 max_tokens 上限）"
        ),
        "ValidationError": "返回 JSON 校验失败",
        "JSONDecodeError": "返回 JSON 校验失败",
        "invalid_output": "模型输出未通过内容或证据校验",
        "content_filter": "模型响应被内容安全规则拦截",
        "HTTPStatusError": "模型接口拒绝请求（HTTPStatusError）",
        "empty_content": "模型返回空内容",
    }.get(error_type, f"模型调用失败（{error_type}）")
    if detail and error_type == "invalid_output":
        message += f"：{detail}"
    return message


def _settings(tier: Tier):
    prefix = "LLM_" + _PREFIXES[tier]
    overrides = tuple(
        os.getenv(f"{prefix}_{field}", "").strip() for field in ("BASE_URL", "API_KEY", "MODEL")
    )
    defaults = (
        os.getenv("LLM_BASE_URL", "").strip() or "https://api.deepseek.com/v1",
        os.getenv("LLM_API_KEY", "").strip(),
        os.getenv("LLM_MODEL", "").strip() or "deepseek-flash",
    )
    base_url, key, model = (value or default for value, default in zip(overrides, defaults))
    return (base_url.rstrip("/"), key, model), not all(overrides)


def _configured_limit(tier: Tier, field: str, parse):
    """Prefer a valid tier override, then a valid shared setting."""
    for prefix in (f"LLM_{_PREFIXES[tier]}", "LLM"):
        raw = os.getenv(f"{prefix}_{field}", "").strip()
        if parse is int and not re.fullmatch(r"[0-9]+", raw):
            continue
        try:
            value = parse(raw)
        except ValueError:
            continue
        if value > 0 and (parse is int or math.isfinite(value)):
            return value
    return None


def _redact(value: str, active_key: str = "") -> str:
    keys = {active_key} | {
        os.getenv(f"{prefix}_API_KEY", "").strip()
        for prefix in ("LLM", "LLM_FAST", "LLM_REASONING", "LLM_VISION")
    }
    for key in sorted(keys - {""}, key=len, reverse=True):
        value = re.sub(re.escape(key), "[redacted]", value, flags=re.IGNORECASE)
    return value


def _metadata(settings):
    base_url, key, model = settings
    try:
        host = urlsplit(base_url).hostname or ""
    except ValueError:
        host = ""
    return dict(
        configured=bool(key),
        mode="llm" if key else "mock_fallback",
        model=_redact(model, key),
        base_url_host=_redact(host, key),
    )


def resolve_tier_config(tier: Tier) -> dict:
    settings, using_default_fallback = _settings(tier)
    return dict(tier=tier, using_default_fallback=using_default_fallback, **_metadata(settings))


def get_tiers_status() -> list[dict]:
    return [resolve_tier_config(tier) for tier in TIERS]


def get_llm_status() -> dict:
    return _metadata(_settings("fast_text")[0])


def _db_log_sink(record: dict) -> None:
    if os.getenv("LLM_DISABLE_DB_LOG") == "1":
        return
    if not (os.getenv("MYSQL_USER") and os.getenv("MYSQL_DATABASE")):
        return
    # Delay repository imports to avoid circular dependencies during startup.
    from student_learning_system.repositories import domain_store as domain

    with domain.connect(domain.database_name(), write=True) as session:
        domain.record_llm_call(session, **record)


def _persist(record, log_sink):
    try:
        (log_sink if log_sink is not None else _db_log_sink)(record)
    except Exception as exc:
        logger.warning("LLM call logging failed (%s)", type(exc).__name__)


def _tokens(usage, field, char_count):
    count = usage.get(field)
    if type(count) is int and count >= 0:
        return count, False
    return (char_count + 3) // 4, True


def _strip_fence(content: str) -> str:
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL | re.IGNORECASE)
    return match.group(1) if match else content


def _call(
    agent_name,
    system_prompt,
    user_content,
    *,
    tier,
    max_tokens=None,
    timeout_s=None,
    images=None,
    schema_model=None,
    log_sink=None,
    settings=None,
    strict=False,
    validate_output=None,
):
    started = perf_counter()
    settings = settings if settings is not None else _settings(tier)[0]
    if max_tokens is None and agent_name != "paper_analysis":
        max_tokens = _configured_limit(tier, "MAX_TOKENS", int)
    if timeout_s is None:
        timeout_s = _configured_limit(tier, "TIMEOUT_S", float)
    base_url, key, model = settings
    metadata = _metadata(settings)
    status: CallStatus = "unconfigured"
    mode: Mode = "mock_fallback"
    error_type = None
    error_detail = None
    http_status = None
    usage = {}
    content = ""
    result = None
    prompt_chars = 0
    try:
        if schema_model is not None:
            system_prompt += "\nJSON schema: " + json.dumps(
                schema_model.model_json_schema(), ensure_ascii=False
            )
            user_content = json.dumps(user_content, ensure_ascii=False)
        prompt_chars = len(system_prompt) + len(user_content)
        if images:
            prompt_chars += sum(len(image) for image in images)
        if key:
            message = user_content
            if images:
                message = [{"type": "text", "text": user_content}] + [
                    {"type": "image_url", "image_url": {"url": image}} for image in images
                ]
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message},
                ],
            }
            if max_tokens is not None:
                payload["max_tokens"] = max_tokens
            if schema_model is not None:
                payload["response_format"] = {"type": "json_object"}
            if metadata["base_url_host"] == "api.deepseek.com" and (
                tier == "fast_text" or schema_model is not None
            ):
                payload["thinking"] = {"type": "disabled"}
            response = httpx.post(
                f"{base_url}/chat/completions",
                timeout=timeout_s,
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
            if isinstance(data.get("usage"), dict):
                usage = data["usage"]
            choice = data["choices"][0]
            value = choice["message"]["content"]
            if isinstance(value, str):
                content = value.strip()
            status = "fallback"
            if choice.get("finish_reason") == "length":
                error_type = "truncated"
            elif choice.get("finish_reason") == "content_filter":
                error_type = "content_filter"
            elif not content:
                error_type = "empty_content"
            else:
                result = (
                    schema_model.model_validate_json(_strip_fence(content), strict=True)
                    if schema_model is not None
                    else content
                )
                if validate_output is not None:
                    validation = validate_output(result)
                    if isinstance(validation, str):
                        result, error_type, error_detail = None, "invalid_output", validation
                    elif not validation:
                        result, error_type = None, "invalid_output"
                    if error_type == "invalid_output":
                        logger.warning(
                            "LLM output validation failed for %s: %s",
                            agent_name,
                            error_detail or "未通过输出校验",
                        )
                else:
                    status, mode = "ok", "llm"
    except Exception as exc:
        status, error_type = "error", type(exc).__name__
        if isinstance(exc, httpx.HTTPStatusError):
            http_status = exc.response.status_code
        logger.warning("LLM call failed (%s)", error_type)
    finally:
        if strict and key and status != "ok":
            status, mode = "error", "llm"
        prompt_tokens, prompt_estimated = _tokens(usage, "prompt_tokens", prompt_chars)
        completion_tokens, completion_estimated = _tokens(usage, "completion_tokens", len(content))
        latency_ms = round((perf_counter() - started) * 1000)
        _persist(
            dict(
                agent_name=_redact(agent_name, key)[:64],
                tier=tier,
                model=metadata["model"][:128],
                base_url_host=metadata["base_url_host"][:128],
                status=status,
                mode=mode,
                latency_ms=latency_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                tokens_estimated=int(prompt_estimated or completion_estimated),
                error_type=error_type,
                created_at=datetime.now(timezone.utc).isoformat(),
            ),
            log_sink,
        )
    if strict and key and status != "ok":
        message = error_message(error_type, max_tokens, timeout_s, error_detail)
        if http_status is not None:
            message += f" HTTP {http_status}"
        raise LLMGatewayError(
            agent_name,
            tier,
            status,
            error_type,
            message,
            latency_ms,
        )
    return result, mode


def call_text(
    agent_name: str,
    system_prompt: str,
    user_content: str,
    *,
    tier: Tier = "fast_text",
    max_tokens: int | None = None,
    timeout_s: float | None = None,
    images: Sequence[str] | None = None,
    log_sink: Callable[[dict], None] | None = None,
) -> tuple[str | None, Mode]:
    """Images are data URLs. The caller supplies all business instructions."""
    return _call(
        agent_name,
        system_prompt,
        user_content,
        tier=tier,
        max_tokens=max_tokens,
        timeout_s=timeout_s,
        images=images,
        log_sink=log_sink,
    )


def call_json(
    agent_name: str,
    system_prompt: str,
    user_payload: dict,
    schema_model: type[T],
    *,
    tier: Tier = "fast_text",
    max_tokens: int | None = None,
    timeout_s: float | None = None,
    images: Sequence[str] | None = None,
    log_sink: Callable[[dict], None] | None = None,
    strict: bool = False,
    validate_output: Callable[[T], bool | str] | None = None,
) -> tuple[T | None, Mode]:
    return _call(
        agent_name,
        system_prompt,
        user_payload,
        schema_model=schema_model,
        tier=tier,
        max_tokens=max_tokens,
        timeout_s=timeout_s,
        images=images,
        log_sink=log_sink,
        strict=strict,
        validate_output=validate_output,
    )


async def stream_json(agent_name, system_prompt, user_payload, schema_model, *, tier, images, emit):
    """Cancellable OpenAI-compatible stream. Validate only after a complete response."""
    import asyncio

    started = perf_counter()
    settings, _ = _settings(tier)
    base, key, model = settings
    meta = _metadata(settings)
    timeout = _configured_limit(tier, "TIMEOUT_S", float)
    system_prompt += "\nJSON schema: " + json.dumps(
        schema_model.model_json_schema(), ensure_ascii=False
    )
    prompt = json.dumps(user_payload, ensure_ascii=False)
    message = prompt
    if images:
        message = [{"type": "text", "text": prompt}] + [
            {"type": "image_url", "image_url": {"url": url}} for url in images
        ]
    payload = dict(
        model=model,
        stream=True,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": message},
        ],
    )
    chunks = []
    error = "unconfigured" if not key else "cancelled"
    usage = {}
    finished = False
    try:
        if not key:
            raise LLMGatewayError(
                agent_name,
                tier,
                "unconfigured",
                error,
                "模型未配置 API Key，请检查模型配置后重试",
                0,
            )
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        finished = True
                        break
                    packet = json.loads(data)
                    if packet.get("error"):
                        raise ValueError("provider error")
                    usage = packet.get("usage") or usage
                    for choice in packet.get("choices", []):
                        delta = choice.get("delta") or {}
                        if reason := delta.get("reasoning_content") or delta.get("reasoning"):
                            await emit("reasoning", reason)
                        if chunk := delta.get("content"):
                            chunks.append(chunk)
                            await emit("delta", chunk)
                        stop = choice.get("finish_reason")
                        if stop and stop != "stop":
                            error = (
                                "truncated"
                                if stop == "length"
                                else "content_filter"
                                if stop == "content_filter"
                                else "invalid_output"
                            )
                            raise LLMGatewayError(
                                agent_name,
                                tier,
                                "error",
                                error,
                                error_message(error, None, timeout),
                                round((perf_counter() - started) * 1000),
                            )
                        finished |= stop == "stop"
        if not finished or not chunks:
            error = "truncated" if chunks else "empty_content"
            raise LLMGatewayError(
                agent_name,
                tier,
                "error",
                error,
                error_message(error, None, timeout),
                round((perf_counter() - started) * 1000),
            )
        result = schema_model.model_validate_json(
            _strip_fence("".join(chunks).strip()), strict=True
        )
        error = None
        return result
    except LLMGatewayError:
        raise
    except Exception as exc:
        error = type(exc).__name__
        message = error_message(error, None, timeout)
        if isinstance(exc, httpx.HTTPStatusError):
            message += f" HTTP {exc.response.status_code}"
        raise LLMGatewayError(
            agent_name, tier, "error", error, message, round((perf_counter() - started) * 1000)
        ) from exc
    finally:
        prompt_tokens, approx = _tokens(usage, "prompt_tokens", len(prompt) + len(system_prompt))
        completion_tokens, estimated = _tokens(usage, "completion_tokens", sum(map(len, chunks)))
        await asyncio.to_thread(
            _persist,
            dict(
                agent_name=agent_name,
                tier=tier,
                model=meta["model"][:128],
                base_url_host=meta["base_url_host"][:128],
                status="unconfigured" if not key else "error" if error else "ok",
                mode="llm",
                latency_ms=round((perf_counter() - started) * 1000),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                tokens_estimated=int(approx or estimated),
                error_type=error,
                created_at=datetime.now(timezone.utc).isoformat(),
            ),
            None,
        )


async def stream_chat(
    agent_name: str,
    system_prompt: str,
    user_content: str | None = None,
    *,
    messages: Sequence[dict] | None = None,
    tier: Tier = "fast_text",
    max_tokens: int | None = None,
    timeout_s: float | None = None,
    strict: bool = False,
    log_sink: Callable[[dict], None] | None = None,
):
    """Yield OpenAI-compatible SSE deltas without changing the synchronous API."""
    import asyncio

    started = perf_counter()
    settings = _settings(tier)[0]
    base_url, key, model = settings
    metadata = _metadata(settings)
    max_tokens = max_tokens if max_tokens is not None else _configured_limit(tier, "MAX_TOKENS", int)
    timeout_s = timeout_s if timeout_s is not None else _configured_limit(tier, "TIMEOUT_S", float)
    prompt_messages = list(messages or [{"role": "system", "content": system_prompt}])
    if messages is None and user_content is not None:
        prompt_messages.append({"role": "user", "content": user_content})
    elif user_content is not None:
        prompt_messages.append({"role": "user", "content": user_content})
    prompt_chars = sum(len(str(item.get("content", ""))) for item in prompt_messages)
    chunks = []
    reasoning_chunks = []
    usage = {}
    status = "unconfigured"
    error_type = None
    http_status = None
    try:
        if not key:
            error_type = "unconfigured"
            message = "未配置大模型 API Key，请在 backend/.env 中设置 LLM_API_KEY 后重试。"
            if strict:
                raise LLMGatewayError(agent_name, tier, "unconfigured", "unconfigured", message, 0)
            yield {"error": message}
            return
        payload = {"model": model, "messages": prompt_messages, "stream": True}
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if metadata["base_url_host"] == "api.deepseek.com" and tier == "fast_text":
            payload["thinking"] = {"type": "disabled"}
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            async with client.stream(
                "POST", f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {key}"}, json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    packet = json.loads(raw)
                    if packet.get("error"):
                        raise ValueError(str(packet["error"]))
                    usage = packet.get("usage") or usage
                    for choice in packet.get("choices", []):
                        delta = choice.get("delta") or {}
                        reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                        content = delta.get("content") or ""
                        if isinstance(content, list):
                            content = "".join(str(item.get("text", "")) for item in content if isinstance(item, dict))
                        if reasoning:
                            reasoning_chunks.append(str(reasoning))
                            yield {"delta": "", "reasoning_delta": str(reasoning)}
                        if content:
                            chunks.append(str(content))
                            yield {"delta": str(content), "reasoning_delta": ""}
                status = "ok"
    except LLMGatewayError:
        raise
    except Exception as exc:
        status = "error"
        error_type = type(exc).__name__
        if isinstance(exc, httpx.HTTPStatusError):
            http_status = exc.response.status_code
        message = error_message(error_type, max_tokens, timeout_s)
        if http_status is not None:
            message += f" HTTP {http_status}"
        if strict:
            raise LLMGatewayError(agent_name, tier, "error", error_type, message, round((perf_counter() - started) * 1000)) from exc
        yield {"error": message}
    finally:
        prompt_tokens, prompt_estimated = _tokens(usage, "prompt_tokens", prompt_chars)
        completion_tokens, completion_estimated = _tokens(usage, "completion_tokens", sum(map(len, chunks + reasoning_chunks)))
        await asyncio.to_thread(_persist, dict(
            agent_name=_redact(agent_name, key)[:64], tier=tier, model=metadata["model"][:128],
            base_url_host=metadata["base_url_host"][:128], status=status, mode="llm" if key else "mock_fallback",
            latency_ms=round((perf_counter() - started) * 1000), prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens, tokens_estimated=int(prompt_estimated or completion_estimated),
            error_type=error_type, created_at=datetime.now(timezone.utc).isoformat(),
        ), log_sink)
