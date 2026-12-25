# Domain-specific route helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403
from .helpers_common import lesson


def require_feedback_access(lesson_id, student_id, role):
    if campus_scope(role) is not None:
        with domain.connect(DATABASE_NAME) as connection:
            require_student(connection, student_id, role)
    if student_id not in DEMO_STUDENTS:
        raise BusinessError(404, "STUDENT_NOT_FOUND", "没有该学生")
    lesson(lesson_id)
    if ATTENDANCE[student_id] != "present":
        raise BusinessError(409, "ABSENT", "学生请假，不能记录个人授课")


def save_classroom_feedback(connection, student_id, data):
    if "raw" in data:
        summary = PastedSummary.model_validate(data)
        lesson_date = summary.lesson_date
        if isinstance(lesson_date, datetime):
            if lesson_date.tzinfo is not None:
                lesson_date = lesson_date.astimezone(catalog_service.LOCAL_TZ)
            lesson_date = lesson_date.date()
        draft = class_feedback.generate(
            FeedbackDraftInput(
                subject=summary.subject, lesson_date=lesson_date, raw_note=summary.raw
            ),
            strict=True,
        )
        tags = draft.structured_tags
        data = FreeFeedback(
            subject=summary.subject,
            occurred_on=lesson_date,
            raw_note=summary.raw,
            classroom_performance="；".join(tags.highlights)[:500],
            homework_assigned=tags.homework_and_status[:500],
            structured_tags=tags,
        ).model_dump(mode="json")
        data["parent_card"] = draft.parent_card.model_dump(mode="json")
        data["ai_analysis"] = dict(
            covered_topics_summary="；".join(tags.covered_kps)[:500],
            student_performance="；".join(tags.highlights)[:500],
            homework_note=tags.homework_and_status[:500],
            risk_signals=tags.stuck_points[:20],
            mode=draft.mode,
        )
        # The legacy paste route saves evidence and the unreviewed AI card together.
        data["status"] = "draft"
    if data.get("parent_card"):
        card = class_feedback.render(
            ParentCard.model_validate(data["parent_card"]), data["occurred_on"]
        )
        data["parent_card"] = card.model_dump(mode="json")
        if data.get("status") != "draft":
            data["parent_wechat_final"] = card.plain_text
    return domain.add_free_feedback(connection, student_id, data)


def save_followup(connection, student_id, data):
    if data["kind"] == "trial":
        data["lesson_type"] = "trial"
        if data.get("parent_card") or data.get("structured_tags"):
            data["status"] = "confirmed"
        if data.get("parent_card"):
            card = class_feedback.render(
                ParentCard.model_validate(data["parent_card"]), data["occurred_on"]
            )
            data["parent_card"] = card.model_dump(mode="json")
            data["subject"] = card.subject
    return domain.add_followup(connection, student_id, data)
