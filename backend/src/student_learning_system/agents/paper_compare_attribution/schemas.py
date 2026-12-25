from datetime import datetime
from typing import Literal

from pydantic import Field

from student_learning_system.schemas.feedback import Model


class PaperCompareInput(Model):
    subject: str = Field(min_length=1, max_length=128)
    analysis_ids: list[str] = Field(min_length=2)


class ComparedExam(Model):
    analysis_id: str
    exam_id: str | None
    title: str
    exam_date: str | None
    score: float | None
    full_score: float | None
    difficulty: float | None = Field(ge=1, le=5)


class DifficultyCalibration(Model):
    delta_difficulty: float | None
    raw_score_delta: float | None
    calibrated_assessment: str
    comparability_warning: str


class Achievement(Model):
    kp_name: str
    evidence_refs: list[str]
    summary: str


class ExecutionIssue(Achievement):
    issue_type: str


class NextStageFocus(Model):
    kp_name: str
    reason: str
    evidence_refs: list[str]
    suggested_action: str


class AttributionBuckets(Model):
    stabilized_achievements: list[Achievement]
    execution_issues: list[ExecutionIssue]
    next_stage_focus: list[NextStageFocus]


class ComparisonEvidence(Model):
    source_kind: Literal["feedback", "trial", "paper_analysis", "plan"]
    source_id: str
    occurred_on: str | None
    subject: str
    quote: str


class BriefBlock(Model):
    headline: str
    wins: list[str]
    gaps: list[str]
    next_steps: list[str]


class PaperCompareAgentOutput(Model):
    subject: str
    compared_exams: list[ComparedExam] = Field(min_length=2)
    difficulty_calibration: DifficultyCalibration
    attribution_buckets: AttributionBuckets
    neutral_summary: str
    evidence_refs: list[ComparisonEvidence]
    reusable_brief_block: BriefBlock


class PaperComparisonView(Model):
    id: str
    student_id: str
    subject: str
    analysis_ids: list[str]
    feedback_source_ids: list[str]
    result_json: PaperCompareAgentOutput
    status: Literal["draft", "confirmed"]
    mode: Literal["llm", "mock_fallback"]
    created_by: str
    created_at: datetime
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None
