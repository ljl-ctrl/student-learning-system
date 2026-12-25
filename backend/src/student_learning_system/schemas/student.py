"""Student, timeline and duplicate-check contracts."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, model_validator

from student_learning_system.agents.class_feedback.schemas import (
    LessonType,
    ParentCard,
    StructuredTags,
)
from student_learning_system.agents.lesson_summary.schemas import (
    LegacyLessonSummaryExtractOutput,
    StructuredLessonSummary,
)
from student_learning_system.agents.teaching_plan.schemas import PlanSuggestion
from student_learning_system.models.student_stage import Stage, StageTarget
from student_learning_system.schemas.common import Task
from student_learning_system.schemas.exam import ExamCellStatus
from student_learning_system.schemas.feedback import (
    ArchivedEvidence,
    ClassroomAnalysis,
    InternalEvidence,
    Model,
    RawNote,
)
from student_learning_system.schemas.renewal import AISummary, Package, StructuredSummary
from student_learning_system.services import meeting_renewal_service as meeting_service
from student_learning_system.services.assessment_service import NonEmpty, Status


class ProfileExtras(Model):
    source: str | None = None
    textbook: str | None = None
    next_followup_date: date | None = None
    core_needs: str | None = None
    notes: str | None = None
    gender: str | None = None

class StudentPatch(ProfileExtras):
    habits_personality: dict[str, object] | None = None
    name: NonEmpty | None = None
    grade: NonEmpty | None = None
    school: NonEmpty | None = None
    campus: NonEmpty | None = None
    subjects: list[NonEmpty] | None = None
    guardian_name: NonEmpty | None = None
    guardian_phone: NonEmpty | None = None
    owner: NonEmpty | None = None
    consultant: NonEmpty | None = None

    @model_validator(mode="after")
    def required_fields(self):
        for key in self.model_fields_set & {
            "name",
            "grade",
            "school",
            "campus",
            "subjects",
            "owner",
        }:
            if getattr(self, key) is None:
                raise ValueError(key)
        return self

class FollowupInput(Model):
    kind: Literal["followup", "trial"]
    occurred_on: date
    channel: str | None = None
    contact_or_teacher: str | None = None
    content: NonEmpty
    parent_feedback: str | None = None
    next_followup_date: date | None = None
    subject: str | None = None
    parent_card: ParentCard | None = None
    structured_tags: StructuredTags | None = None

    @model_validator(mode="after")
    def trial_feedback(self):
        if self.kind != "trial" and (
            self.parent_card is not None or self.structured_tags is not None
        ):
            raise ValueError("仅体验课可附带课堂反馈")
        return self

class FreeFeedback(Model):
    subject: NonEmpty
    occurred_on: date = Field(validation_alias=AliasChoices("occurred_on", "lesson_date"))
    topic: str | None = None
    raw_note: RawNote
    classroom_performance: str = Field(default="", max_length=500)
    homework_assigned: str = Field(default="", max_length=500)
    next_lesson_todo: str = Field(default="", max_length=500)
    risk_flags: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list, max_length=60
    )
    parent_wechat_final: str | None = None
    attendance: Literal["present", "absent"] = "present"
    parent_card: ParentCard | None = None
    structured_tags: StructuredTags | None = None
    lesson_type: LessonType = "regular"

    @model_validator(mode="after")
    def feedback_subject(self):
        if self.parent_card is not None and self.parent_card.subject != self.subject:
            raise ValueError("家长反馈科目必须与课堂记录一致")
        return self

class StageChange(Model):
    expected_stage: Stage | None
    target: StageTarget
    transfer_to: str | None = None
    confirm_baseline: bool = False

class Summary(ProfileExtras):
    stage: Stage | None = None
    stage_at: datetime | None = None
    stage_days: int | None = None
    overdue_days: int = 0
    stage_review: str | None = None
    id: str
    name: str
    grade: str
    school: str
    owner: str
    task_count: int
    status: Status | None = None
    has_baseline: bool | None = None
    campus: str | None = None
    guardian_name: str | None = None
    guardian_phone: str | None = None
    consultant: str | None = None
    subjects: list[str] | None = None
    created_at: datetime | None = None

StudentQuickFilter = Literal["all", "active", "renewal", "missing"] | Stage

class LessonBalance(Model):
    subjects: list[str]
    balance: float
    unit: str

class RecentExam(Model):
    title: str
    exam_date: date
    paper_statuses: dict[str, ExamCellStatus]

class StudentListItem(Summary):
    recent_record: str | None = None
    lesson_balances: list[LessonBalance] = Field(default_factory=list)
    recent_exam: RecentExam | None = None
    missing_paper: bool = False
    missing_feedback: bool = False

class StudentList(Model):
    stage_counts: dict[str, int]
    items: list[StudentListItem]
    total: int
    page: int
    page_size: int
    grade_options: list[str]
    owner_options: list[str]
    subject_options: list[str]

class Detail(Summary):
    can_manage_stage: bool = False
    transfer_targets: dict[str, str] = Field(default_factory=dict)
    campus: str
    tasks: list[Task]
    packages: list[Package] | None
    initial_summary: str = ""
    habit_changes: str = ""
    habits_updated_at: datetime | None = None
    current_habits_personality: dict[str, object] = Field(default_factory=dict)
    assessment_status: Literal["not_started", "draft", "completed"] = "not_started"
    exams: list[meeting_service.ProfileExam] = Field(default_factory=list)

class DuplicateMatch(Model):
    id: str
    name: str
    grade: str
    school: str
    guardian_phone: str | None
    status: Status
    match_type: Literal["exact", "possible"]

class DuplicateCheck(Model):
    matches: list[DuplicateMatch]
    has_exact_match: bool
    has_possible_match: bool

class Result(Model):
    correct: int = Field(ge=0, strict=True)
    total: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def bounds(self):
        if self.correct > self.total:
            raise ValueError("correct > total")
        return self

class Observation(Model):
    point_id: str
    self_report: Literal["unknown", "understood", "uncertain", "not_understood"] = "unknown"
    teacher_view: Literal["unknown", "needs_help", "with_hint", "independent"] = "unknown"
    independent_check: Result | None = None

class FeedbackFields(Model):
    lesson_version: int = Field(gt=0, strict=True)
    raw: str | None = Field(default=None, min_length=1, max_length=4000)
    next_action: str = Field(default="", max_length=500)
    raw_note: RawNote | None = None
    internal_evidence: InternalEvidence | None = None
    parent_wechat_final: str | None = Field(default=None, min_length=1, max_length=2000)

class Input(FeedbackFields):
    model_config = {
        "json_schema_extra": {
            "anyOf": [
                {
                    "required": ["raw"],
                    "properties": {
                        "raw": {"type": "string"},
                        "raw_note": {"type": "null"},
                        "internal_evidence": {"type": "null"},
                        "parent_wechat_final": {"type": "null"},
                    },
                },
                {
                    "required": ["raw_note", "internal_evidence", "parent_wechat_final"],
                    "properties": {
                        "raw_note": {"type": "string"},
                        "internal_evidence": {"type": "object"},
                        "parent_wechat_final": {"type": "string"},
                    },
                },
            ]
        },
    }

    @model_validator(mode="after")
    def confirm_both_tracks(self):
        tracks = (self.raw_note, self.internal_evidence, self.parent_wechat_final)
        if all(value is None for value in tracks):
            if self.raw is None:
                raise ValueError("raw or a complete confirmation is required")
        elif any(value is None for value in tracks):
            raise ValueError(
                "raw_note, internal_evidence and parent_wechat_final must be confirmed together"
            )
        elif self.raw is not None and self.raw != self.raw_note.strip():
            raise ValueError("raw must match raw_note")
        return self

class Receipt(FeedbackFields):
    observations: list[Observation] = Field(default_factory=list, max_length=30)
    internal_evidence: ArchivedEvidence | None = None
    raw: str = Field(min_length=1, max_length=4000)
    raw_note: RawNote
    id: str
    lesson_id: str
    student_id: str
    created_at: datetime
    revision: int

    @model_validator(mode="before")
    @classmethod
    def read_legacy_raw(cls, data):
        if isinstance(data, dict) and "raw_note" not in data:
            return {**data, "raw_note": data.get("raw")}
        return data

Attendance = Literal["present", "absent"]

class Person(Model):
    student_id: str
    name: str
    attendance: Attendance
    can_submit: bool
    receipt: Receipt | None
    student_name: str
    attendance_status: Attendance
    feedback_status: Literal["pending", "submitted", "not_required"]

class Lesson(Model):
    id: str
    subject: str
    teacher: str
    version: int
    occurred_at: datetime
    topic: str
    roster: list[Person]

class TimelineEvent(Model):
    channel: str | None = None
    contact_or_teacher: str | None = None
    content: str | None = None
    parent_feedback: str | None = None
    next_followup_date: date | None = None
    subject: str | None = None
    topic: str | None = None
    attendance: Literal["present", "absent"] | None = None
    lesson_id: str | None = None
    kind: Literal[
        "feedback", "assessment", "teaching_plan", "exam", "remediation", "renewal_record", "closure", "reopen", "followup", "trial", "paper_analysis"
    ]
    occurred_at: datetime
    source_id: str
    revision: int
    text: str
    observations: list[Observation]
    next_action: str
    summary: str | None = None
    raw_note: RawNote | None = None
    ai_analysis: ClassroomAnalysis | None = None
    internal_evidence: InternalEvidence | None = None
    parent_wechat_final: str | None = None
    parent_card: ParentCard | None = None
    structured_tags: StructuredTags | None = None
    lesson_type: LessonType | None = None
    lesson_extract: StructuredLessonSummary | LegacyLessonSummaryExtractOutput | None = None
    needs_review: bool | None = None
    status: Literal["draft", "confirmed"] | None = None
    plan_suggestion: PlanSuggestion | None = None

class AssessmentEvent(TimelineEvent):
    kind: Literal["assessment"]
    report_refs: list[str] = Field(description="该生 baseline 响应中 reports 的材料键。")

class Timeline(Model):
    items: list[AssessmentEvent | TimelineEvent]
    total: int
    page: int
    page_size: int

__all__ = [
    "ProfileExtras",
    "StudentPatch",
    "FollowupInput",
    "FreeFeedback",
    "StageChange",
    "Summary",
    "StudentQuickFilter",
    "LessonBalance",
    "RecentExam",
    "StudentListItem",
    "StudentList",
    "Detail",
    "DuplicateMatch",
    "DuplicateCheck",
    "Result",
    "Observation",
    "FeedbackFields",
    "Input",
    "Receipt",
    "Attendance",
    "Person",
    "Lesson",
    "TimelineEvent",
    "AssessmentEvent",
    "Timeline",
    "AISummary",
    "StructuredSummary",
]
