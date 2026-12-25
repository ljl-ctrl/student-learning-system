from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from student_learning_system.agents.diagnosis.schemas import DiagnosisAgentOutput
from student_learning_system.integrations.llm_client import Mode
from student_learning_system.schemas.feedback import Model
from student_learning_system.services.assessment_service import AssessmentData, Dimension

Color = Literal["red", "yellow", "blue", "green"]
EnrollmentStatus = Literal["consulting", "trialed", "enrolled", "paused"]
AdviceScenario = Literal["new_consultation", "post_trial", "ongoing_service", "retention"]


class LegacyHabit(Model):
    key: str
    label: str
    options: list[str]


class LegacyChoice(Model):
    label: Literal["A", "B", "C", "D"]
    text: str
    type: Color


class LegacyPersonalityQuestion(Model):
    id: int
    title: str
    choices: list[LegacyChoice]


class LegacyPoint(Model):
    id: str
    name: str
    key_points: str = Field(alias="keyPoints")
    question_type: str = Field(alias="questionType")
    difficulty: str
    source: str | None = Field(default=None, alias="from")


class LegacyGradeGroup(Model):
    grade: str
    points: list[LegacyPoint]


class LegacySubject(Model):
    subject_id: str = Field(alias="subjectId")
    subject_name: str = Field(alias="subjectName")


class LegacySubjectDetails(LegacySubject):
    grade_groups: list[LegacyGradeGroup] = Field(alias="gradeGroups")


class LegacyAssessmentCatalog(Model):
    habits: list[LegacyHabit]
    personality: list[LegacyPersonalityQuestion]
    mastery: list[dict[str, str]]
    subjects: list[LegacySubject]
    subject: LegacySubjectDetails | None = None


class DiagnosticInput(AssessmentData):
    habits: Dimension = Field(default_factory=dict)
    parent_core_needs: str | None = None
    questionnaire: Dimension = Field(
        default_factory=dict,
        examples=[
            {
                "consultation": "首次咨询",
                "habits": {"preview": "偶尔预习"},
                "family": "家长可在周末陪伴",
                "parent_expectations": "提升解题稳定性",
            }
        ],
    )
    subject_ability: Dimension = Field(
        default_factory=dict,
        examples=[
            {
                "subjects": [
                    {
                        "subject_id": "primary-34",
                        "recent_score": 72,
                        "usual_score": 75,
                        "target_score": 85,
                        "max_score": 100,
                        "rank": "12/40",
                        "trend": "稳定",
                        "knowledge_self_assessment": {"四则运算": "掌握一般"},
                        "method_self_assessment": {"计算题": "掌握一般"},
                    }
                ],
                "entrance_papers": [{"filename": "数学入学卷.txt", "text": "试卷原文"}],
            }
        ],
    )
    habits_personality: Dimension = Field(
        default_factory=dict,
        examples=[{"answers": {"1": "A", "2": "B"}, "observation": "愿意主动提问"}],
    )


class ReportPreviewImage(Model):
    page: int
    url: str
    width: int | None = None
    height: int | None = None


class DiagnosticReportView(Model):
    id: str
    student_id: str
    created_at: datetime
    created_by: str
    mode: Mode
    subject_labels: list[str]
    summary_excerpt: str
    personality_color: Color | None
    personality_counts: dict[Color, int]
    personality_hint: str
    radar_scores: dict[str, Annotated[float, Field(ge=0, le=5)]]
    report_html: str
    is_baseline: bool

    html_content: str = ""

    @model_validator(mode="after")
    def populate_html_content(self):
        self.html_content = self.report_html
        return self

    needs_human_confirm: bool = True
    status: Literal["draft", "confirmed"] | None = None
    report_json: DiagnosisAgentOutput | None = None
    confirmed_at: datetime | None = None
    confirmed_by: str | None = None
    report_details: dict = Field(default_factory=dict)
    pdf_available: bool = False
    pdf_url: str | None = None
    pdf_download_url: str | None = None
    preview_images: list[ReportPreviewImage] = Field(default_factory=list)
    template_version: str | None = None


class AdviceInput(Model):
    followup_note: str = Field(default="", max_length=4000)


class AdviceResult(Model):
    advice_text: str
    scenario: AdviceScenario
    mode: Mode
    generated_at: datetime
