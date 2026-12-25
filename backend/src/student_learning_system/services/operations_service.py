"""Management overview and integration status for the local demo."""

import logging
import os
import re
from collections import Counter
from datetime import date
from typing import Literal

from pydantic import Field

from student_learning_system.integrations import llm_client, llm_gateway
from student_learning_system.models.student_stage import ACTIVE
from student_learning_system.models.student_stage import STAGES as STUDENT_STAGES
from student_learning_system.repositories import domain_store as domain
from student_learning_system.schemas.feedback import Model
from student_learning_system.services import catalog_exam_service as catalog
from student_learning_system.services import meeting_renewal_service as meetings

STAGES = (
    "normal",
    "prepare_results",
    "prepare_plan",
    "communicate",
    "urgent_followup",
    "closure_review",
)


class Risk(Model):
    student_id: str
    campus: str
    reason: str
    source_ids: list[str]


class CampusPromise(meetings.Promise):
    campus: str


class Rate(Model):
    completed: int
    total: int
    rate: float | None


class KPI(Model):
    stage_counts: dict[str, int]
    active_count: int
    pending_assessment_count: int
    archived_count: int
    teaching_execution: Rate = Field(
        description="已存课堂反馈 / 有签到的到课记录，仅反映已记录执行。"
    )
    comparable_assessment_summary: str
    service_completion: Rate = Field(description="交卷及到期复测中已完成的比例。")
    attendance_rate: float | None
    homework_completion_rate: float | None
    promise_completion: Rate
    remaining_cycle_distribution: dict[str, int]
    renewal_rate: float | None = None
    non_renewal_reasons: list[str] = Field(default_factory=list)
    renewal_note: str = "未记录续课决策，不据剩余课时估算续课率。"


class CampusBreakdown(Model):
    campus: str
    kpis: KPI


class ManagementOverview(Model):
    today: date
    campus_scope: str | None
    kpis: KPI
    campus_comparison: list[CampusBreakdown]
    churn_risks: list[Risk]
    churn_review_notice: str = "由班主任综合判断，不作为自动流失认定。"
    service_gaps: list[Risk]
    cross_subject_hints: list[Risk]
    global_promises: list[CampusPromise]
    teacher_evaluation_notice: str = "教师评价须结合学生基础与学习周期，不唯分数涨幅排名。"


def _rate(completed, total):
    return Rate(
        completed=completed, total=total, rate=round(completed / total, 4) if total else None
    )


def _risk(profile, reason, *sources):
    return Risk(
        student_id=profile["id"], campus=profile["campus"], reason=reason, source_ids=list(sources)
    )


def _kpis(
    connection,
    profiles,
    attendance,
    receipts,
    recorded_lessons,
    promises,
    paper_rows,
    received,
    retests,
):
    ids = {profile["id"] for profile in profiles}
    statuses = Counter(profile["stage"] for profile in profiles)
    enrolled_ids = {p["id"] for p in profiles if p["stage"] in ACTIVE}
    scoped_attendance = [row for row in attendance if row["student_id"] in ids]
    present = [row for row in scoped_attendance if row["attendance"] == "present"]
    present_lessons = {(row["student_id"], row["lesson_id"]) for row in present}
    executed = len(present_lessons & recorded_lessons)
    stages = dict.fromkeys(STAGES, 0)
    for package in domain.student_packages(connection):
        if package["student_id"] in enrolled_ids:
            stages[
                meetings.classify_weeks(package["remaining_lessons"], package["weekly_rate"])[1]
            ] += 1
    scoped_promises = [item for item in promises if item.student_id in ids]
    fulfilled = sum(item.status == "done" for item in scoped_promises)
    papers = [row for row in paper_rows if row.student_id in ids]
    papers_done = sum((row.exam_id, row.student_id, row.subject) in received for row in papers)
    due_retests = [todo for student_id, _, todo in retests if student_id in ids]
    retests_done = sum(todo["done"] for todo in due_retests)
    score_count = domain.scored_exam_count(connection, ids)
    homework = []
    for row in present:
        receipt = receipts.get(row["student_id"])
        if receipt and receipt.lesson_id == row["lesson_id"]:
            outcomes = set(
                re.findall(
                    r"(?:^|[。！？；;，,\n])\s*(?:上次|上节课|本次)?作业\s*(?:[:：]\s*)?"
                    r"(已完成|未完成|全部完成|只完成部分)(?=$|[。！？；;，,\s])",
                    receipt.raw,
                )
            )
            if outcomes and outcomes <= {"已完成", "全部完成"}:
                homework.append(True)
            elif outcomes and outcomes <= {"未完成", "只完成部分"}:
                homework.append(False)
    reasons = Counter(
        row["reason"]
        for row in domain.closures(connection, ids)
        if row["student_id"] in ids and row["reason"].strip()
    )
    return KPI(
        stage_counts={stage: statuses[stage] for stage in STUDENT_STAGES},
        active_count=sum(statuses[stage] for stage in ACTIVE),
        pending_assessment_count=statuses["consulting"],
        archived_count=statuses["lost"],
        teaching_execution=_rate(executed, len(present_lessons)),
        comparable_assessment_summary=f"已记录 {score_count} 条考试成绩；未确认同范围、同难度及评分口径，不判定涨跌。",
        service_completion=_rate(
            papers_done + retests_done,
            len(papers) + len(due_retests),
        ),
        promise_completion=_rate(fulfilled, len(scoped_promises)),
        remaining_cycle_distribution=stages,
        attendance_rate=_rate(len(present), len(scoped_attendance)).rate,
        homework_completion_rate=_rate(sum(homework), len(homework)).rate,
        non_renewal_reasons=sorted(reasons, key=lambda reason: (-reasons[reason], reason)),
    )


def build_management_overview(role, campus_scope, *, connection, today, receipts):
    """Count recorded evidence only; null rates have no denominator."""
    if role == "campus_manager" and campus_scope is None:
        raise ValueError("campus scope is required")
    profiles = {
        item["id"]: item
        for item in domain.students(connection)
        if item.get("campus") not in (None, "", "全部校区")
        and (campus_scope is None or item["campus"] == campus_scope)
    }
    attendance = list(domain.attendance(connection, today.isoformat()))
    present_ids = {
        row["student_id"]
        for row in attendance
        if row["attendance"] == "present" and row["student_id"] in profiles
    }
    recorded_lessons = set(
        domain.archived_feedback_keys(connection, present_ids, today.isoformat())
    )
    recorded_lessons.update((sid, receipt.lesson_id) for sid, receipt in receipts.items())
    promises, churn, gaps, cross = [], [], [], []
    exams = [catalog.Exam.model_validate(item) for item in domain.exams(connection)]
    completed_exams = {item.id: item.title for item in exams if item.exam_date < today}
    paper_rows = catalog.build_exam_matrix(
        [item for item in exams if item.id in completed_exams],
        list(profiles.values()),
        domain.submissions(connection),
    )
    received = {
        (item.exam_id, item.student_id, item.subject)
        for item in paper_rows
        if item.status != "missing"
    }
    retests = [
        (row["student_id"], row["id"], todo)
        for row in domain.remediations(connection)
        for todo in row["retest_todos"]
        if todo["due_on"] <= today.isoformat()
    ]
    for row in attendance:
        profile = profiles.get(row["student_id"])
        if profile and profile["status"] in ACTIVE and row["attendance"] == "absent":
            churn.append(
                _risk(profile, f"{row['occurred_on']} 缺勤；由班主任综合判断。", row["lesson_id"])
            )
    for student_id, profile in profiles.items():
        for row in domain.promises(connection, student_id):
            promise = CampusPromise(
                **meetings.promise_view(row, today).model_dump(), campus=profile["campus"]
            )
            promises.append(promise)
        if profile["status"] not in ACTIVE:
            continue
        if len(profile["subjects"]) > 1 and (
            student_id in receipts or domain.scored_exams(connection, student_id)
        ):
            cross.append(
                _risk(
                    profile,
                    "、".join(profile["subjects"])
                    + "：建议联合复核学习负荷与阶段证据，不推断学科间因果。",
                    student_id,
                )
            )
    for row in paper_rows:
        if (row.exam_id, row.student_id, row.subject) not in received:
            gaps.append(
                _risk(
                    profiles[row.student_id],
                    f"{completed_exams[row.exam_id]}：近期有{row.subject}试卷需要分析。",
                    row.exam_id,
                )
            )
    for student_id, source_id, todo in retests:
        if student_id in profiles and not todo["done"]:
            gaps.append(
                _risk(profiles[student_id], f"到期复测未完成（{todo['due_on']}）。", source_id)
            )

    def kpis(group):
        return _kpis(
            connection,
            group,
            attendance,
            receipts,
            recorded_lessons,
            promises,
            paper_rows,
            received,
            retests,
        )

    return ManagementOverview(
        today=today,
        campus_scope=campus_scope,
        kpis=kpis(list(profiles.values())),
        campus_comparison=[
            CampusBreakdown(
                campus=campus,
                kpis=kpis([item for item in profiles.values() if item["campus"] == campus]),
            )
            for campus in sorted({item["campus"] for item in profiles.values()})
        ],
        churn_risks=churn,
        service_gaps=gaps,
        cross_subject_hints=cross,
        global_promises=promises,
    )


def _redact_secrets(text):
    secrets = {
        value.strip()
        for key, value in os.environ.items()
        if len(value.strip()) >= 8
        and re.search(
            r"(?:^|_)(?:API_KEY|PASSWORD|PASSWD|SECRET|TOKEN|PRIVATE_KEY)(?:_|$)", key.upper()
        )
    }
    for secret in sorted(secrets, key=lambda value: (-len(value), value)):
        text = re.sub(re.escape(secret), "[redacted]", text, flags=re.IGNORECASE)
    return text


class LLMStatus(Model):
    configured: bool
    mode: llm_client.Mode
    model: str
    base_url_host: str


class TierStatus(LLMStatus):
    tier: llm_gateway.Tier
    using_default_fallback: bool


class UsageMetrics(Model):
    total_calls: int
    ok_count: int
    fallback_count: int
    unconfigured_count: int
    error_count: int
    avg_latency_ms: float
    total_prompt_tokens: int
    total_completion_tokens: int


class UsageSummary(UsageMetrics):
    by_agent: dict[str, UsageMetrics]


class IntegrationStatus(Model):
    llm_status: LLMStatus
    tiers: list[TierStatus]
    usage_summary: UsageSummary
    export: Literal["not_integrated"] = "not_integrated"
    reconciliation: Literal["not_integrated"] = "not_integrated"
    ocr: Literal["mock_fallback"] = "mock_fallback"
    voice: Literal["not_integrated"] = "not_integrated"


def integration_status(database=None):
    status = llm_client.get_llm_status()
    tiers = llm_gateway.get_tiers_status()
    summary = domain.empty_llm_usage_summary()
    try:
        with domain.connect(database or domain.database_name()) as connection:
            summary = domain.llm_usage_summary(connection)
    except Exception as exc:
        logging.getLogger(__name__).warning("LLM usage unavailable (%s)", type(exc).__name__)
    for item in (status, *tiers):
        for field in ("model", "base_url_host"):
            item[field] = _redact_secrets(item[field])
    return IntegrationStatus(llm_status=status, tiers=tiers, usage_summary=summary)
