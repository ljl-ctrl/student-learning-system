# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_coach import _coach_campus, _coach_owner_id, _require_coach_session, _run_coach_stream

router = APIRouter()
@router.get(API_PREFIX + "/coach/sessions", description="列出当前角色的谈单教练会话历史。")
def coach_list_sessions(role: CurrentRole) -> list[CoachSessionView]:
    with domain.connect(DATABASE_NAME) as connection:
        rows = coach_store.list_sessions(connection, _coach_owner_id(role), _coach_campus(role))
        return [CoachSessionView.model_validate(row) for row in rows]
@router.post(API_PREFIX + "/coach/sessions", description="创建一条新的谈单教练会话。")
def coach_create_session(body: CoachSessionCreate, role: CurrentRole) -> CoachSessionView:
    stamp = datetime.now().astimezone().isoformat()
    student_name = ""
    student_id = body.student_id if body.target_mode == "real" else None
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if student_id:
            profile = require_student(connection, student_id, role)
            student_name = profile.get("name") or ""
        row = coach_store.create_session(
            connection,
            owner_id=_coach_owner_id(role),
            campus=_coach_campus(role),
            values={
                "title": body.title.strip() or "新对话",
                "mode": body.mode,
                "style": body.style,
                "target_mode": body.target_mode,
                "student_id": student_id,
                "student_name": student_name,
                "case": body.case,
                "view_state": "train",
                "use_kb": body.use_kb,
                "messages": [],
                "created_at": stamp,
            },
        )
        return CoachSessionView.model_validate(row)
@router.get(API_PREFIX + "/coach/sessions/{session_id}", description="获取单条谈单教练会话详情。")
def coach_get_session(session_id: str, role: CurrentRole) -> CoachSessionView:
    with domain.connect(DATABASE_NAME) as connection:
        return CoachSessionView.model_validate(_require_coach_session(connection, session_id, role))
@router.patch(API_PREFIX + "/coach/sessions/{session_id}", description="更新会话标题、置顶、风格、模式或绑定对象。")
def coach_patch_session(session_id: str, body: CoachSessionPatch, role: CurrentRole) -> CoachSessionView:
    changes = body.model_dump(exclude_unset=True)
    changes["updated_at"] = datetime.now().astimezone().isoformat()
    with domain.connect(DATABASE_NAME, write=True) as connection:
        current = _require_coach_session(connection, session_id, role)
        next_target = changes.get("target_mode", current["target_mode"])
        if "student_id" in changes:
            if next_target == "real" and changes["student_id"]:
                profile = require_student(connection, changes["student_id"], role)
                changes["student_name"] = profile.get("name") or ""
            else:
                changes["student_id"] = None
                changes["student_name"] = ""
        elif next_target == "virtual":
            changes["student_id"] = None
            changes["student_name"] = ""
        updated = coach_store.update_session(connection, session_id, _coach_owner_id(role), changes)
        if updated is None:
            raise BusinessError(404, "COACH_SESSION_NOT_FOUND", "没有找到这条谈单教练会话")
        return CoachSessionView.model_validate(updated)
@router.delete(API_PREFIX + "/coach/sessions/{session_id}", description="删除一条谈单教练会话。")
def coach_delete_session(session_id: str, role: CurrentRole) -> dict:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        _require_coach_session(connection, session_id, role)
        coach_store.delete_session(connection, session_id, _coach_owner_id(role))
        return {"ok": True, "id": session_id}
@router.post(API_PREFIX + "/coach/sessions/{session_id}/chat/stream", responses=PAPER_RESPONSES)
def coach_chat_stream(session_id: str, body: CoachChatStreamRequest, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        row = _require_coach_session(connection, session_id, role)
        ctx = (
            coach_service.student_context(connection, row["student_id"])
            if row.get("target_mode") == "real" and row.get("student_id")
            else None
        )

    use_kb = row["use_kb"] if body.use_kb is None else body.use_kb
    student_brief = ctx["brief_text"] if ctx else ""

    if body.action == "resume":
        stamp = datetime.now().astimezone().isoformat()
        with domain.connect(DATABASE_NAME, write=True) as connection:
            current = _require_coach_session(connection, session_id, role)
            messages = list(current.get("messages") or [])
            messages.append(
                {
                    "id": "cm_" + uuid.uuid4().hex[:12],
                    "role": "user",
                    "content": "【继续陪练】教练先退场，接着刚才的进度继续。",
                    "view_state": "train",
                    "emotion": None,
                    "kb_refs": [],
                    "created_at": stamp,
                }
            )
            assistant_msg = {
                "id": "cm_" + uuid.uuid4().hex[:12],
                "role": "assistant",
                "content": "行，那咱们接着说。",
                "view_state": "train",
                "emotion": None,
                "kb_refs": [],
                "created_at": stamp,
            }
            messages.append(assistant_msg)
            updated = coach_store.update_session(
                connection,
                session_id,
                _coach_owner_id(role),
                {"messages": messages, "view_state": "train", "updated_at": stamp},
            )

        async def _resume(emit):
            await emit("meta", {"session_id": session_id, "mode": "train", "view_state": "train", "kb_refs": [], "model": "local"})
            await emit("delta", {"text": assistant_msg["content"]})

            class _Res:
                def model_dump(self, mode="json"):
                    return {"session_id": session_id, "message": assistant_msg, "emotion": None, "kb_refs": [], "session": updated}

            return _Res()

        return event_stream(_resume, (LLMGatewayError, BusinessError))

    view_state = "coach" if body.action == "summon" else row.get("view_state", "train")
    user_text = body.content.strip() or ("接下来我该怎么做？" if body.action == "summon" else "")
    if not user_text:
        raise BusinessError(400, "EMPTY_MESSAGE", "请输入沟通内容")

    history = [*list(row.get("messages") or []), {"role": "user", "content": user_text}]
    recent_6000 = coach_service.format_dialogue(row.get("messages") or [], limit_chars=coach_service.MAX_COACH_VIEW_CHARS)
    llm_messages = coach_service.build_messages(
        row["mode"],
        style=row["style"],
        case_data=row.get("case") or {},
        view_state=view_state,
        history=history,
        student_brief=student_brief,
        recent_6000_chars=recent_6000,
    )

    async def _run(emit):
        return await _run_coach_stream(
            emit,
            role=role,
            session_id=session_id,
            mode=row["mode"],
            view_state=view_state,
            user_display=user_text,
            kb_query=user_text,
            use_kb=use_kb,
            llm_messages=llm_messages,
            student_brief=student_brief,
            agent_name="coach_summon" if body.action == "summon" else f"coach_{row['mode']}",
            tier="fast_text",
        )

    return event_stream(_run, (LLMGatewayError, BusinessError))
@router.post(API_PREFIX + "/coach/sessions/{session_id}/record/stream", responses=PAPER_RESPONSES)
def coach_record_stream(session_id: str, body: CoachRecordStreamRequest, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        row = _require_coach_session(connection, session_id, role)
        ctx = (
            coach_service.student_context(connection, row["student_id"])
            if row.get("target_mode") == "real" and row.get("student_id")
            else None
        )

    use_kb = row["use_kb"] if body.use_kb is None else body.use_kb
    kind_label = "外呼（电话邀约）" if body.kind == "outbound" else "谈单（面谈）"
    transcript = body.transcript.strip()
    user_display = f"【{kind_label}录音文字稿】共 {len(transcript):,} 字，已提交分析。"
    student_brief = ctx["brief_text"] if ctx else ""
    llm_messages = coach_service.build_messages(
        "record",
        style=row["style"],
        history=[{"role": "user", "content": transcript}],
        student_brief=student_brief,
        transcript_kind=body.kind,
    )

    async def _run(emit):
        return await _run_coach_stream(
            emit,
            role=role,
            session_id=session_id,
            mode="record",
            view_state=row.get("view_state", "train"),
            user_display=user_display,
            kb_query=f"{kind_label} {transcript[:600]}",
            use_kb=use_kb,
            llm_messages=llm_messages,
            student_brief=student_brief,
            agent_name="coach_record",
            tier="reasoning",
        )

    return event_stream(_run, (LLMGatewayError, BusinessError))
@router.post(API_PREFIX + "/coach/sessions/{session_id}/review/stream", responses=PAPER_RESPONSES)
def coach_review_stream(session_id: str, body: CoachReviewStreamRequest, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        row = _require_coach_session(connection, session_id, role)
        ctx = (
            coach_service.student_context(connection, row["student_id"])
            if row.get("target_mode") == "real" and row.get("student_id")
            else None
        )

    messages = list(row.get("messages") or [])
    if not messages:
        raise BusinessError(400, "EMPTY_DIALOGUE", "还没有陪练对话内容，无法生成复盘评价")
    use_kb = row["use_kb"] if body.use_kb is None else body.use_kb
    case_data = row.get("case") or {}
    dialogue = coach_service.format_dialogue(messages, limit_chars=coach_service.MAX_REVIEW_CHARS)
    student_brief = ctx["brief_text"] if ctx else ""
    llm_messages = coach_service.build_messages(
        "review",
        style=row["style"],
        case_data=case_data,
        history=[
            {
                "role": "user",
                "content": f"【案例设定】\n{coach_service.build_train_sys(case_data)}\n\n【刚才这轮陪练的全部对话】\n{dialogue}",
            }
        ],
        student_brief=student_brief,
    )

    async def _run(emit):
        return await _run_coach_stream(
            emit,
            role=role,
            session_id=session_id,
            mode="train",
            view_state="coach",
            user_display="（结束陪练，请教练点评）",
            kb_query=f"陪练复盘 六层共识 天龙八步 {dialogue[-500:]}",
            use_kb=use_kb,
            llm_messages=llm_messages,
            student_brief=student_brief,
            agent_name="coach_review",
            tier="reasoning",
        )

    return event_stream(_run, (LLMGatewayError, BusinessError))
@router.post(API_PREFIX + "/coach/sessions/{session_id}/save-followup", description="手动显式将谈单教练内容写入真实学生的「谈单跟进」或「续课跟进」。")
def coach_save_followup(session_id: str, body: CoachSaveFollowupRequest, role: CurrentRole) -> dict:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        row = _require_coach_session(connection, session_id, role)
        if row.get("target_mode") != "real" or not row.get("student_id"):
            raise BusinessError(400, "NOT_REAL_STUDENT", "只有关联真实学生的会话才能保存到学生跟进记录")
        student_id = row["student_id"]
        require_student(connection, student_id, role)
        record_date = body.record_date or DEMO_DAY
        if body.target_type == "renewal":
            payload = RenewalRecordInput(
                record_date=record_date,
                stage=body.stage,
                outcome=body.outcome,
                note=body.content.strip(),
            )
            saved_row = phase_c_store.save_record(
                connection, student_id, ACTORS[role], payload.model_dump(mode="json")
            )
            return {"ok": True, "target_type": "renewal", "student_id": student_id, "record": saved_row}
        followup_payload = FollowupInput(
            kind="followup",
            occurred_on=date.fromisoformat(record_date),
            channel=body.channel or "AI 谈单教练",
            contact_or_teacher=ACTORS[role],
            content=body.content.strip(),
            next_followup_date=date.fromisoformat(body.next_followup_date) if body.next_followup_date else None,
        )
        saved_event = domain.add_followup(connection, student_id, followup_payload.model_dump(mode="json"))
        return {"ok": True, "target_type": "followup", "student_id": student_id, "record": saved_event}
