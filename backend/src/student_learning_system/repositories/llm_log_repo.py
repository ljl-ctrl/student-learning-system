# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

from ._repo_registry import register as _register
from .common_repo import *


def record_llm_call(session, **record):
    row = db.LLMCallLog(id=uuid4().hex, **record)
    session.add(row)
    session.flush()
    return row

def empty_llm_usage_summary():
    return dict(
        total_calls=0,
        ok_count=0,
        fallback_count=0,
        unconfigured_count=0,
        error_count=0,
        avg_latency_ms=0.0,
        total_prompt_tokens=0,
        total_completion_tokens=0,
        by_agent={},
    )

def llm_usage_summary(session):
    table = db.LLMCallLog
    metrics = (
        func.count(),
        *(
            func.count(case((table.status == status, 1)))
            for status in ("ok", "fallback", "unconfigured", "error")
        ),
        func.avg(table.latency_ms),
        func.sum(table.prompt_tokens),
        func.sum(table.completion_tokens),
    )
    keys = tuple(key for key in empty_llm_usage_summary() if key != "by_agent")

    def summarize(row):
        result = dict(zip(keys, row, strict=True))
        result["avg_latency_ms"] = round(float(result["avg_latency_ms"] or 0), 2)
        for key in ("total_prompt_tokens", "total_completion_tokens"):
            result[key] = int(result[key] or 0)
        return result

    summary = summarize(session.execute(select(*metrics).select_from(table)).one())
    summary["by_agent"] = {
        agent: summarize(row)
        for agent, *row in session.execute(
            select(table.agent_name, *metrics).group_by(table.agent_name)
        )
    }
    return summary

__repo_exports__ = ['record_llm_call', 'empty_llm_usage_summary', 'llm_usage_summary']
_register(globals(), __repo_exports__)
