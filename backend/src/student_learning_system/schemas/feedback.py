"""Feedback and classroom-summary Pydantic contracts."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

RawNote = Annotated[
    str, StringConstraints(strip_whitespace=False, min_length=1, max_length=4000, pattern=r"\S")
]

class ArchivedPoint(Model):
    kp_code: str | None = Field(max_length=100, description="目录编号。未匹配时为 null。")
    kp_name: str = Field(min_length=1, max_length=100)
    taught_in_class: bool = Field(strict=True, description="有本课讲授证据时为 true。")
    student_self_report: Literal["understood", "not_understood", "unexpressed"]
    teacher_judgment: Literal["mastered", "partial", "weak", "unrated"]
    check_correct: int | None = Field(
        ge=0, strict=True, description="未知或未检测为 null。0 表示独立检测零题正确。"
    )
    check_total: int | None = Field(gt=0, strict=True, description="未知或未检测为 null。")
    evidence_quote: str = Field(max_length=4000)
    weakness_note: str = Field(max_length=500)

    @model_validator(mode="after")
    def check_counts(self):
        if (self.check_correct is None) != (self.check_total is None):
            raise ValueError("check_correct and check_total must be provided together")
        if self.check_correct is not None and self.check_correct > self.check_total:
            raise ValueError("check_correct > check_total")
        return self

class InternalEvidence(Model):
    classroom_performance: str = Field(max_length=500)
    homework_assigned: str = Field(max_length=500)
    next_lesson_todo: str = Field(max_length=500)
    risk_flags: list[Annotated[str, StringConstraints(min_length=1, max_length=200)]] = Field(
        max_length=60
    )

class ArchivedEvidence(InternalEvidence):
    """Read historical receipts without requiring the retired fields on new summaries."""

    knowledge_points: list[ArchivedPoint] = Field(default_factory=list)

class ParseInput(Model):
    lesson_id: str = Field(min_length=1)
    student_id: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    raw_note: RawNote
    public_content: str | None = Field(default=None, max_length=4000)

class FeedbackDraft(Model):
    internal_evidence: InternalEvidence
    parent_wechat_draft: str = Field(min_length=1, max_length=2000)

class ParseResponse(FeedbackDraft):
    parse_id: str
    mode: Literal["llm", "mock_fallback"]
    needs_teacher_confirm: Literal[True]

class PastedSummary(Model):
    subject: str = Field(min_length=1, max_length=128)
    lesson_date: date | datetime = Field(
        validation_alias=AliasChoices("lesson_date", "occurred_at")
    )
    raw: RawNote = Field(validation_alias=AliasChoices("raw", "raw_summary"))

class SummaryFields(Model):
    covered_topics_summary: str = Field(max_length=500)
    student_performance: str = Field(max_length=500)
    homework_note: str = Field(max_length=500)
    risk_signals: list[str] = Field(max_length=20)

class ClassroomAnalysis(SummaryFields):
    mode: Literal["llm", "mock_fallback"]
