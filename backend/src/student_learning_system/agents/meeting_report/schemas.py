"""Pydantic request, response, and domain schemas for parent meeting reports."""

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from student_learning_system.schemas.feedback import Model

ParentSentimentValue = Literal["positive", "neutral", "anxious", "risk"]


class GenerateInput(Model):
    subject: str = Field(min_length=1, max_length=128)
    plan_id: str | None = Field(default=None, max_length=64)
    date_range: Literal["last_30_days", "since_last_meeting", "all", "custom"] = "last_30_days"
    date_from: date | None = None
    date_to: date | None = None
    meeting_goal: Literal["routine_care", "post_exam_recovery", "renewal_prep"]
    internal_note: str = Field(default="", max_length=2000)
    meeting_date: date | None = None
    selected_assessment_ids: list[str] = Field(default_factory=list, max_length=100)
    selected_plan_ids: list[str] = Field(default_factory=list, max_length=100)
    selected_summary_ids: list[str] = Field(default_factory=list, max_length=500)
    selected_exam_ids: list[str] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def validate_range(self):
        if self.date_range == "custom" and (self.date_from is None or self.date_to is None):
            raise ValueError("自定义统计周期需要填写起止日期")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("统计周期开始日期不能晚于结束日期")
        return self


class SourceCount(Model):
    count: int = Field(ge=0)
    available: bool


class SelectedMaterialSummary(Model):
    assessment_count: int = Field(default=0, ge=0)
    plan_count: int = Field(default=0, ge=0)
    summary_count: int = Field(default=0, ge=0)
    exam_count: int = Field(default=0, ge=0)
    includes_assessment: bool = False


class SourceSummary(Model):
    exams: SourceCount
    lessons: SourceCount
    plans: SourceCount
    previous_meetings: SourceCount
    consultation: SourceCount
    renewal: SourceCount
    packages: SourceCount
    missing_sources: list[str]
    period_start: date
    period_end: date
    subject: str
    plan_title: str | None
    selected_materials: SelectedMaterialSummary = Field(default_factory=SelectedMaterialSummary)


class TopicMastery(Model):
    topic: str = Field(min_length=1, max_length=80)
    role: Literal["基础必拿分", "中档核心提分点", "高分拉分项"]
    status: Literal["已稳固", "下阶段重点突破", "后续进阶冲刺"]
    level: int = Field(ge=2, le=5)
    parent_explanation: str = Field(min_length=1, max_length=180)


class ProgressEvidence(Model):
    date: str | None = None
    title: str = Field(min_length=1, max_length=80)
    evidence: str = Field(min_length=1, max_length=180)
    learning_value: str = Field(min_length=1, max_length=140)


class ParentMessage(Model):
    text: str = Field(min_length=1, max_length=200)


class RoadmapNode(Model):
    title: str = Field(min_length=1, max_length=60)
    detail: str = Field(min_length=1, max_length=600)
    focus_items: list[str] = Field(default_factory=list, max_length=4)
    training_action: str | None = Field(default=None, max_length=160)
    stage_goal: str | None = Field(default=None, max_length=160)


class ParentReport(Model):
    stage_summary: str | None = Field(default=None, max_length=240)
    progress: str | None = None
    exam_summary: str | None = None
    exam_score: float | None = None
    full_score: float | None = None
    latest_exam_date: date | None = None
    lesson_count: int | None = None
    focus_topics: list[str] = Field(default_factory=list, max_length=6)
    classroom_moments: list[str] = Field(default_factory=list, max_length=4)
    habit_focus: str | None = None
    completed_sessions: int | None = None
    planned_sessions: int | None = None
    total_class_hours: float | None = None
    attendance_summary: str | None = None
    highlights: list[str] = Field(default_factory=list, max_length=5)
    progress_evidence: list[ProgressEvidence] = Field(default_factory=list, max_length=5)
    topic_mastery: list[TopicMastery] = Field(default_factory=list, max_length=6)
    score_interpretation: str | None = Field(default=None, max_length=180)
    latest_progress: str | None = Field(default=None, max_length=160)
    baseline_comparison: str | None = Field(default=None, max_length=200)
    challenge: str | None = Field(default=None, max_length=180)
    family_actions: list[str] = Field(default_factory=list, max_length=2)
    roadmap: list[RoadmapNode] = Field(min_length=3, max_length=3)
    prior_review: str | None = None
    parent_message: str | None = Field(default=None, max_length=200)


class AssessmentOption(Model):
    id: str
    date: str
    summary: str
    subject: str | None = None
    selected_by_default: bool
    added_since_last_meeting: bool


class PlanOption(Model):
    id: str
    title: str
    subject: str
    status: str
    completed_sessions: int
    total_sessions: int
    updated_at: str
    adjustment_summary: str = ""
    selected_by_default: bool
    added_since_last_meeting: bool


class SummaryOption(Model):
    id: str
    date: str
    topic: str
    summary: str
    subject: str
    selected_by_default: bool
    added_since_last_meeting: bool


class ExamOption(Model):
    id: str
    date: str
    title: str
    subject: str
    score: float | None = None
    full_score: float | None = None
    selected_by_default: bool
    added_since_last_meeting: bool


class Translation(Model):
    learning_issue: str
    parent_facing_phrase: str


class TalkStep(Model):
    title: str
    dialogue: str
    duration_minutes: int | str | None = 4


class Objection(Model):
    question: str
    response: str


class TeacherBrief(Model):
    strategy_title: str | None = "本场策略定调"
    strategy: str | None = ""
    taboo_phrases: list[str] = Field(default_factory=list, max_length=3)
    check_items: list[str] = Field(default_factory=list, max_length=10)
    warning_radar: list[str] = Field(default_factory=list, max_length=20)
    initial_parent_concerns: list[str] = Field(default_factory=list, max_length=20)
    package_overview: str = ""
    renewal_followups: list[str] = Field(default_factory=list, max_length=20)
    translations: list[Translation] = Field(default_factory=list, max_length=10)
    conversation_script: list[TalkStep] = Field(default_factory=list, max_length=4)
    objections: list[Objection] = Field(default_factory=list, max_length=10)


class SaveMinutesInput(Model):
    expected_updated_at: str = Field(min_length=1, max_length=40)
    parent_sentiment: ParentSentimentValue | None = None
    parent_feedback: str = Field(default="", max_length=4000)
    agreed_actions: str = Field(default="", max_length=4000)
    next_follow_up_date: date | None = None
    wechat_sync_text: str = Field(default="", max_length=1000)


class WechatDraftInput(Model):
    parent_feedback: str = Field(default="", max_length=4000)
    agreed_actions: str = Field(default="", max_length=4000)


class WechatDraft(Model):
    text: str = Field(min_length=1, max_length=1000)


class ParentMeetingRecord(Model):
    id: str
    student_id: str
    meeting_date: date
    subject: str
    plan_id: str | None
    meeting_goal: str
    wechat_sync_draft: str = ""
    request: dict
    source_summary: SourceSummary
    parent_report: ParentReport
    teacher_brief: TeacherBrief
    parent_sentiment: ParentSentimentValue | None
    parent_feedback: str
    agreed_actions: str
    next_follow_up_date: date | None
    wechat_sync_text: str
    minutes_updated_at: str
    created_by: str
    created_at: str


class ParentMeetingOptions(Model):
    subjects: list[str]
    plans: list[dict]
    today: date
    assessments: list[AssessmentOption] = Field(default_factory=list)
    selectable_plans: list[PlanOption] = Field(default_factory=list)
    summaries: list[SummaryOption] = Field(default_factory=list)
    exams: list[ExamOption] = Field(default_factory=list)
    last_meeting_at: str | None = None


class GenerateResult(Model):
    report: ParentMeetingRecord
    mode: Literal["llm", "mock_fallback"]
