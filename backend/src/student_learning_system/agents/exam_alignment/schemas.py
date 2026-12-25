from datetime import date
from typing import Literal

from pydantic import AliasChoices, Field

from student_learning_system.agents.diagnosis.schemas import ProfileSnapshot
from student_learning_system.schemas.feedback import Model

ScoreMode = Literal["per_question_scores", "wrong_ids_only"]
AlignmentStage = Literal["reviewed_ok", "reviewed_lost", "just_taught", "not_taught"]
StageGroup = Literal["reviewed", "just_taught", "not_taught"]


class TargetQuestionInput(Model):
    q_no: str = Field(min_length=1, max_length=32)
    question_type: str = Field(default="综合", max_length=40)
    difficulty: Literal["基础", "中档", "压轴"] = "中档"
    chapter: str = Field(min_length=1, max_length=120)
    kp_name: str = Field(min_length=1, max_length=200)
    max_score: float = Field(gt=0, allow_inf_nan=False)
    got_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    is_wrong: bool = False
    note: str = Field(default="", max_length=300)


class ExamAlignmentGenerateInput(Model):
    subject: str = Field(min_length=1, max_length=128)
    exam_date: date
    exam_title: str = Field(default="", max_length=200)
    paper_analysis_id: str | None = None
    exam_id: str | None = None
    score_mode: ScoreMode = "per_question_scores"
    total_score: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    got_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    wrong_q_nos: list[str] = Field(default_factory=list)
    questions: list[TargetQuestionInput] = Field(default_factory=list)
    teacher_name: str = Field(default="", max_length=64)
    paper_source: Literal["current_exam", "custom_upload"] = "current_exam"
    custom_paper_file_id: str | None = None
    custom_paper_file_ids: list[str] = Field(default_factory=list)
    custom_paper_name: str = ""
    custom_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    custom_full_score: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    selected_materials: dict = Field(default_factory=dict)
    advisor_note: str = Field(default="", max_length=4000)
    wrong_questions_note: str = Field(
        default="", max_length=4000,
        validation_alias=AliasChoices("wrong_questions_note", "wrongQuestionsNote"),
    )


class QuestionAlignmentRow(Model):
    q_no: str
    question_type: str
    difficulty: str
    chapter: str
    kp_name: str
    max_score: float = Field(gt=0, allow_inf_nan=False)
    got_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    lost_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    is_wrong: bool = False
    stage: AlignmentStage
    lesson_id: str | None = None
    lesson_date_label: str
    note: str = ""


class ChapterAlignmentRow(Model):
    chapter: str
    stage_group: StageGroup
    stage_label: str
    max_score: float = Field(ge=0, allow_inf_nan=False)
    got_score: float | None = None
    lost_score: float | None = None
    score_rate: float | None = None
    lesson_refs: list[str] = Field(default_factory=list)
    lesson_hint: str = ""
    question_count: int = 0
    wrong_question_count: int = 0


class StageSummaryCard(Model):
    stage_group: StageGroup
    title: str
    stat_label: str
    body: str
    quote_label: str = ""
    quote_text: str = ""
    lesson_id: str | None = None


class AlignmentCard(Model):
    stage_group: StageGroup
    date_label: str
    title: str
    score_label: str
    summary: str
    homework_note: str
    question_chips: list[dict] = Field(default_factory=list)
    footnote: str
    lesson_id: str | None = None
    evidence_quote: str | None = None


class OtherFactorCard(Model):
    title: str
    description: str


class RoadmapStep(Model):
    step_label: str
    title: str
    gain_label: str
    description: str


class HighlightedQuote(Model):
    lesson_id: str
    quote: str
    tag: Literal["ok", "jt", "nt", "hw"]


class ScoreSummary(Model):
    score_mode: ScoreMode
    total_score: float
    got_score: float | None = None
    lost_score: float | None = None
    reviewed_total: float = 0.0
    reviewed_got: float | None = None
    reviewed_lost: float | None = None
    reviewed_rate: float | None = None
    reviewed_count: int = 0
    reviewed_wrong_count: int = 0
    just_taught_total: float = 0.0
    just_taught_got: float | None = None
    just_taught_lost: float | None = None
    just_taught_rate: float | None = None
    just_taught_count: int = 0
    just_taught_wrong_count: int = 0
    not_taught_total: float = 0.0
    not_taught_got: float | None = None
    not_taught_lost: float | None = None
    not_taught_lost_share: float | None = None
    not_taught_count: int = 0
    not_taught_wrong_count: int = 0
    adjusted_score: float | None = None
    wrong_ids_summary: list[dict] = Field(default_factory=list)
    difficulty_breakdown: list[dict] = Field(default_factory=list)
    type_breakdown: list[dict] = Field(default_factory=list)
    reconciled_ok: bool = True
    audit_note: str = ""


class AlignmentNarrativeDraft(Model):
    """Schema requested from the Reasoning LLM (numeric metrics are overwritten by scoring.py)."""

    report_title: str
    parent_lead: str
    takeaways: list[StageSummaryCard] = Field(min_length=3, max_length=3)
    alignment_cards: list[AlignmentCard] = Field(default_factory=list)
    highlighted_lesson_id: str | None = None
    highlighted_quotes: list[HighlightedQuote] = Field(default_factory=list)
    other_factors: list[OtherFactorCard] = Field(default_factory=list, max_length=3)
    roadmap: list[RoadmapStep] = Field(default_factory=list, max_length=3)
    parent_closing: str
    staff_wechat_copy: str = ""
    staff_verify_checklist: list[str] = Field(default_factory=list)


class ExamAlignmentOutput(AlignmentNarrativeDraft):
    student_name: str = ""
    subject: str
    grade: str = ""
    teacher_name: str = ""
    exam_date: str
    exam_title: str = ""
    lesson_date_range: str = ""
    lesson_count: int = 0
    profile_snapshot_used: ProfileSnapshot | None = None
    score_summary: ScoreSummary
    questions: list[QuestionAlignmentRow] = Field(default_factory=list)
    chapters: list[ChapterAlignmentRow] = Field(default_factory=list)
    highlighted_lesson: dict | None = None
    verified_ok: bool = True
    verification_issues: list[str] = Field(default_factory=list)
    generation_mode: Literal["llm", "mock_fallback"] = "mock_fallback"


class ExamAlignmentReportView(Model):
    id: str
    student_id: str
    paper_analysis_id: str | None = None
    exam_id: str | None = None
    subject: str
    exam_date: str
    score_mode: ScoreMode
    result_json: ExamAlignmentOutput
    materials_snapshot: dict = Field(default_factory=dict)
    advisor_note: str = ""
    parent_report_text: str | None = None
    verified_ok: bool
    mode: Literal["llm", "mock_fallback"]
    created_by: str
    created_at: str
    html_url: str | None = None
    pdf_available: bool = False
    pdf_url: str | None = None
    pdf_download_url: str | None = None
    preview_images: list[dict] = Field(default_factory=list)


class ExamAlignmentLessonOption(Model):
    source_id: str
    occurred_at: str
    summary: str = ""


class ExamAlignmentMaterialsResponse(Model):
    placement_tests: list[dict] = Field(default_factory=list)
    history_exams: list[dict] = Field(default_factory=list)
    lesson_summaries: list[ExamAlignmentLessonOption] = Field(default_factory=list)
    teaching_plans: list[dict] = Field(default_factory=list)
    exam_date: str


class ExamAlignmentParentTextInput(Model):
    text: str = Field(default="", max_length=20000)
