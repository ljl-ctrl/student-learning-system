from datetime import date
from typing import Literal

from pydantic import Field

from student_learning_system.schemas.feedback import Model, RawNote

TeachingStage = Literal[
    "reviewed_consolidated",
    "first_taught",
    "drilled_practiced",
    "preview_mentioned",
]
HomeworkStatus = Literal[
    "reviewed_in_class",
    "assigned_pending_review",
    "both_reviewed_and_assigned",
    "not_mentioned",
]


class ParentCardSummary(Model):
    headline: str = Field(min_length=2, max_length=120)
    covered_points: list[str] = Field(min_length=1, max_length=5)
    student_highlights: list[str] = Field(default_factory=list, max_length=5)
    homework_note: str | None = Field(default=None, max_length=500)


class TeachingEvent(Model):
    chapter: str = Field(min_length=1, max_length=120)
    kp_names: list[str] = Field(default_factory=list)
    teaching_stage: TeachingStage
    evidence_quote: str = Field(min_length=1, max_length=500)


class StudentRiskSignal(Model):
    signal_type: str = Field(min_length=1, max_length=80)
    related_chapter: str = Field(min_length=1, max_length=120)
    related_kps: list[str] = Field(default_factory=list)
    summary: str = Field(min_length=1, max_length=300)
    evidence_quote: str = Field(min_length=1, max_length=500)


class LegacyLessonSummaryExtractOutput(Model):
    parent_card: ParentCardSummary
    internal_tags: list[str] = Field(default_factory=list, max_length=12)
    teaching_events: list[TeachingEvent] = Field(default_factory=list)
    student_risk_signals: list[StudentRiskSignal] = Field(default_factory=list)
    homework_status: HomeworkStatus
    homework_related_chapters: list[str] = Field(default_factory=list)
    next_planned_chapters: list[str] = Field(default_factory=list)


# Kept as a public alias for callers that validate historical lesson summaries.
LessonSummaryExtractOutput = LegacyLessonSummaryExtractOutput


LessonType = Literal["review_homework", "new_content", "exam_review", "practice"]
FocusLevel = Literal["high", "medium", "low", "unknown"]
ComprehensionPace = Literal["fast", "good", "slow", "unknown"]
HomeworkExecution = Literal["high", "medium", "low", "unknown"]
PreviousHomeworkStatus = Literal[
    "completed_well", "partial", "not_done", "not_mentioned"
]
PlanRelation = Literal["review_verify", "new_taught"]


class LessonMeta(Model):
    extracted_date: date | None = None
    time_range: str | None = Field(default=None, max_length=40)
    duration_hours: float | None = Field(default=None, ge=0)
    extracted_subject: str | None = Field(default=None, max_length=128)
    topic_label: str = Field(default="", max_length=200)
    lesson_type: list[LessonType] = Field(default_factory=list, max_length=4)
    meta_conflicts: list[str] = Field(default_factory=list, max_length=2)


class PlanLinkageItem(Model):
    plan_item_id: str | None = Field(default=None, max_length=128)
    plan_id: str | None = Field(default=None, max_length=32)
    plan_title: str | None = Field(default=None, max_length=200)
    lesson_no: int | None = Field(default=None, ge=1)
    topic: str = Field(min_length=1, max_length=200)
    relation: PlanRelation
    note: str | None = Field(default=None, max_length=300)


class PlanLinkage(Model):
    matched_plan_version: str | None = Field(default=None, max_length=200)
    matched_items: list[PlanLinkageItem] = Field(default_factory=list, max_length=30)


class MasteryEvidence(Model):
    point: str = Field(min_length=1, max_length=200)
    evidence: str = Field(min_length=1, max_length=500)


class WeakMastery(Model):
    point: str = Field(min_length=1, max_length=200)
    gap: str = Field(min_length=1, max_length=500)
    trigger: str | None = Field(default=None, max_length=300)


class TaughtUnverified(Model):
    point: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=300)


class KnowledgeMastery(Model):
    mastered_or_improved: list[MasteryEvidence] = Field(default_factory=list, max_length=50)
    understood_basic: list[MasteryEvidence] = Field(default_factory=list, max_length=50)
    weak_or_unstable: list[WeakMastery] = Field(default_factory=list, max_length=50)
    taught_unverified: list[TaughtUnverified] = Field(default_factory=list, max_length=50)


class LearningSignals(Model):
    focus: FocusLevel = "unknown"
    comprehension_pace: ComprehensionPace = "unknown"
    homework_execution: HomeworkExecution = "unknown"
    habit_risks: list[str] = Field(default_factory=list, max_length=30)
    prerequisite_notes: list[str] = Field(default_factory=list, max_length=30)


class LoopTracking(Model):
    previous_homework_status: PreviousHomeworkStatus = "not_mentioned"
    previous_homework_note: str = Field(default="", max_length=800)
    assigned_homework: list[str] = Field(default_factory=list, max_length=30)
    next_lesson_checkpoints: list[str] = Field(default_factory=list, max_length=30)


class StructuredLessonSummary(Model):
    meta: LessonMeta
    one_line_summary: str = Field(min_length=1, max_length=500)
    plan_linkage: PlanLinkage = Field(default_factory=PlanLinkage)
    knowledge_mastery: KnowledgeMastery = Field(default_factory=KnowledgeMastery)
    learning_signals: LearningSignals = Field(default_factory=LearningSignals)
    loop_tracking: LoopTracking = Field(default_factory=LoopTracking)


class LessonSummaryDraftInput(Model):
    raw_text: RawNote
    subject: str = Field(min_length=1, max_length=128)
    grade: str = Field(default="", max_length=64)
    lesson_date: date = Field(default_factory=date.today)
    chapter_catalog: list[str] | None = None


class QuoteCheckItem(Model):
    field_path: str
    quote: str
    matched: bool
    reason: str = ""


class LessonSummaryDraftResponse(Model):
    extract: StructuredLessonSummary
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    quote_checks: list[QuoteCheckItem] = Field(default_factory=list)
    mode: Literal["llm", "mock_fallback"]
    subject: str
    grade: str
    lesson_date: date
    chapter_catalog_used: list[str] = Field(default_factory=list)
    input_conflicts: list[str] = Field(default_factory=list)
    status: Literal["draft"] = "draft"


class LessonSummaryConfirmInput(Model):
    raw_text: RawNote
    subject: str = Field(min_length=1, max_length=128)
    grade: str = Field(default="", max_length=64)
    lesson_date: date = Field(default_factory=date.today)
    extract: StructuredLessonSummary | LegacyLessonSummaryExtractOutput
    needs_review_acknowledged: bool = False
    topic: str | None = None


class LessonSummaryRevisionInput(Model):
    expected_revision: int = Field(ge=1)
    correct_metadata: bool = False
