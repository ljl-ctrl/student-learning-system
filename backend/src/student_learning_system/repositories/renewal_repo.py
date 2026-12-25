# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

from student_learning_system.repositories import domain_store as domain

from ._repo_registry import register as _register
from .common_repo import *


def _package_data(row):
    data = as_dict(row)
    data["subjects"] = json.loads(data.pop("subjects_json"))
    return data

def package(session, package_id):
    row = session.get(db.StudentPackage, package_id)
    return _package_data(row) if row else None

def add_package(session, student_id, data):
    values = dict(data)
    values["subjects_json"] = encode(values.pop("subjects"))
    values["as_of"] = values["as_of"] or DEMO_DAY
    if values["remaining_lessons"] is None:
        values["remaining_lessons"] = max(
            0.0, (values["total_lessons"] or 0) - (values["used_lessons"] or 0)
        )
    return _package_data(
        add(session, db.StudentPackage, student_id=student_id, id="PK-" + uuid4().hex, **values)
    )

def update_package(session, package_id, changes):
    row = select_one(session, db.StudentPackage, db.StudentPackage.id == package_id, lock=True)
    if row is None:
        return None
    for key, value in changes.items():
        if key == "subjects":
            row.subjects_json = encode(value)
        else:
            setattr(row, key, value)
    session.flush()
    return _package_data(row)

def student_packages(session, student_id=None, *, student_ids=None):
    statement = select(db.StudentPackage)
    if student_id is not None:
        statement = statement.where(db.StudentPackage.student_id == student_id)
    if student_ids is not None:
        statement = statement.where(db.StudentPackage.student_id.in_(student_ids))
    return [_package_data(row) for row in session.scalars(statement)]

def _scores(student_id=None, *, prefer_submission=False):
    paper, sub, exam = db.ExamPaper, db.ExamSubmission, db.Exam
    preferred = exists().where(
        paper.student_id == sub.student_id,
        paper.exam_id == sub.exam_id,
        paper.subject == sub.subject,
        paper.score.is_not(None),
    )
    papers = select(
        paper.student_id,
        paper.exam_id,
        paper.subject,
        paper.score,
        paper.full_score,
        literal("exam_paper").label("source"),
    ).where(paper.score.is_not(None))
    submissions = select(
        sub.student_id,
        sub.exam_id,
        sub.subject,
        sub.score,
        sub.full_score,
        literal("exam_submission").label("source"),
    ).where(sub.score.is_not(None))
    if prefer_submission:
        has_submission = exists().where(
            sub.student_id == paper.student_id,
            sub.exam_id == paper.exam_id,
            sub.subject == paper.subject,
            (sub.score.is_not(None) | (sub.status == "not_taken")),
        )
        papers = papers.where(~has_submission)
        submissions = submissions.where(sub.status != "not_taken")
    else:
        submissions = submissions.where(~preferred)
    if student_id is not None:
        papers = papers.where(paper.student_id == student_id)
        submissions = submissions.where(sub.student_id == student_id)
    scores = union_all(papers, submissions).subquery()
    return select(
        scores.c.exam_id,
        scores.c.subject,
        scores.c.score,
        scores.c.full_score,
        scores.c.source,
        scores.c.student_id,
        exam.title,
        exam.exam_date,
        exam.exam_type,
        exam.grade,
        exam.school,
        exam.region,
    ).join(exam, exam.id == scores.c.exam_id)

def scored_exams(session, student_id, *, prefer_submission=False):
    return [
        {key: value for key, value in row.items() if key != "student_id"}
        for row in session.execute(
            _scores(student_id, prefer_submission=prefer_submission).order_by(
                db.Exam.exam_date, db.Exam.id, "subject"
            )
        ).mappings()
    ]

def scored_exam_count(session, student_ids):
    scores = _scores().subquery()
    return session.scalar(
        select(func.count()).select_from(scores).where(scores.c.student_id.in_(student_ids))
    )

def closure(session, student_id):
    return as_dict(session.get(db.StudentClosure, student_id))

def closures(session, student_ids):
    return [
        as_dict(row)
        for row in session.scalars(
            select(db.StudentClosure).where(db.StudentClosure.student_id.in_(student_ids))
        )
    ]

def attendance(session, through, *, since=None, student_ids=None):
    statement = select(db.LessonAttendance).where(db.LessonAttendance.occurred_on <= through)
    if since is not None:
        statement = statement.where(db.LessonAttendance.occurred_on >= since)
    if student_ids is not None:
        statement = statement.where(db.LessonAttendance.student_id.in_(student_ids))
    return [
        as_dict(row)
        for row in session.scalars(
            statement.order_by(
                db.LessonAttendance.occurred_on,
                db.LessonAttendance.lesson_id,
                db.LessonAttendance.student_id,
            )
        )
    ]

def _report(row):
    data = as_dict(row)
    data["sections"] = json.loads(data.pop("sections_json"))
    return data

def save_report(session, student_id, actor, *, sections, **fields):
    return _report(
        add(
            session,
            db.RenewalReport,
            id="RR-" + uuid4().hex,
            student_id=student_id,
            created_at=domain.now(),
            created_by=actor,
            sections_json=domain.encode(sections),
            **fields,
        )
    )

def reports(session, student_id):
    table = db.RenewalReport
    rows = session.scalars(
        select(table)
        .where(table.student_id == student_id)
        .order_by(table.created_at.desc(), table.id.desc())
    )
    return [_report(row) for row in rows]

def save_record(session, student_id, actor, fields):
    return as_dict(
        add(
            session,
            db.RenewalRecord,
            id="RF-" + uuid4().hex,
            student_id=student_id,
            created_at=domain.now(),
            created_by=actor,
            **fields,
        )
    )

def records(session, student_id):
    table = db.RenewalRecord
    rows = session.scalars(
        select(table)
        .where(table.student_id == student_id)
        .order_by(table.record_date.desc(), table.created_at.desc(), table.id.desc())
    )
    return [as_dict(row) for row in rows]

__repo_exports__ = ['_package_data', 'package', 'add_package', 'update_package', 'student_packages', '_scores', 'scored_exams', 'scored_exam_count', 'closure', 'closures', 'attendance', '_report', 'save_report', 'reports', 'save_record', 'records']
_register(globals(), __repo_exports__)
