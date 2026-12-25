"""F2-B view contracts and evidence-based plan progress."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import Field, model_validator

from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.integrations import llm_client
from student_learning_system.models.student_stage import Stage
from student_learning_system.schemas.assessment import AdviceScenario, EnrollmentStatus
from student_learning_system.schemas.feedback import Model
from student_learning_system.services.assessment_service import Dimension, meaningful
from student_learning_system.services.assessment_service import _fallback as fallback_reports
from student_learning_system.services.feedback_parser import POINTS, SUBJECT

PLAN_EXTRACTION_PROMPT = load_prompt_text("study_plan/plan_extract_system.txt")

ShortText = Annotated[str, Field(min_length=1, max_length=500)]
Source = Literal["manual", "assessment", "ai_draft"]
Subject = Annotated[str, Field(min_length=1, max_length=40)]


class ConsultationInput(Model):
    course_recommendations: list[ShortText] = Field(max_length=30)
    open_questions: list[ShortText] = Field(max_length=30)
    notes: str = Field(max_length=4000)
    advice_text: str | None = Field(default=None, max_length=16000)
    advice_scenario: AdviceScenario | None = None
    advice_mode: llm_client.Mode | None = None
    advice_generated_at: datetime | None = None
    enrollment_status: EnrollmentStatus | None = None


class ConsultationStudent(Model):
    id: str
    name: str
    grade: str
    school: str
    campus: str
    subjects: list[str]


class DiagnosticSummary(Model):
    title: str
    summary: str


class ConsultationView(ConsultationInput):
    enrollment_status: Stage | None
    student: ConsultationStudent
    parent_goals: Dimension
    assessment_source: Literal["baseline", "draft", "none"]
    diagnostic_summaries: dict[str, DiagnosticSummary]
    updated_at: datetime | None
    isolation_notice: str


def consultation_view(profile, data, snapshot, source, record, role):
    reports = snapshot["reports"] if snapshot else fallback_reports(profile, data).model_dump()
    access = "可编辑谈单内容"
    return ConsultationView(
        **record,
        student={key: profile[key] for key in ConsultationStudent.model_fields},
        parent_goals=data["parent_goals"],
        assessment_source=source,
        diagnostic_summaries={
            key: {field: report[field] for field in DiagnosticSummary.model_fields}
            for key, report in reports.items()
        },
        isolation_notice=f"{access}。仅显示该生档案、入学诊断摘要和谈单记录；不含课堂原文或内部员工评价。",
    )


class PlanStage(Model):
    id: ShortText
    name: ShortText
    goal: ShortText
    planned_lessons: int = Field(ge=1, strict=True)
    acceptance_method: ShortText
    note: str = Field(default="", max_length=2000)


class PlanContent(Model):
    subject: Subject = SUBJECT
    title: ShortText
    stages: list[PlanStage] = Field(min_length=1, max_length=30)
    adjustment_reason: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def unique_stage_ids(self):
        if len({stage.id for stage in self.stages}) != len(self.stages):
            raise ValueError("阶段编号重复")
        return self


class LearningPlan(PlanContent):
    @model_validator(mode="before")
    @classmethod
    def read_archived_stages(cls, value):
        if isinstance(value, dict) and "stages" in value:
            return {
                **value,
                "stages": [
                    {key: field for key, field in stage.items() if key != "kp_codes"}
                    if isinstance(stage, dict)
                    else stage
                    for stage in value["stages"]
                ],
            }
        return value

    id: str
    student_id: str
    version: int
    status: Literal["draft", "confirmed", "superseded"]
    created_from: Source
    created_by: str
    created_at: datetime
    confirmed_at: datetime | None
    confirmed_by: str | None


class GenerateDraftInput(Model):
    subject: Subject = SUBJECT


class PlanExtractionInput(Model):
    subject: Subject
    text: str = Field(min_length=1, max_length=16000)


class ExtractedStage(Model):
    name: str = Field(max_length=500)
    goal: str = Field(max_length=500)
    planned_lessons: int | None = Field(ge=1)
    acceptance_method: str = Field(max_length=500)
    note: str = Field(default="", max_length=2000)


class ExtractedPlan(Model):
    title: str = Field(default="", max_length=500)
    adjustment_reason: str = Field(default="", max_length=2000)
    stages: list[ExtractedStage] = Field(max_length=30)


def extract_teacher_plan(body: PlanExtractionInput):
    result, _ = llm_client.generate_json(
        PLAN_EXTRACTION_PROMPT,
        body.model_dump(),
        ExtractedPlan,
    )
    return result


class ConfirmPlanInput(Model):
    adjustment_reason: str | None = Field(default=None, max_length=2000)


class GeneratedPlan(Model):
    plan: LearningPlan
    mode: llm_client.Mode
    needs_human_confirm: Literal[True] = True


class StageProgress(Model):
    stage_id: str
    planned_lessons: int
    actual_lessons: int
    deviation_lessons: int
    status: Literal["passed", "consolidating", "behind", "not_started"]
    evidence_summary: str


class PlanProgress(Model):
    stages: list[StageProgress]
    total_planned: int
    total_actual: int
    overall_deviation: int


class PlanView(Model):
    student_id: str
    draft: LearningPlan | None
    current: LearningPlan | None
    versions: list[LearningPlan]
    progress: PlanProgress | None


def generate_plan(profile, subject, assessment, points=POINTS):
    generated, mode = llm_client.generate_json(
        "根据年级、学科及入学测评生成中文教学计划初稿。不虚构测评结果。"
        "以提供的教学主题为参考，按阶段写清目标、课次与验收方式。",
        {
            "grade": profile["grade"],
            "subject": subject,
            "assessment": assessment,
            "topics": list(points.values()),
        },
        PlanContent,
    )
    if generated is not None and generated.subject == subject:
        return generated, mode
    readiness = (
        "先复核入学测评记录，再确定练习难度"
        if meaningful(assessment["subject_ability"])
        else "缺少学科测评证据，先短测再确定练习难度"
    )
    stages = [
        PlanStage(
            id=code,
            name=name,
            goal=f"独立完成{name}的代表题",
            planned_lessons=3 if points is POINTS and index == 2 else 2,
            acceptance_method="独立完成 5 题，至少答对 3 题",
            note=readiness,
        )
        for index, (code, name) in enumerate(points.items())
    ]
    return PlanContent(
        subject=subject, title=f"{profile['grade']}{subject}分阶段教学计划", stages=stages
    ), "mock_fallback"


def _receipt_evidence(receipt):
    evidence = receipt.get("internal_evidence") or {}
    points = {
        point["kp_code"]: point
        for point in evidence.get("knowledge_points", [])
        if point["kp_code"] in POINTS
    }
    observations = {item["point_id"]: item for item in receipt.get("observations", [])}
    taught = set(observations) | {
        code for code, point in points.items() if point["taught_in_class"]
    }
    signals = {}
    follow_up = set()
    flags = [
        *evidence.get("risk_flags", []),
        evidence.get("next_lesson_todo", ""),
        receipt.get("next_action", ""),
    ]
    for flag in flags:
        if any(
            marker in flag
            for marker in (
                "取消补考",
                "无需补考",
                "补考已通过",
                "已赶上",
                "未落后",
                "没有落后",
                "不落后",
            )
        ):
            continue
        if any(marker in flag for marker in ("补考", "落后", "pending_retest", "behind")):
            named = {code for code, name in POINTS.items() if code in flag or name in flag}
            follow_up.update(named or (taught | points.keys()))
    for code in taught | points.keys():
        point, observation = points.get(code, {}), observations.get(code, {})
        check = observation.get("independent_check") or {}
        total = point.get("check_total") or check.get("total")
        correct = point.get("check_correct") if point.get("check_total") else check.get("correct")
        judgments = {point.get("teacher_judgment"), observation.get("teacher_view")}
        if code in follow_up:
            signals[code] = "retest"
        elif total:
            signals[code] = "check_passed" if correct * 5 >= total * 3 else "check_failed"
        elif point.get("weakness_note") or judgments & {
            "partial",
            "weak",
            "needs_help",
            "with_hint",
        }:
            signals[code] = "weak"
        elif judgments & {"mastered", "independent"}:
            signals[code] = "teacher_passed"
        elif "understood" in {point.get("student_self_report"), observation.get("self_report")}:
            signals[code] = "self_report"
    signals.update(dict.fromkeys(follow_up, "retest"))
    return taught, signals


def compute_plan_progress(plan, feedback_receipts, history=()):
    """Use distinct lessons and the latest decisive evidence per knowledge point."""

    def sort_key(receipt):
        timestamp = (
            datetime.fromisoformat(receipt["created_at"])
            if receipt.get("created_at")
            else datetime.min
        )
        if timestamp.utcoffset() is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp, receipt.get("revision", 0), receipt.get("id", "")

    lessons, latest, aliases, timestamps, events = {}, {}, {}, {}, []
    plan_codes = {code for stage in plan["stages"] for code in stage.get("kp_codes", [stage["id"]])}
    for receipt in sorted(feedback_receipts, key=sort_key):
        if receipt.get("attendance") == "absent":
            continue
        if receipt.get("student_id", plan.get("student_id")) != plan.get("student_id"):
            continue
        if receipt.get("subject", SUBJECT) != plan.get("subject", SUBJECT):
            continue
        taught, signals = _receipt_evidence(receipt)
        timestamp, revision, source = sort_key(receipt)
        lesson_id = receipt["lesson_id"]
        # New summaries are free text. Count explicit stage names only, never infer a pass.
        if not taught and not signals:
            taught = {
                stage["id"]
                for stage in plan["stages"]
                if stage.get("name")
                and (
                    stage["name"] in receipt.get("raw", "")
                    or stage["name"] in (receipt.get("topic") or "")
                )
            }
        lessons.setdefault(lesson_id, set()).update(taught)
        for alias in (source, lesson_id):
            if alias:
                aliases[alias] = lesson_id
        for code in taught | signals.keys():
            timestamps[timestamp, code] = lesson_id
        events.append((timestamp, 1, revision, signals))

    for item in history:
        code = item["kp_code"]
        if item["student_id"] != plan.get("student_id") or code not in plan_codes:
            continue
        timestamp, _, _ = sort_key({"created_at": item["occurred_at"]})
        source = item.get("lesson_id") or item["source_id"]
        matching_lesson = aliases.get(source) or timestamps.get((timestamp, code))
        lesson_id = matching_lesson or item.get("lesson_id") or timestamp
        if item["taught"]:
            lessons.setdefault(lesson_id, set()).add(code)
        signal = None
        if item["check_total"] is not None:
            signal = (
                "check_passed"
                if item["check_correct"] * 5 >= item["check_total"] * 3
                else "check_failed"
            )
        elif item["teacher_judgment"] in ("weak", "partial"):
            signal = "weak"
        elif item["teacher_judgment"] == "mastered":
            signal = "teacher_passed"
        elif item["self_report"] == "understood":
            signal = "self_report"
        if signal:
            events.append((timestamp, 0, 0, {code: signal}))
    for _, _, _, signals in sorted(events, key=lambda entry: entry[:3]):
        latest.update(signals)

    stages = []
    for stage in plan["stages"]:
        codes = set(stage.get("kp_codes", []))
        codes.add(stage["id"])
        actual = sum(bool(codes & taught) for taught in lessons.values())
        planned = stage["planned_lessons"]
        deviation = actual - planned
        signals = [latest.get(code) for code in stage.get("kp_codes", [stage["id"]])]
        passed = sum(signal in {"check_passed", "teacher_passed"} for signal in signals)
        if not actual:
            status, summary = "not_started", "无授课证据"
        elif "retest" in signals:
            status, summary = "behind", "存在待补考或落后记录"
        elif signals and passed == len(signals):
            status, summary = "passed", "已达到阶段验收要求"
        elif deviation > 0:
            status, summary = "behind", "实际授课超出计划，尚未通过"
        else:
            reasons = {
                "check_failed": "独立检测低于 60%",
                "weak": "教师记录仍需巩固",
                "self_report": "学生自述听懂但未检测",
                None: "待补充阶段验收记录",
            }
            status = "consolidating"
            summary = (
                "；".join(dict.fromkeys(reasons[signal] for signal in signals if signal in reasons))
                or "待阶段验收"
            )
        stages.append(
            dict(
                stage_id=stage["id"],
                planned_lessons=planned,
                actual_lessons=actual,
                deviation_lessons=deviation,
                status=status,
                evidence_summary=summary,
            )
        )
    total_planned = sum(stage["planned_lessons"] for stage in stages)
    total_actual = sum(stage["actual_lessons"] for stage in stages)
    return dict(
        stages=stages,
        total_planned=total_planned,
        total_actual=total_actual,
        overall_deviation=total_actual - total_planned,
    )
