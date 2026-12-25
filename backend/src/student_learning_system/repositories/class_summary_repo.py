# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

from sqlalchemy.exc import IntegrityError

from student_learning_system.models.entities import Feedback
from student_learning_system.repositories.base_repo import is_duplicate

from ._repo_registry import register as _register
from .common_repo import *


class FeedbackConflictError(Exception):
    pass

def archived_feedback_keys(session, student_ids, through):
    statement = select(db.StudentEvent.student_id, db.StudentEvent.event).where(
        db.StudentEvent.student_id.in_(student_ids)
    )
    for student_id, content in session.execute(statement):
        event = json.loads(content)
        if event["kind"] == "feedback" and event["occurred_at"][:10] <= through:
            yield student_id, event.get("lesson_id") or event["source_id"]

def recent_parent_feedback(session, student_ids, since, through):
    statement = (
        select(db.StudentEvent.student_id, db.StudentEvent.event)
        .where(
            db.StudentEvent.student_id.in_(student_ids),
            db.StudentEvent.occurred_at >= since,
            db.StudentEvent.occurred_at < through + "\uffff",
        )
        .order_by(db.StudentEvent.occurred_at.desc(), db.StudentEvent.source_id.desc())
    )
    for student_id, content in session.execute(statement):
        if feedback := json.loads(content).get("parent_feedback"):
            yield student_id, feedback

def _record_event(session, student_id, occurred_on, source_id, **fields):
    occurred_at = occurred_on + now()[10:]
    event = dict(
        source_id=source_id, occurred_at=occurred_at, revision=1, observations=[], **fields
    )
    add(
        session,
        db.StudentEvent,
        student_id=student_id,
        source_id=source_id,
        occurred_at=occurred_at,
        event=encode(event),
    )
    return event

def add_followup(session, student_id, data):
    next_date = data.get("next_followup_date")
    if next_date:
        update_student_profile(session, student_id, {"next_followup_date": next_date})
    return _record_event(
        session,
        student_id,
        source_id="FU-" + uuid4().hex,
        text=data["content"],
        next_action=next_date or "",
        **data,
    )

def add_free_feedback(session, student_id, data):
    lesson_id = f"FB-{student_id}-{uuid4().hex}"
    add(
        session,
        db.LessonAttendance,
        student_id=student_id,
        lesson_id=lesson_id,
        occurred_on=data["occurred_on"],
        attendance=data["attendance"],
    )
    evidence = {
        key: data[key]
        for key in ("classroom_performance", "homework_assigned", "next_lesson_todo", "risk_flags")
    }
    return _record_event(
        session,
        student_id,
        data["occurred_on"],
        lesson_id,
        kind="feedback",
        lesson_id=lesson_id,
        subject=data["subject"],
        topic=data["topic"],
        text=data["raw_note"],
        raw_note=data["raw_note"],
        ai_analysis=data.get("ai_analysis"),
        internal_evidence=evidence,
        summary=(data["classroom_performance"] or data["raw_note"])[:120],
        parent_wechat_final=data["parent_wechat_final"],
        parent_card=data.get("parent_card"),
        structured_tags=data.get("structured_tags"),
        lesson_type=data.get("lesson_type", "regular"),
        status=data.get("status", "confirmed")
        if data.get("parent_card") or data.get("structured_tags")
        else None,
        attendance=data["attendance"],
        next_action=data["next_lesson_todo"],
    )

def add_lesson_summary(session, student_id, data, needs_review):
    lesson_id = f"LS-{uuid4().hex}"
    extract = data["extract"]
    summary = extract.get("one_line_summary") or extract.get("parent_card", {}).get("headline", "")
    return _record_event(
        session,
        student_id,
        data["lesson_date"],
        lesson_id,
        kind="feedback",
        lesson_id=lesson_id,
        subject=data["subject"],
        topic=data.get("topic") or "",
        text=data["raw_text"],
        raw_note=data["raw_text"],
        summary=summary,
        next_action="",
        lesson_extract=data["extract"],
        needs_review=needs_review,
        status="confirmed",
    )

def update_event_payload(session, source_id, event):
    row = session.get(db.StudentEvent, source_id)
    if row is None:
        raise ValueError("找不到课堂总结事件")
    if row.occurred_at != event["occurred_at"]:
        row.occurred_at = event["occurred_at"]
        attendance = session.get(db.LessonAttendance, (event.get("lesson_id") or source_id, row.student_id))
        if attendance is not None:
            attendance.occurred_on = row.occurred_at[:10]
    row.event = encode(event)
    session.flush()
    return event

def lesson_feedback_event(session, student_id, source_id, *, lock=False):
    row = select_one(
        session, db.StudentEvent,
        db.StudentEvent.student_id == student_id,
        db.StudentEvent.source_id == source_id,
        lock=lock,
    )
    if row:
        event = json.loads(row.event)
        if event["kind"] == "feedback":
            return event
    return None

def delete_lesson_feedback_event(session, student_id, event):
    source_id = event["source_id"]
    session.execute(delete(db.TeachingPlanSummaryLink).where(
        db.TeachingPlanSummaryLink.lesson_summary_id == source_id,
    ))
    if source_id == event.get("lesson_id"):
        attendance = session.get(db.LessonAttendance, (source_id, student_id))
        if attendance:
            session.delete(attendance)
    session.delete(session.get(db.StudentEvent, source_id))

def events(session, student_id, *, include_demo=True):
    items = [
        json.loads(value)
        for value in session.scalars(
            select(db.StudentEvent.event)
            .where(db.StudentEvent.student_id == student_id)
            .order_by(db.StudentEvent.occurred_at.desc(), db.StudentEvent.source_id.desc())
        )
    ]
    for table, draft_text, text in (
        (
            db.PaperAnalysisReport,
            "生成试卷分析报告（待人工确认）",
            "生成试卷分析报告（已确认归档）",
        ),
        (db.DiagnosticReport, "生成学情诊断报告（待人工确认）", "生成学情诊断报告（已确认基线）"),
    ):
        pending = [event for event in items if event.get("text") == draft_text]
        if pending:
            confirmed = set(
                session.scalars(
                    select(table.id).where(
                        table.student_id == student_id,
                        table.status == "confirmed",
                        table.id.in_([event["source_id"] for event in pending]),
                    )
                )
            )
            for event in pending:
                if event["source_id"] in confirmed:
                    _confirmed_event(event, text)
    if (
        include_demo
        and student_id == "S001"
        and not any(event["source_id"] == "A1" for event in items)
    ):
        items.append(
            dict(
                kind="assessment",
                occurred_at="2026-09-02T09:00:00+08:00",
                source_id="A1",
                revision=1,
                text="入学测评：一次函数应用题需要提示。",
                observations=[],
                next_action="安排专项练习",
            )
        )
    return items

def all_feedback(database):
    with connect(database) as session:
        return {
            row.sid: json.dumps(row.content, ensure_ascii=False)
            for row in session.scalars(select(Feedback))
        }

def student_feedback(session, student_id):
    return session.scalar(select(Feedback.content).where(Feedback.sid == student_id))

def archive_feedback(database, student_id, key, digest, content):
    try:
        with connect(database, write=True) as session:
            session.add(
                Feedback(sid=student_id, idem=key, digest=digest, content=json.loads(content))
            )
        return content
    except IntegrityError as exc:
        if not is_duplicate(exc):
            raise

    with connect(database) as session:
        previous = session.scalar(select(Feedback).where(Feedback.idem == key))
        if previous is None:
            raise FeedbackConflictError("ALREADY_SUBMITTED")
        if previous.digest != digest:
            raise FeedbackConflictError("KEY_REUSED")
        return json.dumps(previous.content, ensure_ascii=False)

__repo_exports__ = ['FeedbackConflictError', 'archived_feedback_keys', 'recent_parent_feedback', '_record_event', 'add_followup', 'add_free_feedback', 'add_lesson_summary', 'update_event_payload', 'lesson_feedback_event', 'delete_lesson_feedback_event', 'events', 'all_feedback', 'student_feedback', 'archive_feedback']
_register(globals(), __repo_exports__)
