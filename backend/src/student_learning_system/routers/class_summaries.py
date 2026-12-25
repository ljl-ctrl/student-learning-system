# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_class_summaries import require_feedback_access, save_classroom_feedback
from .helpers_common import Mutation, write_event

router = APIRouter()
@router.post(API_PREFIX + "/students/{student_id}/feedback/draft", responses=LLM_ERROR_RESPONSES)
def draft_feedback(
    student_id: str, body: FeedbackDraftInput, role: CurrentRole
) -> FeedbackDraftView:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
    return class_feedback.generate(body, strict=True, fallback_on_invalid_response=True)
@router.post(API_PREFIX + "/students/{student_id}/feedback", responses=LLM_ERROR_RESPONSES)
def free_feedback(
    student_id: str,
    body: FreeFeedback | PastedSummary,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> TimelineEvent:
    return write_event(
        student_id, body, role, idempotency_key, "free-feedback", save_classroom_feedback
    )
@router.post(LESSON_SUMMARY_PATH + "/draft")
def draft_lesson_summary(
    student_id: str, body: LessonSummaryDraftInput, role: CurrentRole
) -> LessonSummaryDraftResponse:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        body = body.model_copy(update={
            "subject": diagnostic.normalize_subject_name(body.subject, profile["subjects"]),
            "grade": body.grade or profile["grade"],
        })
        plan_context = lesson_summary_context(connection, student_id, body)
    return lesson_summary_agent.generate(body, plan_context=plan_context)
@router.post(LESSON_SUMMARY_PATH + "/confirm")
def confirm_lesson_summary(
    student_id: str, body: LessonSummaryConfirmInput, role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> ConfirmedLessonSummary:
    mutation = Mutation(idempotency_key, "confirm-lesson-summary", role, student_id, body=body)
    needs_review, reasons, _ = validate_extract(body.extract, body.raw_text)
    if isinstance(body.extract, StructuredLessonSummary):
        meta = body.extract.meta
        raw_date, raw_subject = lesson_summary_agent.original_metadata(body.raw_text)
        meta.extracted_date = raw_date or meta.extracted_date
        meta.extracted_subject = raw_subject or meta.extracted_subject
        conflicts = lesson_summary_agent.metadata_conflicts(meta, body.lesson_date, body.subject)
        if conflicts:
            raise BusinessError(422, "LESSON_SUMMARY_METADATA_CONFLICT", "；".join(conflicts))
        meta.meta_conflicts = []
    if needs_review and not body.needs_review_acknowledged:
        raise BusinessError(422, "LESSON_SUMMARY_NEEDS_REVIEW", "；".join(reasons))
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        if previous := mutation.replay(connection, ConfirmedLessonSummary):
            return previous
        data = body.model_dump(mode="json")
        data["subject"] = diagnostic.normalize_subject_name(body.subject, profile["subjects"])
        plans_store.lock_student(connection, student_id)
        event = domain.add_lesson_summary(connection, student_id, data, needs_review)
        return mutation.finish(connection, save_lesson_summary_links(connection, student_id, event, role))
@router.patch(LESSON_SUMMARY_PATH + "/{summary_id}")
def revise_lesson_summary(
    student_id: str, summary_id: str, body: LessonSummaryRevisionInput, role: CurrentRole
) -> ConfirmedLessonSummary:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        event = require_lesson_feedback(connection, student_id, summary_id, body.expected_revision)
        raw = event.get("raw_note") or event["text"]
        existing = event.get("lesson_extract") or {}
        subject = event.get("subject") or ""
        lesson_date = date.fromisoformat(event["occurred_at"][:10])
        raw_date, raw_subject = lesson_summary_agent.original_metadata(raw)
        if body.correct_metadata:
            meta = existing.get("meta") or {}
            subject = diagnostic.normalize_subject_name(
                raw_subject or meta.get("extracted_subject") or subject, profile["subjects"]
            )
            resolved_date = raw_date or meta.get("extracted_date")
            if resolved_date:
                lesson_date = date.fromisoformat(str(resolved_date))
        if body.correct_metadata and "knowledge_mastery" in existing:
            extract = StructuredLessonSummary.model_validate(existing)
            plan_context = None
        else:
            parse_subject = subject or raw_subject
            if not parse_subject:
                raise BusinessError(422, "LESSON_SUMMARY_SUBJECT_REQUIRED", "原记录和原文均未提供科目")
            draft_input = LessonSummaryDraftInput(
                raw_text=raw, subject=parse_subject, lesson_date=lesson_date, grade=profile["grade"],
            )
            plan_context = lesson_summary_context(connection, student_id, draft_input)
            extract = None
    if extract is None:
        extract = lesson_summary_agent.generate(draft_input, plan_context=plan_context).extract
    if body.correct_metadata:
        subject = diagnostic.normalize_subject_name(
            raw_subject or extract.meta.extracted_subject or subject, profile["subjects"]
        )
        lesson_date = raw_date or extract.meta.extracted_date or lesson_date
        if diagnostic.normalize_subject_name(subject) != diagnostic.normalize_subject_name(event.get("subject")):
            if "knowledge_mastery" in existing:
                extract.plan_linkage.matched_items = []
                extract.plan_linkage.matched_plan_version = None
    extract.meta.extracted_date = raw_date or extract.meta.extracted_date
    extract.meta.extracted_subject = raw_subject or extract.meta.extracted_subject
    extract.meta.meta_conflicts = lesson_summary_agent.metadata_conflicts(extract.meta, lesson_date, subject)
    needs_review, reasons, _ = validate_extract(extract, raw)
    if needs_review:
        raise BusinessError(422, "LESSON_SUMMARY_NEEDS_REVIEW", "；".join(reasons))
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        plans_store.lock_student(connection, student_id)
        event = require_lesson_feedback(
            connection, student_id, summary_id, body.expected_revision, lock=True
        )
        event.update(
            subject=subject or event.get("subject"),
            occurred_at=lesson_date.isoformat() + event["occurred_at"][10:],
            lesson_extract=extract.model_dump(mode="json"),
            summary=extract.one_line_summary,
            needs_review=bool(extract.meta.meta_conflicts),
            revision=event["revision"] + 1,
            status="confirmed",
        )
        if body.correct_metadata:
            plans_store.remove_other_subject_links(connection, student_id, event)
        return save_lesson_summary_links(connection, student_id, event, role)
@router.delete(LESSON_SUMMARY_PATH + "/{summary_id}", status_code=204)
def delete_lesson_summary(student_id: str, summary_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        plans_store.lock_student(connection, student_id)
        event = domain.lesson_feedback_event(connection, student_id, summary_id, lock=True)
        if event is None:
            raise BusinessError(404, "LESSON_SUMMARY_NOT_FOUND", "找不到该课堂总结")
        domain.delete_lesson_feedback_event(connection, student_id, event)
@router.post(
    API_PREFIX + "/ai/feedback/parse",
    summary="生成待老师确认的课堂证据与家长微信草稿",
    description="所有角色均可对到课学生使用。解析不会写入档案或完成待办。",
)
def parse(body: ParseInput, role: CurrentRole) -> ParseResponse:
    require_feedback_access(body.lesson_id, body.student_id, role)
    if body.subject != SUBJECT:
        raise BusinessError(422, "SUBJECT_MISMATCH", "学科与课次不一致")
    return parse_feedback(body)
@router.post(
    API_PREFIX + "/lessons/{lesson_id}/students/{student_id}/feedback",
    description="双轨提交同时提供 raw_note、internal_evidence 和 parent_wechat_final。也接受仅含课堂原文和下次安排的提交。",
)
def submit(
    lesson_id: str, student_id: str, body: Input, role: CurrentRole, idempotency_key: IdempotencyKey
) -> Receipt:
    require_feedback_access(lesson_id, student_id, role)
    if body.lesson_version != 1:
        raise BusinessError(409, "STALE", "请刷新当前课次")
    evidence = body.internal_evidence
    next_action = body.next_action
    if evidence is not None:
        if "next_action" not in body.model_fields_set:
            next_action = evidence.next_lesson_todo
        serialized = body.model_dump_json()
    else:
        # Keep the original F1 digest for retries against databases created before 0.2.
        serialized = body.model_dump_json(
            exclude={"raw_note", "internal_evidence", "parent_wechat_final"}
        )

    digest = hashlib.sha256((lesson_id + "|" + student_id + "|" + serialized).encode()).hexdigest()
    receipt = Receipt(
        lesson_version=body.lesson_version,
        raw=body.raw or body.raw_note.strip(),
        next_action=next_action,
        raw_note=body.raw_note or body.raw,
        internal_evidence=evidence.model_dump() if evidence else None,
        parent_wechat_final=body.parent_wechat_final,
        id="FB-" + uuid.uuid4().hex,
        lesson_id=lesson_id,
        student_id=student_id,
        created_at=domain.demo_now(),
        revision=1,
    )
    try:
        archived = archive_feedback(
            DATABASE_NAME, student_id, idempotency_key, digest, receipt.model_dump_json()
        )
    except FeedbackConflictError as exc:
        code = exc.args[0]
        message = "同一幂等键对应不同请求" if code == "KEY_REUSED" else "本节课该生已有反馈"
        raise BusinessError(409, code, message) from exc
    return Receipt.model_validate_json(archived)
def lesson_summary_context(connection, student_id, body):
    _, extracted_subject = lesson_summary_agent.original_metadata(body.raw_text)
    plan = plans_store.current(
        connection, student_id, extracted_subject or body.subject, {"raw_note": body.raw_text}
    )
    if plan is None:
        return None
    snapshot = plan.snapshot
    data = snapshot["plan"]
    return {
        "version_label": f"{data['subject']} · v{plan.version}",
        "plan_title": data["title"][:200],
        "plan_id": plan.plan_group_id,
        "version": plan.version,
        "items": [
            {
                "plan_item_id": item_id,
                "lesson_no": item["seq"],
                "topic": item["topic"],
                "normalized_chapters": item.get("normalized_chapters", []),
            }
            for item_id, item in zip(snapshot["item_ids"], data["items"], strict=True)
        ],
    }
def save_lesson_summary_links(connection, student_id, event, role):
    plan = plans_store.current(connection, student_id, event["subject"], event)
    event, completed = plans_store.auto_link_lesson_summary(
        connection, student_id, event, ACTORS[role], plan
    )
    domain.update_event_payload(connection, event["source_id"], event)
    return ConfirmedLessonSummary.model_validate({**event, "completed_plan_items": completed})
def require_lesson_feedback(connection, student_id, summary_id, revision, *, lock=False):
    event = domain.lesson_feedback_event(connection, student_id, summary_id, lock=lock)
    if event is None:
        raise BusinessError(404, "LESSON_SUMMARY_NOT_FOUND", "找不到该课堂总结")
    if event["revision"] != revision:
        raise BusinessError(409, "STALE_LESSON_SUMMARY", "课堂总结已更新，请刷新后重试")
    return event
