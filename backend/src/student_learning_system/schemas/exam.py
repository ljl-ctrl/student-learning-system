import base64
import binascii
import re
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from student_learning_system.agents.paper_analysis.report import PaperReport
from student_learning_system.agents.paper_analysis.schemas import (
    ArchiveData,
    PaperAnalysisAgentOutput,
)
from student_learning_system.integrations.llm_client import Mode
from student_learning_system.schemas.assessment import ReportPreviewImage
from student_learning_system.schemas.feedback import Model, RawNote
from student_learning_system.services.catalog_exam_service import ExamType
from student_learning_system.services.pdf_processor import decode_pdf


class ExamScore(Model):
    score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    full_score: float | None = Field(default=None, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_score(self):
        if self.score is not None and self.full_score is not None and self.score > self.full_score:
            raise ValueError("score > full_score")
        return self


class PaperAnalysisInput(ExamScore):
    subject: str = Field(min_length=1, max_length=128)
    source_name: str = Field(default="", max_length=255)
    paper_text: str = ""
    wrong_notes: str = ""
    stage: Literal["baseline", "ongoing"] = "ongoing"
    images: list[str] = Field(default_factory=list)
    pdf_base64: str | None = Field(default=None, exclude=True)

    @field_validator("pdf_base64")
    @classmethod
    def validate_pdf(cls, value):
        if value is not None:
            decode_pdf(value)
        return value

    @field_validator("images")
    @classmethod
    def validate_images(cls, images):
        for image in images:
            match = re.fullmatch(
                r"data:image/(?:jpeg|jpg|png|webp);base64,([A-Za-z0-9+/]+={0,2})", image
            )
            if not match or len(match[1]) % 4:
                raise ValueError("图片须为 JPEG/PNG/WebP data URL")
            try:
                base64.b64decode(match[1], validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("图片 base64 无效") from exc
        return images


class EvidenceRef(Model):
    source_kind: Literal["feedback"]
    source_id: str
    occurred_on: date
    subject: str
    quote: RawNote


class HistoricalComparison(Model):
    markdown: str
    evidence_refs: list[EvidenceRef]


class PaperAnalysis(ExamScore):
    subject: str
    source_name: str = ""
    paper_text: str = ""
    wrong_notes: str = ""
    id: str
    student_id: str
    exam_id: str | None
    created_at: datetime
    created_by: str
    mode: Mode
    report_markdown: str
    historical_comparison: HistoricalComparison
    archived_data: ArchiveData
    evidence_refs: list[EvidenceRef]
    stage: Literal["baseline", "ongoing"] | None = None
    status: Literal["draft", "confirmed"] | None = None
    analysis_json: PaperAnalysisAgentOutput | None = None
    report_json: PaperReport | None = None
    got_score: float | None = None
    total_score: float | None = None
    lost_score: float | None = None
    preview_images: list[ReportPreviewImage] = Field(default_factory=list)
    html_url: str | None = None
    pdf_available: bool = False
    pdf_url: str | None = None
    pdf_download_url: str | None = None
    confirmed_at: datetime | None = None
    confirmed_by: str | None = None


class PaperAnalyses(Model):
    items: list[PaperAnalysis]


class SubjectRecordInput(ExamScore):
    subject: str = Field(min_length=1, max_length=128)
    status: Literal["missing_paper", "uploaded", "not_taken"]
    note: str = Field(default="", max_length=1000)


ExamCellStatus = Literal["not_started", "missing_paper", "uploaded", "analyzed", "not_taken"]


class ExamCell(Model):
    subject: str
    status: ExamCellStatus
    score: float | None
    full_score: float | None
    has_paper: bool
    difficulty: float | None = None
    weak_points: list[str] = Field(default_factory=list)
    analysis_count: int
    latest_analysis_id: str | None
    latest_report_at: datetime | None
    note: str


class ExamMatrixRow(Model):
    exam_id: str
    title: str
    exam_type: ExamType
    exam_date: date
    trigger_month: int = Field(ge=1, le=12)
    is_core: bool
    cells: dict[str, ExamCell]


class ExamTodo(Model):
    exam_id: str
    title: str
    trigger_month: int = Field(ge=1, le=12)
    missing_subjects: list[str]
    reason: str


class StudentExamMatrix(Model):
    student_id: str
    today: date
    rows: list[ExamMatrixRow]
    pending_todos: list[ExamTodo]
