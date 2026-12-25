"""Historical exam evidence and exam reminder rules."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from student_learning_system.models.student_stage import ACTIVE
from student_learning_system.repositories import domain_store as domain
from student_learning_system.schemas.feedback import Model

Name = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Code = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]
Subjects = Annotated[list[Name], Field(min_length=1, max_length=30)]
SelfReport = Literal["understood", "not_understood", "unexpressed", "no_record"]
Judgment = Literal["mastered", "partial", "weak", "unrated", "no_record"]
LOCAL_TZ = timezone(timedelta(hours=8))
ExamType = Literal[
    "midterm_1", "final_1", "midterm_2", "final_2", "monthly", "mock", "zhongkao", "gaokao", "unit"
]
ExamStatus = Literal["upcoming", "ongoing", "completed"]


class HistoryItem(Model):
    id: str
    student_id: str
    kp_code: str
    occurred_at: datetime
    source_kind: Literal["feedback", "assessment", "exam", "practice"]
    source_id: str
    taught: bool | None
    self_report: SelfReport
    teacher_judgment: Judgment
    check_correct: int | None
    check_total: int | None
    quote: str | None
    note: str | None

    @model_validator(mode="after")
    def normalize_time(self):
        if self.occurred_at.tzinfo is None:
            self.occurred_at = self.occurred_at.replace(tzinfo=LOCAL_TZ)
        self.occurred_at = self.occurred_at.astimezone(LOCAL_TZ)
        return self


def _history_from_feedback(receipt):
    if receipt is None:
        return []
    common = dict(
        student_id=receipt.student_id,
        source_kind="feedback",
        source_id=receipt.id,
        occurred_at=receipt.created_at,
    )
    if receipt.internal_evidence is not None:
        return [
            HistoryItem(
                **common,
                id=f"{receipt.id}:{point.kp_code}",
                kp_code=point.kp_code,
                taught=point.taught_in_class,
                self_report=point.student_self_report,
                teacher_judgment=point.teacher_judgment,
                check_correct=point.check_correct,
                check_total=point.check_total,
                quote=point.evidence_quote,
                note=point.weakness_note,
            )
            for point in receipt.internal_evidence.knowledge_points
            if point.kp_code is not None
        ]
    judgments = {
        "unknown": "unrated",
        "needs_help": "weak",
        "with_hint": "partial",
        "independent": "mastered",
    }
    return [
        HistoryItem(
            **common,
            id=f"{receipt.id}:{obs.point_id}",
            kp_code=obs.point_id,
            taught=None,
            self_report="unexpressed"
            if obs.self_report in ("unknown", "uncertain")
            else obs.self_report,
            teacher_judgment=judgments[obs.teacher_view],
            quote="",
            note=receipt.next_action,
            check_correct=obs.independent_check.correct
            if obs.independent_check is not None
            else None,
            check_total=obs.independent_check.total if obs.independent_check is not None else None,
        )
        for obs in receipt.observations
    ]


def archived_evidence(student_id, *, connection, receipt=None, kp_code=None):
    records = [
        HistoryItem.model_validate(record)
        for record in domain.kp_history(connection, student_id, kp_code)
    ]
    records.extend(
        record
        for record in _history_from_feedback(receipt)
        if kp_code is None or record.kp_code == kp_code
    )
    return sorted(records, key=lambda record: (record.occurred_at, record.id))


def _unique_subjects(subjects):
    if len(set(subjects)) != len(subjects):
        raise ValueError("subjects must be unique")


class ExamInput(Model):
    id: Code | None = None
    title: Name
    exam_type: ExamType
    exam_date: date
    academic_year: Name
    region: str = Field(default="", max_length=120)
    school: str = Field(default="", max_length=120)
    grade: Name
    subjects: Subjects

    @model_validator(mode="after")
    def unique_subjects(self):
        _unique_subjects(self.subjects)
        return self


class ExamPatch(Model):
    exam_date: date | None = None
    region: str | None = Field(default=None, max_length=120)
    school: str | None = Field(default=None, max_length=120)
    grade: Name | None = None
    subjects: Subjects | None = None

    @model_validator(mode="after")
    def valid_changes(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("exam fields cannot be null")
        if self.subjects is not None:
            _unique_subjects(self.subjects)
        return self


class Exam(ExamInput):
    id: Code
    status: ExamStatus


def exam_status(exam_date, today):
    if exam_date == today:
        return "ongoing"
    return "upcoming" if exam_date > today else "completed"


class ReminderRuleUpdate(Model):
    code: Code
    offset_days: int = Field(ge=-365, le=365, strict=True)
    enabled: bool = Field(strict=True)


class ReminderRule(ReminderRuleUpdate):
    id: Code
    label: str
    enabled: bool = Field(strict=False)


class RulesUpdate(Model):
    rules: list[ReminderRuleUpdate] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_rules(self):
        if len({rule.code for rule in self.rules}) != len(self.rules):
            raise ValueError("rule codes must be unique")
        return self


class Rules(Model):
    reminder_rules: list[ReminderRule]


class SubmissionInput(Model):
    status: Literal["missing", "uploaded", "analyzed", "communicated"]
    score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    full_score: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def valid_score(self):
        if self.score is not None and self.full_score is not None and self.score > self.full_score:
            raise ValueError("score > full_score")
        return self


class Submission(SubmissionInput):
    status: Literal["missing", "uploaded", "analyzed", "communicated", "not_taken"]
    exam_id: str
    student_id: str
    subject: str
    updated_at: datetime | None = None


class MissingStudent(Model):
    student_id: str
    subjects: list[str]


class Reminder(Model):
    exam_id: str
    exam_title: str
    exam_date: date
    rule_code: str
    label: str
    offset_days: int
    due_on: date
    missing_students: list[MissingStudent]


class ExamOverview(Model):
    today: date
    exams: list[Exam]
    reminder_rules: list[ReminderRule]
    active_reminders: list[Reminder]
    matrix: list[Submission]


class StudentReminder(Reminder):
    missing_subjects: list[str]
    submissions: list[Submission]


class StudentReminders(Model):
    student_id: str
    today: date
    items: list[StudentReminder]


def exam_subjects(exam, student):
    """Region is calendar metadata; enrollment has grade, school and subjects, but no region."""
    if student["status"] not in ACTIVE or exam.grade != student["grade"]:
        return []
    if exam.school and exam.school != student["school"]:
        return []
    return [subject for subject in exam.subjects if subject in student["subjects"]]


def build_exam_matrix(exams, students, submissions):
    saved = {(row["exam_id"], row["student_id"], row["subject"]): row for row in submissions}
    return [
        Submission.model_validate(
            saved.get((exam.id, student["id"], subject))
            or dict(exam_id=exam.id, student_id=student["id"], subject=subject, status="missing")
        )
        for exam in exams
        for student in students
        for subject in exam_subjects(exam, student)
    ]


def compute_exam_reminders(today, exams, rules, submissions):
    """Match pre-exam and same-day rules exactly; keep due collection rules active while papers are missing."""
    today = date.fromisoformat(today) if isinstance(today, str) else today
    missing = defaultdict(lambda: defaultdict(list))
    for row in submissions:
        if row.status == "missing":
            missing[row.exam_id][row.student_id].append(row.subject)
    reminders = []
    for exam in exams:
        outstanding = missing[exam.id]
        delta = (today - exam.exam_date).days
        for rule in rules:
            if not rule.enabled:
                continue
            offset = rule.offset_days
            if (offset <= 0 and delta != offset) or (
                offset > 0 and (delta < offset or not outstanding)
            ):
                continue
            reminders.append(
                Reminder(
                    exam_id=exam.id,
                    exam_title=exam.title,
                    exam_date=exam.exam_date,
                    rule_code=rule.code,
                    label=rule.label,
                    offset_days=offset,
                    due_on=exam.exam_date + timedelta(days=offset),
                    missing_students=[
                        MissingStudent(student_id=student, subjects=subjects)
                        for student, subjects in outstanding.items()
                    ],
                )
            )
    return reminders
