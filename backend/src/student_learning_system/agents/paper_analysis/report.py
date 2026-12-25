"""Strict model contract for one paper. Derived fields are overwritten by scoring.py."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from student_learning_system.schemas.feedback import Model

from .schemas import ArchiveData

Label = Annotated[str, Field(min_length=1)]
Score = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Percent = Annotated[float, Field(ge=0, le=100)]
Level = Literal["基础", "中档", "压轴"]
Dimension = Literal[
    "命题质量", "结构平衡性", "课标符合度", "区分度表现", "年级适配性", "上下年级衔接"
]


class Gradient(Model):
    basic: Percent
    middle: Percent
    hard: Percent


class Scores(Model):
    got_score: Score | None
    lost_score: Score | None


class PaperKPI(Scores):
    title: Label
    subject: Label
    applicable_grade: Label
    actual_grade: Label
    exam_type: Label
    total_score: Score | None
    duration_minutes: int | None = Field(gt=0)
    question_structure: Label
    score_rate: Percent | None
    difficulty: float = Field(ge=1, le=5)
    difficulty_ratio: Gradient | None
    discrimination: Label
    calibration: Label


class ModuleRow(Scores):
    module: Label
    score: Score
    ratio_pct: Percent


class TypeRow(Scores):
    question_type: Label
    count: int = Field(gt=0)
    score: Score
    score_rate: Percent | None


class Question(Model):
    q_no: Label
    question_type: Label
    difficulty: Level
    module: Label
    sub_topic: Label
    kp_name: Label
    score: float = Field(gt=0, allow_inf_nan=False)
    ratio_pct: Percent | None
    status: str | None


class Distribution(Model):
    module_breakdown: list[ModuleRow]
    question_types: list[TypeRow]
    difficulty_ratio: Gradient | None
    items: list[Question] = Field(min_length=1)


class Evaluation(Model):
    dimension: Dimension
    content: Label


class ErrorCard(Model):
    q_no: Label
    question_type: Label
    difficulty: Level
    kp_name: Label
    loss_reason: Label
    missing_prereq: list[Label] = Field(min_length=1)


class Action(Model):
    title: Label
    method: Label


class Suggestions(Model):
    top5_points: list[Action] = Field(min_length=5, max_length=5)
    next_3_lessons: list[Action] = Field(min_length=3, max_length=3)
    practice_list: list[Label] = Field(min_length=1)


class Archive(ArchiveData):
    got_score: Score | None
    summary: Label
    advice: Label


class PaperReport(Model):
    paper_kpi: PaperKPI
    knowledge_distribution: Distribution
    paper_evaluation: list[Evaluation] = Field(min_length=6, max_length=6)
    error_focus: list[ErrorCard]
    teaching_suggestions: Suggestions
    archive_meta: Archive

    @model_validator(mode="after")
    def unique_dimensions(self):
        if len({card.dimension for card in self.paper_evaluation}) != 6:
            raise ValueError("六个教研维度不可重复")
        return self
