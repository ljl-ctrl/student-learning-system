"""F3-B: date-bounded evidence, audience-specific reports and retest workflow."""

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Annotated, Literal, get_args

from pydantic import Field, field_validator, model_validator

from student_learning_system.repositories import domain_store as domain
from student_learning_system.schemas.feedback import Model
from student_learning_system.services.catalog_exam_service import Exam, archived_evidence

ErrorReason = Literal[
    "尚未纳入教学范围",
    "已计划但尚未讲授",
    "学生缺勤导致遗漏",
    "已讲但掌握不足",
    "当时掌握但后续遗忘",
    "基础掌握但综合应用不足",
    "审题或计算过程错误",
    "证据不足暂无法判断",
]
ERROR_REASONS = get_args(ErrorReason)
WARNING = "本人表示听懂，尚无独立检测"
DEFAULT_SCHEDULE = (3, 7, 14)
RemediationStatus = Literal[
    "pending", "re_taught", "retesting_d3", "retesting_d7", "retesting_d14", "mastered"
]
STAGES = get_args(RemediationStatus)
PaperMode = Literal["mock_fallback", "llm", "manual"]
SubjectName = Annotated[str, Field(min_length=1, max_length=50)]
QuestionNumber = Annotated[str, Field(pattern=r"^[0-9]{1,4}(?:[.\-][0-9]{1,3})?$")]
Points = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]
FullPoints = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]
DayOffset = Annotated[int, Field(gt=0, le=365, strict=True)]
BLAME = re.compile(
    r"不是\s*机构的?责任|与\s*机构\s*无关|机构\s*(?:没有责任|无责|不承担责任)|老师\s*(?:没有责任|无责)|家长\s*(?:负全责|承担全部责任|全责)"
)


def objective_excerpt(text):
    return BLAME.sub("", text).strip(" ，,；;。") if BLAME.search(text) else text


class SubjectInput(Model):
    subject: SubjectName = "数学"


class ImportInput(SubjectInput):
    source_name: str = Field(min_length=1, max_length=255)
    score: Points | None = None
    full_score: FullPoints = 100

    @model_validator(mode="after")
    def score_bounds(self):
        if self.score is not None and self.score > self.full_score:
            raise ValueError("卷面得分不能大于满分")
        return self


class QuestionInput(Model):
    q_no: QuestionNumber
    stem: str = Field(default="", max_length=2000)
    score: Points | None = None
    full_score: FullPoints | None = None
    item_type: Literal["basic", "application", "unspecified"] = "unspecified"
    observed_error: Literal["reading", "calculation"] | None = None
    outside_teaching_scope: bool = Field(
        default=False, strict=True, description="仅在有考前教学范围记录可核对时勾选，并填写依据。"
    )
    observation_note: str = Field(default="", max_length=1000)
    error_reason: ErrorReason | None = None
    approved_for_parent: bool = Field(default=False, strict=True)

    @field_validator("q_no", mode="before")
    @classmethod
    def normalize_number(cls, value):
        return str(value) if type(value) is int else value

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.score is not None and self.full_score is not None and self.score > self.full_score:
            raise ValueError("题目得分不能大于满分")
        if self.outside_teaching_scope and not objective_excerpt(self.observation_note):
            raise ValueError("请填写考前教学范围依据")
        return self


class StoredQuestion(QuestionInput):
    # Read-only linkage for papers saved before the editor was simplified.
    kp_code: str = Field(default="", max_length=100)


class QuestionsInput(SubjectInput):
    score: Points | None = None
    full_score: FullPoints | None = None
    questions: list[QuestionInput] = Field(max_length=200)

    @model_validator(mode="after")
    def unique_questions(self):
        if len({item.q_no for item in self.questions}) != len(self.questions):
            raise ValueError("题号不能重复")
        return self


class Evidence(Model):
    occurred_at: datetime
    source_kind: Literal[
        "feedback",
        "assessment",
        "exam",
        "practice",
        "teaching_plan",
        "attendance",
        "exam_observation",
    ]
    source_id: str
    taught: bool | None = None
    attendance: Literal["present", "absent", "no_record"] = "no_record"
    self_report: Literal["understood", "not_understood", "unexpressed", "no_record"] = "no_record"
    teacher_judgment: Literal["mastered", "partial", "weak", "unrated", "no_record"] = "no_record"
    check_correct: int | None = None
    check_total: int | None = None
    quote: str = ""
    note: str = ""


class ReviewedQuestion(StoredQuestion):
    kp_label: str
    scoring_status: Literal["pending_score", "scored"]
    error_reason: ErrorReason | None
    evidence_chain: list[Evidence]
    self_report_only_warning: Literal["本人表示听懂，尚无独立检测"] | None


class PaperImportResult(Model):
    mode: Literal["mock_fallback"] = "mock_fallback"
    source_name: str
    subject: str
    grade: str
    score: Points | None = None
    full_score: FullPoints = 100
    questions: list[QuestionInput]
    message: str


class RetestTodo(Model):
    day_offset: DayOffset
    due_on: date
    label: str
    done: bool


class AssignRemediation(SubjectInput):
    q_no: QuestionNumber
    assigned_teacher: str = Field(min_length=1, max_length=100)
    schedule_days: tuple[DayOffset, DayOffset, DayOffset] = DEFAULT_SCHEDULE
    force: bool = False

    @field_validator("q_no", mode="before")
    @classmethod
    def normalize_number(cls, value):
        return QuestionInput.normalize_number(value)

    @field_validator("schedule_days")
    @classmethod
    def ascending_offsets(cls, days):
        if not days[0] < days[1] < days[2]:
            raise ValueError("三个复测间隔必须递增")
        return days


class RemediationPatch(Model):
    status: RemediationStatus | None = None
    variation_note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def at_least_one_update(self):
        if self.status is None and self.variation_note is None:
            raise ValueError("请填写状态或变式题记录")
        return self


class Remediation(Model):
    id: str
    student_id: str
    exam_id: str
    subject: str
    q_no: str
    kp_code: str
    kp_label: str
    error_reason: ErrorReason
    assigned_teacher: str
    status: RemediationStatus
    schedule_days: list[DayOffset]
    retest_todos: list[RetestTodo]
    variation_note: str
    created_at: datetime
    updated_at: datetime


class CoverageSummary(Model):
    total_lost_items: int
    taught_items: int
    planned_items: int
    absence_items: int
    independently_checked_items: int


class QualityFinding(Model):
    q_no: str
    reason: ErrorReason
    evidence_chain: list[Evidence]
    warning: str | None


class QualityReviewReport(Model):
    title: str = "教学质量复盘报告"
    reason_counts: dict[ErrorReason, int]
    evidence_gap_count: int
    coverage_summary: CoverageSummary
    findings: list[QualityFinding]


class ParentApprovedItem(Model):
    q_no: QuestionNumber
    score: Points | None
    full_score: FullPoints | None
    next_practice: str
    self_report_only_warning: Literal["本人表示听懂，尚无独立检测"] | None


class ParentAnalysisReport(Model):
    title: str = "学生考试分析报告"
    approved_items: list[ParentApprovedItem]
    encouragement: str
    next_home_steps: list[str]
    approved: bool


class TeacherAdjustment(Model):
    q_no: str
    action: str
    variation_prompt: str
    self_report_only_warning: str | None


class TeacherAdjustmentReport(Model):
    title: str = "教师教学调整方案"
    adjustment_items: list[TeacherAdjustment]
    retest_suggestions: list[RetestTodo]


class Reports(Model):
    quality_review: QualityReviewReport
    parent_analysis: ParentAnalysisReport
    teacher_adjustment: TeacherAdjustmentReport


class ReviewStudent(Model):
    id: str
    name: str
    grade: str


class ExamReview(Model):
    exam: Exam
    student: ReviewStudent
    subject: str
    score: Points | None
    full_score: FullPoints
    ocr_mode: PaperMode
    source_name: str
    questions: list[ReviewedQuestion]
    reports: Reports
    parent_report_approved: bool
    remediations: list[Remediation]
    available_reasons: list[ErrorReason]


def simulate_paper_import(filename, subject, grade):
    examples = {
        "数学": ["根据两点画出一次函数的图像。", "说明函数增减性的判断依据。"],
        "物理": ["根据总路程和总时间求平均速度。"],
        "英语": ["根据语境选择正确的动词时态。"],
    }
    return PaperImportResult(
        source_name=filename,
        subject=subject,
        grade=grade,
        questions=[
            QuestionInput(q_no=str(index), stem=stem)
            for index, stem in enumerate(examples.get(subject, []), 1)
        ],
        message="本地未接入真实 OCR 服务；此为模拟题目草稿，支持人工增改题目。",
    )


def retest_todos(today, schedule_days=DEFAULT_SCHEDULE):
    start = date.fromisoformat(today)
    return [
        dict(
            day_offset=offset,
            due_on=(start + timedelta(days=offset)).isoformat(),
            label=f"第 {offset} 天复测",
            done=False,
        )
        for offset in schedule_days
    ]


def progress_remediation(task, status):
    current, target = STAGES.index(task["status"]), STAGES.index(status)
    if target not in (current, current + 1):
        raise ValueError("只能按顺序进入下一复测状态")
    return [dict(todo, done=target >= index + 3) for index, todo in enumerate(task["retest_todos"])]


def checked_weak(item):
    return item.check_correct * 5 < item.check_total * 3


def infer_reason(question, chain):
    historical = [item for item in chain if item.source_kind != "exam_observation"]
    checks = [item for item in historical if item.check_total is not None]
    taught = any(item.taught is True for item in historical)
    planned = any(item.source_kind == "teaching_plan" for item in historical)
    if question.observed_error is not None:
        return "审题或计算过程错误"
    if question.outside_teaching_scope and not (planned or taught or checks):
        return "尚未纳入教学范围"
    if not (taught or checks) and any(item.attendance == "absent" for item in historical):
        return "学生缺勤导致遗漏"
    if checks:
        latest = checks[-1]
        if checked_weak(latest):
            if any(
                item.check_correct == item.check_total
                and item.occurred_at.date() < latest.occurred_at.date()
                for item in checks[:-1]
            ):
                return "当时掌握但后续遗忘"
            if taught:
                return "已讲但掌握不足"
        if question.item_type == "application" and latest.check_correct == latest.check_total:
            return "基础掌握但综合应用不足"
    if planned and not taught and not checks and any(item.taught is False for item in historical):
        return "已计划但尚未讲授"
    return "证据不足暂无法判断"


def review_questions(connection, paper, exam, *, receipt=None, lesson_at=None, attendance=None):
    student_id = paper["student_id"]
    exam_day = date.fromisoformat(exam["exam_date"])
    plan = domain.pre_exam_plan(connection, student_id, paper["subject"], exam["exam_date"])
    planned_codes = (
        {
            code
            for stage in json.loads(plan["stages_json"])
            for code in stage.get("kp_codes", [stage["id"]])
        }
        if plan
        else set()
    )
    if receipt is not None and receipt.student_id != student_id:
        receipt = None
    by_code = {}
    for record in archived_evidence(student_id, connection=connection, receipt=receipt):
        is_receipt = (
            receipt is not None
            and receipt.id == record.source_id
            and record.source_kind == "feedback"
        )
        occurred_at = lesson_at if is_receipt and lesson_at is not None else record.occurred_at
        if occurred_at.date() >= exam_day:
            continue
        data = record.model_dump(
            exclude={"id", "student_id", "kp_code", "occurred_at", "quote", "note"}
        )
        by_code.setdefault(record.kp_code, []).append(
            Evidence(
                **data,
                occurred_at=occurred_at,
                attendance=(attendance or "no_record") if is_receipt else "no_record",
                quote=objective_excerpt(record.quote),
                note=objective_excerpt(record.note),
            )
        )
    for code, archived in domain.pre_exam_archived_evidence(
        connection, student_id, exam["exam_date"]
    ):
        archived["quote"] = objective_excerpt(archived.get("quote", ""))
        archived["note"] = objective_excerpt(archived.get("note", ""))
        by_code.setdefault(code, []).append(Evidence.model_validate(archived))
    result = []
    for raw in paper["questions"]:
        question = StoredQuestion.model_validate(raw)
        point = domain.catalog_point(connection, question.kp_code)
        chain = list(by_code.get(question.kp_code, []))
        if question.kp_code in planned_codes:
            chain.append(
                Evidence(
                    occurred_at=plan["confirmed_at"],
                    source_kind="teaching_plan",
                    source_id=plan["id"],
                    note="考前已确认的教学计划包含该考点；计划不等于实际讲授。",
                )
            )
        if question.observed_error or question.outside_teaching_scope or question.observation_note:
            chain.append(
                Evidence(
                    occurred_at=f"{exam_day}T00:00:00+08:00",
                    source_kind="exam_observation",
                    source_id=f"{exam['id']}:{question.q_no}",
                    note=objective_excerpt(question.observation_note),
                )
            )
        chain.sort(key=lambda item: (item.occurred_at, item.source_kind, item.source_id))
        warning = (
            WARNING
            if any(item.self_report == "understood" for item in chain)
            and all(item.check_total is None for item in chain)
            else None
        )
        reason = None
        scored = question.score is not None and question.full_score is not None
        if scored and question.score < question.full_score:
            reason = question.error_reason or infer_reason(question, chain)
        data = question.model_dump(exclude={"error_reason", "stem", "observation_note"})
        result.append(
            ReviewedQuestion(
                **data,
                stem=objective_excerpt(question.stem),
                observation_note=objective_excerpt(question.observation_note),
                kp_label=objective_excerpt(point["label"]) if point else question.kp_code,
                scoring_status="scored" if scored else "pending_score",
                error_reason=reason,
                evidence_chain=chain,
                self_report_only_warning=warning,
            )
        )
    return result


def build_parent_report(questions, approved):
    """Project only allowlisted fields; never put arbitrary input strings in a family report."""
    return ParentAnalysisReport(
        approved=approved,
        approved_items=[
            ParentApprovedItem(
                q_no=item.q_no,
                score=item.score,
                full_score=item.full_score,
                next_practice=(
                    ADJUSTMENTS[item.error_reason][1]
                    if item.error_reason in ADJUSTMENTS
                    else "先说出解题思路，再独立做一道同类题。"
                ),
                self_report_only_warning=item.self_report_only_warning,
            )
            for item in questions
            if item.approved_for_parent
            and item.scoring_status == "scored"
            and (
                item.error_reason is not None
                or (
                    item.score is not None
                    and item.full_score is not None
                    and item.score < item.full_score
                )
            )
        ],
        encouragement="这次答卷提供了下一步练习的线索；每次专注改进一个小步骤。",
        next_home_steps=[
            "任选一道已审核题目，请学生讲解解题步骤，再独立复做。",
            "记录完成日期与仍有疑问的步骤。",
        ],
    )


ADJUSTMENTS = {
    "尚未纳入教学范围": ("核对教学范围后安排补充讲授。", "保留目标知识点，先给出一题最简例题。"),
    "已计划但尚未讲授": ("为该考点补排课次并记录实际讲授。", "更换题中数字，独立完成入门题。"),
    "学生缺勤导致遗漏": (
        "核对请假课次，补讲对应内容并做独立短测。",
        "使用同知识点的新例题，不给原题提示。",
    ),
    "已讲但掌握不足": ("分步重讲，核对每一步能否独立完成。", "用相同步骤求解不同数据的题目。"),
    "当时掌握但后续遗忘": (
        "先做无提示提取练习，再比较前后复测。",
        "调整问题顺序，要求独立写出关键步骤。",
    ),
    "基础掌握但综合应用不足": (
        "用基础题与综合题分别核验，讲清信息转换。",
        "更换情境并加入一条干扰信息。",
    ),
    "审题或计算过程错误": (
        "逐步复核答卷，练习标注条件和验算。",
        "互换已知与所求，保留同类易错步骤。",
    ),
    "证据不足暂无法判断": ("采集独立短测与过程记录后再判断。", "分开设置一题基础题和一题迁移题。"),
}


def build_reports(questions, approved, today):
    lost = [item for item in questions if item.error_reason is not None]
    counts = Counter(item.error_reason for item in lost)
    quality = QualityReviewReport(
        reason_counts={reason: counts[reason] for reason in ERROR_REASONS},
        evidence_gap_count=sum(
            item.error_reason == "证据不足暂无法判断" or item.self_report_only_warning is not None
            for item in lost
        ),
        coverage_summary=CoverageSummary(
            total_lost_items=len(lost),
            taught_items=max(
                sum(any(e.taught is True for e in item.evidence_chain) for item in lost),
                counts["已讲但掌握不足"] + counts["当时掌握但后续遗忘"] + counts["基础掌握但综合应用不足"],
            ),
            planned_items=max(
                sum(any(e.source_kind == "teaching_plan" for e in item.evidence_chain) for item in lost),
                counts["已计划但尚未讲授"],
            ),
            absence_items=sum(
                any(e.attendance == "absent" for e in item.evidence_chain) for item in lost
            ),
            independently_checked_items=sum(
                any(e.check_total is not None for e in item.evidence_chain) for item in lost
            ),
        ),
        findings=[
            QualityFinding(
                q_no=item.q_no,
                reason=item.error_reason,
                evidence_chain=item.evidence_chain,
                warning=item.self_report_only_warning,
            )
            for item in lost
        ],
    )
    teacher = TeacherAdjustmentReport(
        adjustment_items=[
            TeacherAdjustment(
                q_no=item.q_no,
                action=ADJUSTMENTS[item.error_reason][0],
                variation_prompt=ADJUSTMENTS[item.error_reason][1],
                self_report_only_warning=item.self_report_only_warning,
            )
            for item in lost
        ],
        retest_suggestions=retest_todos(today),
    )
    return Reports(
        quality_review=quality,
        parent_analysis=build_parent_report(questions, approved),
        teacher_adjustment=teacher,
    )
