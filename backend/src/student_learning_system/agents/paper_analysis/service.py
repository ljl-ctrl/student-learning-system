import re

from student_learning_system.agents.paper_analysis import context
from student_learning_system.agents.paper_analysis.prompt import SYSTEM_PROMPT
from student_learning_system.agents.paper_analysis.report import PaperReport
from student_learning_system.agents.paper_analysis.schemas import (
    COMPARISON_NOTICE,
    PaperAnalysisAgentOutput,
)
from student_learning_system.agents.paper_analysis.scoring import (
    PaperError,
    reconcile,
    wrong_questions,
)
from student_learning_system.integrations import llm_gateway

STEPS = {
    "paper_kpi": "正在汇总试卷基本信息与难度系数…",
    "knowledge_distribution": "正在拆解 19 题知识点与分值分布…",
    "paper_evaluation": "正在生成 6 维教研整体评价…",
    "error_focus": "正在生成错题深度聚焦卡片…",
    "teaching_suggestions": "正在规划 TOP5 必补考点与下 3 次课安排…",
    "archive_meta": "正在整理归档数据并渲染 PDF…",
}


def _request(body, exam, grade):
    payload = context.build(body, exam, grade)
    payload["wrong_questions"] = sorted(wrong_questions(body.wrong_notes))
    return ("paper_analysis", SYSTEM_PROMPT, payload, PaperReport), dict(
        tier="vision" if body.images else "fast_text", images=body.images or None
    )


def _legacy_view(report):
    """Keep the original diagnosis and comparison consumers on their existing contract."""
    k = report.paper_kpi
    d = report.knowledge_distribution
    reviews = {card.dimension: card.content for card in report.paper_evaluation}
    marked = {q.q_no for q in d.items if q.status}
    return PaperAnalysisAgentOutput(
        uncertainty_notes=[],
        paper_meta=dict(
            subject=k.subject,
            grade=k.actual_grade,
            exam_type=k.exam_type,
            total_score=k.total_score,
            duration_minutes=k.duration_minutes,
            question_count=len(d.items),
            question_types=[
                f"{t.question_type} {t.count}题 {t.score:g}分" for t in d.question_types
            ],
            difficulty=k.difficulty,
            discrimination=next((v for v in "高中低" if v in k.discrimination), "待核验"),
            discrimination_note=k.discrimination,
        ),
        knowledge_distribution=[
            dict(
                module=q.module,
                sub_topic=q.sub_topic,
                kp_name=q.kp_name,
                score=q.score,
                ratio_pct=q.ratio_pct,
                estimated="估" in k.calibration,
            )
            for q in d.items
        ],
        overall_review=dict(
            quality=reviews["命题质量"],
            balance=reviews["结构平衡性"],
            curriculum_fit=reviews["课标符合度"],
            grade_fit=reviews["年级适配性"],
        ),
        focus_items=[
            dict(
                q_no=c.q_no,
                kp_name=c.kp_name,
                loss_reason=c.loss_reason,
                missing_prereq="、".join(c.missing_prereq),
                is_wrong_marked=c.q_no in marked,
            )
            for c in report.error_focus
        ],
        improvement_priorities=[
            dict(rank=i, kp_name=a.title, fix_method=a.method, lesson_plan_slot=f"P{i}")
            for i, a in enumerate(report.teaching_suggestions.top5_points, 1)
        ],
        archived_data=report.archive_meta.model_dump(),
    ).model_dump(mode="json")


def _finish(output, body, grade):
    if output is None:
        raise PaperError("模型未配置或没有返回有效试卷分析，请检查模型配置后重试")
    if re.search(
        r"保过|保证提分|一定能上|<\s*/?(?:script|img|iframe|style|table)\b",
        output.model_dump_json(),
        re.I,
    ):
        raise PaperError("模型返回了不允许的内容，请重试")
    report = reconcile(output, body, grade)
    # Reject unsolicited grading claims even when they appear in narrative fields.
    narrative = report.model_dump_json(exclude={"archive_meta"})
    if re.search(r"(?:扣|丢|失)(?:了|分)?\s*\d+(?:\.\d+)?\s*分", narrative):
        raise PaperError("模型在正文中加入了题目扣分，请重试")
    if report.paper_kpi.got_score is None and re.search(
        r"(?:实得|实考|学生得分|实际得分|本次得分|得分率)[:：为\s]*\d", narrative
    ):
        raise PaperError("模型返回了未经老师标注的成绩，请重试")
    k = report.paper_kpi
    return dict(
        mode="llm",
        status="draft",
        report_json=report.model_dump(mode="json"),
        got_score=k.got_score,
        total_score=k.total_score,
        lost_score=k.lost_score,
        analysis_json=_legacy_view(report),
        report_markdown="",
        archived_data=report.archive_meta.model_dump(mode="json"),
        historical_comparison=dict(markdown=COMPARISON_NOTICE, evidence_refs=[]),
        evidence_refs=[],
    )


def generate(body, exam, grade, *, strict=True):
    args, kwargs = _request(body, exam, grade)
    output, _ = llm_gateway.call_json(*args, **kwargs, strict=True)
    return _finish(output, body, grade)


async def generate_stream(body, exam, grade, emit):
    args, kwargs = _request(body, exam, grade)
    tail, seen = "", set()

    async def on_chunk(event, chunk):
        nonlocal tail
        await emit(event, chunk)
        if event != "delta":
            return
        tail += chunk
        for key, message in STEPS.items():
            if key not in seen and f'"{key}"' in tail:
                seen.add(key)
                if key == "knowledge_distribution":
                    structure = re.search(r'"question_structure"\s*:\s*"([^"]+)"', tail)
                    count = re.search(r"(\d+)\s*题", structure[1]) if structure else None
                    message = message.replace("19 题", f"{count[1]} 题" if count else "全卷")
                await emit("progress", message)
        tail = tail[-2048:] if "knowledge_distribution" not in seen else tail[-32:]

    output = await llm_gateway.stream_json(*args, **kwargs, emit=on_chunk)
    return _finish(output, body, grade)
