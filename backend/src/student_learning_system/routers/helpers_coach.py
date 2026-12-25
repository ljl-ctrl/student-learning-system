# Domain-specific route helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403


def _coach_campus(role: Role) -> str:
    return campus_scope(role) or ""


def _coach_owner_id(role: Role) -> str:
    return role


def _require_coach_session(connection, session_id: str, role: Role) -> dict:
    row = coach_store.get_session(connection, session_id, _coach_owner_id(role))
    if row is None:
        raise BusinessError(404, "COACH_SESSION_NOT_FOUND", "没有找到这条谈单教练会话")
    if row.get("student_id"):
        require_student(connection, row["student_id"], role)
    return row


async def _run_coach_stream(
    emit,
    *,
    role: Role,
    session_id: str,
    mode: str,
    view_state: str,
    user_display: str,
    kb_query: str,
    use_kb: bool,
    llm_messages: list[dict],
    student_brief: str = "",
    persist_user: bool = True,
    case_data: dict | None = None,
    transcript_kind: str | None = None,
    recent_6000_chars: str = "",
    agent_name: str = "coach_chat",
    tier: Literal["fast_text", "reasoning", "vision"] = "fast_text",
):
    kb_refs = coach_service.kb_refs_for(kb_query, use_kb=use_kb, top_k=3)
    if kb_refs or student_brief:
        system_content = llm_messages[0]["content"]
        if student_brief and student_brief not in system_content:
            system_content += "\n\n【这个学员的档案（来自学情系统，已精简且只读）】\n" + student_brief
        if kb_refs:
            system_content += coach_service._kb_block(kb_refs)
        llm_messages = [{"role": "system", "content": system_content}, *llm_messages[1:]]

    model_name = llm_gateway.resolve_tier_config(tier)["model"]
    await emit(
        "meta",
        {
            "session_id": session_id,
            "mode": mode,
            "view_state": view_state,
            "kb_refs": kb_refs,
            "model": model_name,
        },
    )

    acc: list[str] = []
    async for chunk in llm_gateway.stream_chat(
        agent_name,
        "",
        messages=llm_messages,
        tier=tier,
        strict=True,
    ):
        if chunk.get("reasoning_delta"):
            await emit("delta", {"reasoning": chunk["reasoning_delta"]})
        if chunk.get("delta"):
            acc.append(chunk["delta"])
            await emit("delta", {"text": chunk["delta"]})

    full_text = "".join(acc).strip()
    if not full_text:
        raise LLMGatewayError(agent_name, tier, "error", "empty_content", "模型未返回有效内容，请重试。", 0)

    emotion = coach_service.extract_emotion(full_text) if (mode == "train" and view_state == "train") else None
    stamp = datetime.now().astimezone().isoformat()
    assistant_msg = {
        "id": "cm_" + uuid.uuid4().hex[:12],
        "role": "assistant",
        "content": full_text,
        "view_state": view_state,
        "emotion": emotion,
        "kb_refs": kb_refs,
        "created_at": stamp,
    }
    with domain.connect(DATABASE_NAME, write=True) as connection:
        row = _require_coach_session(connection, session_id, role)
        messages = list(row.get("messages") or [])
        if persist_user:
            messages.append(
                {
                    "id": "cm_" + uuid.uuid4().hex[:12],
                    "role": "user",
                    "content": user_display,
                    "view_state": view_state,
                    "emotion": None,
                    "kb_refs": [],
                    "created_at": stamp,
                }
            )
        messages.append(assistant_msg)
        changes = {"messages": messages, "view_state": view_state, "updated_at": stamp}
        if row.get("title") in ("", "新对话") and user_display:
            clean_title = " ".join(user_display.split())[:24]
            if clean_title:
                changes["title"] = clean_title
        updated = coach_store.update_session(connection, session_id, _coach_owner_id(role), changes)

    class _DonePayload:
        def __init__(self, data):
            self._data = data

        def model_dump(self, mode="json"):
            return self._data

    return _DonePayload(
        {
            "session_id": session_id,
            "message": assistant_msg,
            "emotion": emotion,
            "kb_refs": kb_refs,
            "session": updated,
        }
    )
