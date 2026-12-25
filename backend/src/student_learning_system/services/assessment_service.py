"""Four-dimensional assessment contracts and diagnostic report generation."""

import json
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, JsonValue, field_validator

from student_learning_system.integrations import llm_client
from student_learning_system.models.student_stage import Stage
from student_learning_system.schemas.feedback import Model

Status = Stage | None
ReportMode = Literal["llm", "mock_fallback", "provided"]
NonEmpty = Annotated[str, Field(min_length=1)]
Dimension = dict[str, JsonValue]
DIMENSIONS = ("questionnaire", "subject_ability", "habits_personality", "parent_goals")
TITLES = {
    "comprehensive_diagnosis": "学生综合学情诊断报告",
    "weakness_analysis": "学科知识薄弱点分析报告",
    "teaching_suggestion": "个性化教学建议书",
    "parent_goals_record": "家长需求与阶段目标记录",
}
HABITS_DISCLAIMER = "性格与学习习惯仅辅助教学沟通，可后续更新。"


class Enrollment(Model):
    name: NonEmpty
    school: NonEmpty
    grade: NonEmpty
    campus: NonEmpty
    guardian_name: NonEmpty
    guardian_phone: NonEmpty
    owner: NonEmpty
    consultant: NonEmpty | None = None
    gender: NonEmpty | None = None
    subjects: list[NonEmpty] = Field(default_factory=list)
    next_followup_date: date | None = None
    allow_duplicate: bool = False


class StudentProfile(Model):
    source: str | None = None
    textbook: str | None = None
    next_followup_date: date | None = None
    core_needs: str | None = None
    notes: str | None = None
    id: str
    name: str
    school: str
    grade: str
    campus: str
    owner: str
    guardian_name: str | None = None
    guardian_phone: str | None = None
    consultant: str | None = None
    gender: str | None = None
    subjects: list[str]
    status: Status | Literal["pending_assessment", "active", "archived"]
    created_at: datetime


def validate_dimension(value):
    json.dumps(value, ensure_ascii=False, allow_nan=False)
    return value


class AssessmentData(Model):
    questionnaire: Dimension = Field(default_factory=dict)
    subject_ability: Dimension = Field(default_factory=dict)
    habits_personality: Dimension = Field(default_factory=dict)
    parent_goals: Dimension = Field(default_factory=dict)

    _validate_dimensions = field_validator(*DIMENSIONS)(validate_dimension)


class HabitsInput(Model):
    habits_personality: Dimension

    _validate_habits = field_validator("habits_personality")(validate_dimension)


class HabitsUpdate(HabitsInput):
    student_id: str
    updated_at: datetime
    baseline_unchanged: Literal[True] = True


class Report(Model):
    title: NonEmpty
    summary: NonEmpty
    key_points: list[NonEmpty] = Field(min_length=1)
    disclaimer: NonEmpty | None = None


class Reports(Model):
    comprehensive_diagnosis: Report
    weakness_analysis: Report
    teaching_suggestion: Report
    parent_goals_record: Report


class ReportDraft(Model):
    reports: Reports
    mode: llm_client.Mode
    needs_human_confirm: Literal[True] = True
    generated_at: datetime


class ArchiveInput(AssessmentData):
    reports: Reports | None = None


class Assessment(AssessmentData):
    id: str
    student_id: str
    status: Literal["draft", "archived"]
    updated_at: datetime


class BaselineSnapshot(Model):
    student: StudentProfile
    assessment: AssessmentData
    reports: Reports
    frozen_at: datetime
    frozen_by: str
    snapshot_hash: str = Field(
        pattern="^[a-f0-9]{64}$",
        description=("其余字段按键排序、无空格、保留 Unicode 序列化为 UTF-8 JSON 后的 SHA-256。"),
    )


class Assessments(Model):
    student_id: str
    assessment_status: Literal["not_started", "draft", "completed"] = "not_started"
    status: Status
    current_habits_personality: Dimension
    draft: Assessment | None
    archived: list[Assessment]
    baseline_snapshot: BaselineSnapshot | None


class ArchiveResult(Model):
    assessment: Assessment
    baseline_snapshot: BaselineSnapshot
    mode: ReportMode


def meaningful(value):
    if isinstance(value, dict):
        return any(meaningful(item) for item in value.values())
    if isinstance(value, list):
        return any(meaningful(item) for item in value)
    if isinstance(value, str):
        return bool(value.strip())
    return value is not None


def _describe(data, missing):
    def render(value):
        if isinstance(value, dict):
            return "；".join(
                f"{key}：{render(item)}" for key, item in value.items() if meaningful(item)
            )
        if isinstance(value, list):
            return "、".join(render(item) for item in value if meaningful(item))
        if isinstance(value, bool):
            return "是" if value else "否"
        return str(value).strip()

    def sorted_data(value):
        if isinstance(value, dict):
            return {key: sorted_data(value[key]) for key in sorted(value)}
        if isinstance(value, list):
            return [sorted_data(item) for item in value]
        return value

    return render(sorted_data(data)) if meaningful(data) else missing


def normalize_reports(reports: Reports) -> Reports:
    data = reports.model_dump()
    for key, title in TITLES.items():
        data[key]["title"] = title
    original = data["teaching_suggestion"]["disclaimer"] or ""
    if "仅辅助教学沟通，可后续更新" not in original:
        data["teaching_suggestion"]["disclaimer"] = (original + " " + HABITS_DISCLAIMER).strip()
    return Reports.model_validate(data)


def _fallback(student: dict, data: dict) -> Reports:
    questionnaire = _describe(data["questionnaire"], "尚未收集问卷，需向学员核实学习经历")
    ability = _describe(data["subject_ability"], "尚无学科测评证据，不能判定知识薄弱点")
    habits = _describe(data["habits_personality"], "尚无习惯记录，先观察课堂与独立作业表现")
    goals = _describe(data["parent_goals"], "尚未记录家长诉求，需在首次沟通时补采")
    subjects = "、".join(student["subjects"]) or "待确认学科"
    return Reports(
        comprehensive_diagnosis=Report(
            title=TITLES["comprehensive_diagnosis"],
            summary=f"{student['name']}（{student['grade']}；建档学科：{subjects}）的入学资料显示：{ability}。",
            key_points=[
                f"问卷记录：{questionnaire}。",
                f"习惯观察：{habits}。",
                f"家长沟通：{goals}。",
            ],
            disclaimer=HABITS_DISCLAIMER,
        ),
        weakness_analysis=Report(
            title=TITLES["weakness_analysis"],
            summary=f"{subjects}的初始证据：{ability}。",
            key_points=[
                "以记录中的失分题或自述困难为候选，先复做同类题，再用变式题区分偶发错误与理解困难。"
                if meaningful(data["subject_ability"])
                else f"先确认{subjects}的教材进度，以代表性基础题采集独立作答与提示后作答记录。",
                "逐项记录作答过程、所需提示和正确情况，不从单次记录外推整体能力。",
            ],
        ),
        teaching_suggestion=Report(
            title=TITLES["teaching_suggestion"],
            summary=f"结合学科证据（{ability}）与学习习惯（{habits}）制定首周教学安排。",
            key_points=[
                f"围绕{subjects}，从已有记录选一个优先主题；证据不足时先安排短测，再确定练习。",
                f"针对「{habits}」选择一项可观察行为，在课后与学员复盘，并在下一课复核。",
            ],
            disclaimer=HABITS_DISCLAIMER,
        ),
        parent_goals_record=Report(
            title=TITLES["parent_goals_record"],
            summary=f"家长原始记录：{goals}。",
            key_points=[
                "请家长确认原始诉求，选一项本阶段优先目标，并共同约定复核时间。",
                f"以现有学科记录（{ability}）为对照，协商用独立作答正确情况或任务完成情况衡量进展。",
            ],
        ),
    )


def generate_reports(student: dict, data: dict) -> tuple[Reports, llm_client.Mode]:
    context = {key: student[key] for key in ("grade", "subjects")}
    reports, mode = llm_client.generate_json(
        "你是教研助理。仅根据四维入学资料写四份中文诊断草稿，明确证据不足，不虚构成绩、结论或家长承诺。"
        "建议须可观察、可复核，不对学员贴标签。习惯和性格仅辅助教学沟通，可后续更新。",
        {"student": context, "assessment": data, "report_titles": TITLES},
        Reports,
    )
    return (normalize_reports(reports) if reports is not None else _fallback(student, data)), mode
