from typing import Literal

from pydantic import Field

from student_learning_system.schemas.feedback import Model

COMPARISON_NOTICE = (
    "跨试卷对比已独立为「试卷对比与客观归因」模块，请在学习过程 → 试卷对比中按需生成。"
)


class ArchiveData(Model):
    subject: str
    grade: str
    exam_type: str
    total_score: float | None = Field(allow_inf_nan=False)
    got_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    lost_score: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    difficulty: float | None = Field(ge=1, le=5)
    weak_points: list[str]
    summary: str
    advice: str


class PaperMeta(Model):
    subject: str
    grade: str
    exam_type: str
    total_score: float | None = Field(ge=0, allow_inf_nan=False)
    duration_minutes: int | None = Field(ge=0)
    question_count: int | None = Field(ge=0)
    question_types: list[str] = Field(default_factory=list)
    difficulty: float | None = Field(ge=1, le=5)
    discrimination: Literal["高", "中", "低", "待核验"]
    discrimination_note: str


class KnowledgeDistribution(Model):
    module: str
    sub_topic: str
    kp_name: str
    score: float | None = Field(ge=0, allow_inf_nan=False)
    ratio_pct: float | None = Field(ge=0, le=100)
    estimated: bool


class OverallReview(Model):
    quality: str
    balance: str
    curriculum_fit: str
    grade_fit: str


class FocusItem(Model):
    q_no: str
    kp_name: str
    loss_reason: str
    missing_prereq: str
    is_wrong_marked: bool
    tested_content: str = ""
    core_attribution: str = ""


class ExtractedQuestion(Model):
    q_no: str = Field(min_length=1)
    question_type: str = Field(min_length=1)
    difficulty: Literal["基础", "中档", "压轴"]
    module: str
    sub_topic: str
    kp_name: str
    score: float = Field(gt=0, allow_inf_nan=False)


class ExtractedType(Model):
    type_name: str
    count: int = Field(gt=0)
    score: float = Field(gt=0, allow_inf_nan=False)
    ratio_pct: float = Field(ge=0, le=100)
    modules_and_features: str


class PaperExtraction(Model):
    """Enrollment upstream data only; no standalone report or lesson plan."""
    total_score: float | None = Field(gt=0, allow_inf_nan=False)
    duration_minutes: int | None = Field(gt=0)
    difficulty: float = Field(ge=1, le=5)
    discrimination: Literal["高", "中", "低", "待核验"]
    discrimination_note: str
    questions: list[ExtractedQuestion] = Field(min_length=1)
    focus_items: list[FocusItem]
    uncertainty_notes: list[str] = Field(default_factory=list)


class ImprovementPriority(Model):
    rank: int = Field(ge=1)
    kp_name: str
    fix_method: str
    lesson_plan_slot: str


class PaperAnalysisAgentOutput(Model):
    uncertainty_notes: list[str]
    paper_meta: PaperMeta
    knowledge_distribution: list[KnowledgeDistribution]
    overall_review: OverallReview
    focus_items: list[FocusItem]
    improvement_priorities: list[ImprovementPriority]
    archived_data: ArchiveData
    question_type_rows: list[ExtractedType] = Field(default_factory=list)
    questions: list[ExtractedQuestion] = Field(default_factory=list)
    difficulty_ratio: dict[str, float] = Field(default_factory=dict)
