# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_coach import _coach_campus, _coach_owner_id

router = APIRouter()
@router.get(API_PREFIX + "/coach/meta", description="获取谈单教练 Prompt 元信息、快捷问题、预设与资产数量。")
def coach_meta(role: CurrentRole) -> dict:
    meta = coach_service.prompt_meta()
    llm_tier = llm_gateway.resolve_tier_config("fast_text")
    return {
        **meta,
        "assets": coach_kb_service.asset_counts(),
        "llm_status": {
            "configured": llm_tier["configured"],
            "mode": llm_tier["mode"],
            "model": llm_tier["model"],
            "base_url_host": llm_tier["base_url_host"],
        },
        "role": role,
    }
@router.get(API_PREFIX + "/coach/kb/search", description="检索谈单知识库 133 篇切片。")
def coach_kb_search(
    role: CurrentRole,
    q: str = Query(default="", max_length=200),
    top_k: int = Query(default=3, ge=1, le=10),
) -> list[dict]:
    _ = role
    return coach_kb_service.search_kb(q, top_k=top_k)
@router.get(API_PREFIX + "/coach/kb/docs/{doc_id}", description="获取单篇知识库切片全文。")
def coach_kb_doc(doc_id: str, role: CurrentRole) -> dict:
    _ = role
    doc = coach_kb_service.get_kb_doc(doc_id)
    if doc is None:
        raise BusinessError(404, "KB_DOC_NOT_FOUND", "没有找到该知识库切片")
    return doc
@router.get(API_PREFIX + "/coach/learn", description="获取顾问或管理学习中心课程目录。")
def coach_learn_index(role: CurrentRole, track: LearnTrack = Query(default="consultant")) -> list[dict]:
    _ = role
    return coach_kb_service.list_learn_index(track)
@router.get(API_PREFIX + "/coach/learn/{track}/{filename}", description="获取单节学习中心课程内容。")
def coach_learn_lesson(track: LearnTrack, filename: str, role: CurrentRole) -> dict:
    _ = role
    lesson = coach_kb_service.get_learn_lesson(track, filename)
    if lesson is None:
        raise BusinessError(404, "LEARN_LESSON_NOT_FOUND", "没有找到该课程内容")
    return lesson
@router.get(API_PREFIX + "/coach/cases", description="列出当前角色保存的自定义陪练案例。")
def coach_list_cases(role: CurrentRole) -> list[CoachCaseView]:
    with domain.connect(DATABASE_NAME) as connection:
        rows = coach_store.list_cases(connection, _coach_owner_id(role), _coach_campus(role))
        return [CoachCaseView.model_validate(row) for row in rows]
@router.post(API_PREFIX + "/coach/cases", description="保存自定义虚拟陪练案例。")
def coach_create_case(body: CoachCaseCreate, role: CurrentRole) -> CoachCaseView:
    stamp = datetime.now().astimezone().isoformat()
    with domain.connect(DATABASE_NAME, write=True) as connection:
        row = coach_store.create_case(
            connection,
            owner_id=_coach_owner_id(role),
            campus=_coach_campus(role),
            name=body.name.strip(),
            case=body.case.model_dump(mode="json"),
            stamp=stamp,
        )
        return CoachCaseView.model_validate(row)
@router.delete(API_PREFIX + "/coach/cases/{case_id}", description="删除自定义陪练案例。")
def coach_delete_case(case_id: str, role: CurrentRole) -> dict:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        ok = coach_store.delete_case(connection, case_id, _coach_owner_id(role))
        if not ok:
            raise BusinessError(404, "COACH_CASE_NOT_FOUND", "没有找到该案例")
        return {"ok": True, "id": case_id}
@router.get(API_PREFIX + "/coach/students/{student_id}/context", description="只读预览真实学生喂给谈单教练的精简档案摘要。")
def coach_student_context(student_id: str, role: CurrentRole) -> dict:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        ctx = coach_service.student_context(connection, student_id)
        if ctx is None:
            raise BusinessError(404, "STUDENT_NOT_FOUND", "没有该学生")
        return ctx
def _coach_sse_error_text(exc: Exception) -> str:
    if isinstance(exc, LLMGatewayError):
        return exc.message
    if isinstance(exc, BusinessError):
        return exc.message
    return "谈单教练响应失败，请稍后重试或检查后端日志"
