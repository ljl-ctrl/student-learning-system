from typing import Literal

from pydantic import Field, model_validator

from student_learning_system.schemas.feedback import Model
from student_learning_system.schemas.renewal import StructuredSummary

PersonaTag = Literal["基础扎实型", "潜力待发型", "波动型", "待突破型", "需夯实型"]
Tone = Literal["green", "amber", "red", "blue"]

class CoverModule(Model):
    persona_tag: PersonaTag
    report_title: str
    tag_interpretation: str
    data_scope_note: str
    display_subtitle: str | None = None

class SubjectOverviewItem(Model):
    subject: str
    headline: str
    detail: str

class OverviewModule(Model):
    subject_diagnoses: list[SubjectOverviewItem]
    core_problem_title: str
    core_problem_summary: str

class QuestionTypeRow(Model):
    type_name: str
    count_and_score: str
    ratio_pct: float = Field(ge=0, le=100)
    modules_and_features: str

class PaperSummaryModule(Model):
    paper_title: str
    parsed_note: str
    total_score_label: str
    duration_label: str
    question_count_label: str
    question_breakdown: str
    difficulty_score: float | None = Field(ge=1, le=5)
    difficulty_label: str
    ratio_note: str
    discrimination_label: str
    discrimination_note: str
    question_types: list[QuestionTypeRow]

class HabitImpactRow(Model):
    habit: str
    status: str
    tone: Tone
    impact: str

class KnowledgePoints(Model):
    good: list[str] = Field(default_factory=list)
    mid: list[str] = Field(default_factory=list)
    bad: list[str] = Field(default_factory=list)
    not_learned: list[str] = Field(default_factory=list)
    good_note: str
    mid_note: str
    bad_note: str

class PersonalityCrossRow(Model):
    trait: str
    evidence_items: list[str]
    learning_behavior: str
    strength_or_issue: str

class SubjectDiagnosisItem(Model):
    subject: str
    habits: list[HabitImpactRow] = Field(min_length=6, max_length=6)
    knowledge_points: KnowledgePoints
    highlight_finding: str
    personality_cross_analysis: list[PersonalityCrossRow]
    overall_link: str

class SubjectDiagnosisModule(Model):
    subjects: list[SubjectDiagnosisItem]

class WeakPointCard(Model):
    index_label: str
    title: str
    freq_tag: str
    freq_tone: Tone
    bias_tag: str
    bias_tone: Tone
    tested_content: str
    student_issue: str
    core_attribution: str
    question_no: str | None = None

class DeepAnalysisModule(Model):
    section_subtitle: str
    weak_cards: list[WeakPointCard]
    bias_summary: str

class CrossCheckRow(Model):
    dimension: Literal["习惯 ⇄ 知识点", "知识点 ⇄ 错题", "习惯 ⇄ 错题"]
    finding: str
    status_tag: str
    tone: Tone

class CrossValidationModule(Model):
    cross_checks: list[CrossCheckRow] = Field(min_length=3, max_length=3)
    bias_note: str
    core_attribution_formula: str
    core_attribution_analysis: str
    correction_path: str

class StrategyRow(Model):
    plan_type: str
    tone: Tone
    timeline: str
    focus_area: str
    current_rate: str
    target_rate: str
    gap_and_difficulty: str
    strategy: str

class QuadrantItem(Model):
    key: Literal["gap", "efficiency", "sprint", "management"]
    title: str
    subtitle: str
    hit: bool
    description: str

class BehaviorCorrectionRow(Model):
    item: str
    action: str
    frequency: str
    expected_effect: str
    three_party_split: str

class ExpectedOutcomeItem(Model):
    subject: str
    score_shift: str
    path: str

class ImprovementPlanModule(Model):
    route_subtitle: str
    strategies: list[StrategyRow]
    quadrants: list[QuadrantItem] = Field(min_length=4, max_length=4)
    course_combo_title: str
    course_combo_detail: str
    behavior_corrections: list[BehaviorCorrectionRow]
    parent_actions: list[str]
    student_actions: list[str]
    org_actions: list[str]
    expected_outcomes: list[ExpectedOutcomeItem]
    confidence_note: str

class ProfileSnapshot(Model):
    overview_summary: str = Field(min_length=40, max_length=220)
    habit_risk_tags: list[str] = Field(default_factory=list, max_length=3)
    baseline_weak_modules: list[str] = Field(default_factory=list)
    communication_style: str = Field(min_length=4, max_length=200)


class DiagnosisAgentOutput(Model):
    module1_cover: CoverModule
    module2_overview: OverviewModule
    module3_paper_summary: PaperSummaryModule | None
    module4_subject_diagnosis: SubjectDiagnosisModule
    module5_deep_analysis: DeepAnalysisModule
    module6_cross_validation: CrossValidationModule
    module7_improvement_plan: ImprovementPlanModule
    profile_snapshot: ProfileSnapshot | None = None
    overview_summary: StructuredSummary | None = None
    generation_mode: Literal["llm", "mock_fallback"] = "llm"

    @model_validator(mode="after")
    def validate_cross_check_dimensions(self):
        dimensions = [item.dimension for item in self.module6_cross_validation.cross_checks]
        required = ["习惯 ⇄ 知识点", "知识点 ⇄ 错题", "习惯 ⇄ 错题"]
        if dimensions != required:
            raise ValueError("module6_cross_validation.cross_checks must use the fixed three dimensions")
        return self


class EnrollmentDiagnosisOutput(DiagnosisAgentOutput):
    """New generation protocol; archived v3 JSON may omit the structured summary."""
    overview_summary: StructuredSummary

    @model_validator(mode="after")
    def complete_modules(self):
        plan = self.module7_improvement_plan
        if not self.module2_overview.subject_diagnoses or not self.module4_subject_diagnosis.subjects:
            raise ValueError("学科诊断与整体概览必须完整")
        if len(plan.strategies) < 2 or {q.key for q in plan.quadrants} != {"gap", "efficiency", "sprint", "management"}:
            raise ValueError("提升策略需要短期与中期路径及完整四象限")
        if not all((plan.behavior_corrections, plan.parent_actions, plan.student_actions,
                    plan.org_actions, plan.expected_outcomes)):
            raise ValueError("模块7的行为方案、三方配合及预期效果不可缺项")
        return self
