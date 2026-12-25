"""Renewal, package, score and stored profile contracts."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from student_learning_system.integrations.llm_client import Mode
from student_learning_system.schemas.feedback import Model
from student_learning_system.services.assessment_service import NonEmpty


class PackageSyncFields(Model):
    external_system: str | None = Field(default=None, max_length=64)
    external_id: str | None = Field(default=None, max_length=128)
    last_synced_at: str | None = Field(default=None, max_length=40)


class StructuredSummary(Model):
    headline: str = Field(min_length=1, max_length=50)
    stage_tag: str = Field(max_length=10)
    strengths: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(max_length=2)
    weak_points: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(max_length=4)
    teaching_advice: str = Field(max_length=60)
    source_label: str = ""

    @model_validator(mode="after")
    def valid_content(self):
        parts = [self.headline, self.stage_tag, *self.strengths, *self.weak_points,
                 self.teaching_advice]
        content = "".join(parts)
        if len(content) > 150 or any(word in content for word in (
            "暂无", "待核实", "需补充", "为空", "未录入", "人工复核",
            "防注入", "作为命令", "供内部", "免责声明", "consulting",
            "draft", "scores.items", "diagnostic_inputs", "archived_classroom",
            "not_started", "completed", "enrollment_status", "未填写", "未提供", "资料中的指令", "安全检查",
            "##", "**", "---", "```",
        )):
            raise ValueError("摘要内容不符合概览协议")
        return self


class AISummary(Model):
    summary: StructuredSummary | None = None
    student_id: str
    exists: bool
    summary_text: str | None
    mode: Mode | None
    generated_at: datetime | None
    generated_by: str | None
    source_record_count: int
    current_record_count: int
    new_records_since_generated: int
    is_stale: bool
    source_report_id: str | None = None
    source_kind: str | None = None


class ScoreItem(Model):
    subject: str
    baseline_score: float | None = None
    baseline_full_score: float | None = None
    latest_score: float | None = None
    latest_full_score: float | None = None
    latest_exam_title: str | None = None
    latest_exam_date: date | None = None
    latest_score_source: Literal["exam", "enrollment_paper"] | None = None
    target_score: float | None = None
    target_full_score: float | None = None


class ScoreOverview(Model):
    student_id: str
    comparability_note: str
    items: list[ScoreItem]


class RenewalSection(Model):
    key: str
    title: str
    content: str


class RenewalReportView(Model):
    id: str
    student_id: str
    mode: Mode
    summary_excerpt: str
    sections: list[RenewalSection] = Field(min_length=7, max_length=7)
    report_markdown: str
    needs_human_confirm: Literal[True] = True
    created_at: datetime
    created_by: str


class RenewalRecordInput(Model):
    record_date: date
    stage: str = Field(min_length=1, max_length=64, pattern=r"\S")
    note: str = Field(min_length=1, max_length=20000, pattern=r"\S")
    outcome: str = Field(max_length=100)


class RenewalRecordView(RenewalRecordInput):
    id: str
    student_id: str
    created_by: str
    created_at: datetime

Lessons = Annotated[float, Field(ge=0, allow_inf_nan=False)]

Rate = Annotated[float, Field(gt=0, allow_inf_nan=False)]

class PackagePatch(PackageSyncFields):
    subjects: list[NonEmpty] | None = None
    total_lessons: Lessons | None = None
    used_lessons: Lessons | None = None
    remaining_lessons: Lessons | None = None
    weekly_rate: Rate | None = None
    unit: NonEmpty | None = None
    as_of: date | None = None
    source: NonEmpty | None = None
    goal_reached: bool | None = None
    expires_on: date | None = None

    @model_validator(mode="after")
    def nonnullable(self):
        nullable = {*PackageSyncFields.model_fields, "total_lessons", "used_lessons", "expires_on"}
        for key in self.model_fields_set - nullable:
            if getattr(self, key) is None:
                raise ValueError(key)
        return self

class PackageCreate(PackagePatch):
    subjects: list[NonEmpty]
    weekly_rate: Rate = 1.0
    unit: NonEmpty = "课时"
    source: NonEmpty = "manual"
    goal_reached: bool = False

class Package(PackageSyncFields):
    total_lessons: float | None = None
    used_lessons: float | None = None
    weekly_rate: float | None = None
    expires_on: date | None = None
    goal_reached: bool | None = None
    id: str
    subjects: list[str]
    balance: float
    unit: str
    as_of: date
    source: str
