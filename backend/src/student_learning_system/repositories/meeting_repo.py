# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

import json
from uuid import uuid4

from sqlalchemy import select

from student_learning_system.models.entities import ParentMeetingReport
from student_learning_system.repositories import domain_store as domain

from ._repo_registry import register as _register
from .common_repo import *


def _meeting(row):
    data = as_dict(row)
    if data is not None:
        for field in ("briefing", "extracted"):
            value = data.pop(field + "_json")
            data[field] = json.loads(value) if value is not None else None
    return data

def meeting(session, meeting_id):
    return _meeting(
        select_one(
            session, db.Meeting, db.Meeting.id == meeting_id, lock=session.info.get("write", False)
        )
    )

def meetings(session, student_id):
    return [
        _meeting(row)
        for row in session.scalars(
            select(db.Meeting)
            .where(db.Meeting.student_id == student_id)
            .order_by(
                db.Meeting.meeting_date.desc(), db.Meeting.created_at.desc(), db.Meeting.id.desc()
            )
        )
    ]

def add_meeting(
    session,
    student_id,
    meeting_date,
    mode,
    actor,
    *,
    date_from=None,
    date_to=None,
    briefing=None,
    transcript=None,
    extracted=None,
):
    return _meeting(
        add(
            session,
            db.Meeting,
            id="MTG-" + uuid4().hex,
            student_id=student_id,
            meeting_date=meeting_date,
            mode=mode,
            created_by=actor,
            date_from=date_from,
            date_to=date_to,
            briefing_json=encode(briefing) if briefing is not None else None,
            transcript=transcript,
            extracted_json=encode(extracted) if extracted is not None else None,
            created_at=now(),
        )
    )

def save_meeting_memory(session, meeting_id, transcript):
    row = select_one(session, db.Meeting, db.Meeting.id == meeting_id, lock=True)
    row.transcript = transcript
    # A past automatic summary need not describe the edited notes. Keep existing promises intact.
    row.extracted_json = None
    return _meeting(row)

def finish_meeting(session, meeting_id, transcript, extracted, mode):
    row = select_one(session, db.Meeting, db.Meeting.id == meeting_id, lock=True)
    row.transcript, row.extracted_json, row.mode = transcript, encode(extracted), mode
    return _meeting(row)

def promises(session, student_id):
    return [
        as_dict(row)
        for row in session.scalars(
            select(db.Promise)
            .where(db.Promise.student_id == student_id)
            .order_by(db.Promise.created_at.desc(), db.Promise.id)
        )
    ]

def promise(session, promise_id):
    return as_dict(
        select_one(
            session, db.Promise, db.Promise.id == promise_id, lock=session.info.get("write", False)
        )
    )

def add_promise(session, student_id, meeting_id, commitment):
    stamp = now()
    return as_dict(
        add(
            session,
            db.Promise,
            id="PRM-" + uuid4().hex,
            student_id=student_id,
            meeting_id=meeting_id,
            content=commitment["content"],
            owner=commitment["owner"],
            due_on=commitment["due_on"],
            status="open",
            created_at=stamp,
            updated_at=stamp,
        )
    )

def update_promise(session, promise_id, fields):
    row = select_one(session, db.Promise, db.Promise.id == promise_id, lock=True)
    if row is None:
        return None
    changed = False
    for field in ("status", "owner", "due_on"):
        if field in fields and getattr(row, field) != fields[field]:
            setattr(row, field, fields[field])
            changed = True
    if changed:
        row.updated_at = now()
    return as_dict(row)

def _monthly_report(row):
    data = as_dict(row)
    if data is not None:
        data["report"] = json.loads(data.pop("report_json"))
    return data

def free_lesson_ids(session, student_id, month):
    model = db.LessonAttendance
    return set(
        session.scalars(
            select(model.lesson_id).where(
                model.student_id == student_id,
                model.occurred_on.startswith(month + "-"),
                model.lesson_id.startswith("FB-"),
            )
        )
    )

def monthly_report(session, student_id, month):
    return _monthly_report(session.get(db.MonthlyReport, (student_id, month)))

def put_monthly_report(session, student_id, month, report, mode):
    # The unique key arbitrates concurrent creators; the first committed snapshot wins.
    row = db.MonthlyReport(
        student_id=student_id, month=month, report_json=encode(report), mode=mode, created_at=now()
    )
    if not insert_once(session, row):
        row = session.get(db.MonthlyReport, (student_id, month), populate_existing=True)
    return _monthly_report(row)

def _view(row):
    data = as_dict(row)
    if data is not None:
        for field in ("request", "source_summary", "parent_report", "teacher_brief"):
            data[field] = json.loads(data.pop(field + "_json"))
        data["wechat_sync_draft"] = data.get("wechat_sync_draft") or ""
    return data

def reports(session, student_id):
    return [
        _view(row)
        for row in session.scalars(
            select(ParentMeetingReport)
            .where(ParentMeetingReport.student_id == student_id)
            .order_by(
                ParentMeetingReport.meeting_date.desc(),
                ParentMeetingReport.created_at.desc(),
                ParentMeetingReport.id.desc(),
            )
        )
    ]

def report(session, student_id, report_id, *, lock=False):
    row = select_one(
        session,
        ParentMeetingReport,
        ParentMeetingReport.id == report_id,
        ParentMeetingReport.student_id == student_id,
        lock=lock,
    )
    return _view(row)

def _merge_missing_minutes(target, sources):
    for field in MINUTES_FIELDS:
        current = getattr(target, field)
        if current not in (None, ""):
            continue
        for source in sources:
            candidate = getattr(source, field)
            if candidate not in (None, ""):
                setattr(target, field, candidate)
                break

def save_report(session, student_id, actor, values):
    """Upsert by (student_id, meeting_date), preserving existing minutes on overwrite."""
    query = (
        select(ParentMeetingReport)
        .where(
            ParentMeetingReport.student_id == student_id,
            ParentMeetingReport.meeting_date == values["meeting_date"],
        )
        .order_by(ParentMeetingReport.created_at.desc(), ParentMeetingReport.id.desc())
    )
    if session.bind and session.bind.dialect.name != "sqlite":
        query = query.with_for_update()
    existing = list(session.scalars(query))
    now_value = domain.now()
    if existing:
        record = existing[0]
        extras = existing[1:]
        if extras:
            _merge_missing_minutes(record, extras)
            for duplicate in extras:
                session.delete(duplicate)
            session.flush()
        record.subject = values["subject"]
        record.plan_id = values["plan_id"]
        record.meeting_goal = values["meeting_goal"]
        record.wechat_sync_draft = values.get("wechat_sync_draft", "")
        record.request_json = domain.encode(values["request"])
        record.source_summary_json = domain.encode(values["source_summary"])
        record.parent_report_json = domain.encode(values["parent_report"])
        record.teacher_brief_json = domain.encode(values["teacher_brief"])
        record.created_by = actor
        record.created_at = now_value
        session.flush()
        return _view(record)

    record = add(
        session,
        ParentMeetingReport,
        id="PMR-" + uuid4().hex,
        student_id=student_id,
        meeting_date=values["meeting_date"],
        subject=values["subject"],
        plan_id=values["plan_id"],
        meeting_goal=values["meeting_goal"],
        wechat_sync_draft=values.get("wechat_sync_draft", ""),
        request_json=domain.encode(values["request"]),
        source_summary_json=domain.encode(values["source_summary"]),
        parent_report_json=domain.encode(values["parent_report"]),
        teacher_brief_json=domain.encode(values["teacher_brief"]),
        parent_sentiment=None,
        parent_feedback="",
        agreed_actions="",
        next_follow_up_date=None,
        wechat_sync_text="",
        minutes_updated_at=now_value,
        created_by=actor,
        created_at=now_value,
    )
    return _view(record)

def save_minutes(session, student_id, report_id, expected_updated_at, changes):
    row = select_one(
        session,
        ParentMeetingReport,
        ParentMeetingReport.id == report_id,
        ParentMeetingReport.student_id == student_id,
        lock=True,
    )
    if row is None:
        return None
    if row.minutes_updated_at != expected_updated_at:
        raise ValueError("纪要已被其他人更新，请刷新后再保存")
    for field, value in changes.items():
        setattr(row, field, value.isoformat() if field == "next_follow_up_date" and value else value)
    row.minutes_updated_at = domain.now()
    session.flush()
    return _view(row)

def delete_report(session, student_id, report_id):
    row = select_one(
        session,
        ParentMeetingReport,
        ParentMeetingReport.id == report_id,
        ParentMeetingReport.student_id == student_id,
        lock=True,
    )
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True

__repo_exports__ = ['_meeting', 'meeting', 'meetings', 'add_meeting', 'save_meeting_memory', 'finish_meeting', 'promises', 'promise', 'add_promise', 'update_promise', '_monthly_report', 'free_lesson_ids', 'monthly_report', 'put_monthly_report', '_view', 'reports', 'report', '_merge_missing_minutes', 'save_report', 'save_minutes', 'delete_report']
_register(globals(), __repo_exports__)
