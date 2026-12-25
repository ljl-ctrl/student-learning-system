"""Extract the enrollment paper evidence without producing a paper report."""

import re
from collections import defaultdict

from student_learning_system.agents.paper_analysis import context
from student_learning_system.agents.paper_analysis.schemas import (
    COMPARISON_NOTICE,
    PaperAnalysisAgentOutput,
    PaperExtraction,
)
from student_learning_system.agents.paper_analysis.scoring import (
    PaperError,
    decimal,
    pct,
    teacher_marks,
    wrong_questions,
)
from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.integrations import llm_gateway

PROMPT = load_prompt_text("exam_analyzer/paper_extraction_system.txt")


def _request(body, exam, grade):
    payload = context.build(body, exam, grade)
    payload["marked_wrong_questions"] = sorted(wrong_questions(body.wrong_notes))
    return ("paper_analysis", PROMPT, payload, PaperExtraction), dict(
        tier="vision" if body.images else "fast_text", images=body.images or None,
    )


def _finish(output, body, grade):
    if not isinstance(output, PaperExtraction):
        raise PaperError("未获得有效的入学试卷结构，请重试")
    total, got, lost = teacher_marks(body)
    by_number = {}
    by_type = defaultdict(list)
    levels = defaultdict(lambda: decimal(0))
    for question in output.questions:
        question.q_no = re.sub(r"^第\s*|\s*题$", "", question.q_no).strip()
        if not question.q_no or question.q_no in by_number:
            raise PaperError("试卷题号为空或重复，请核对原卷后重试")
        by_number[question.q_no] = question
        by_type[question.question_type].append(question)
        levels[question.difficulty] += decimal(question.score)
    calculated = sum(levels.values())
    total = total if total is not None else decimal(output.total_score) if output.total_score is not None else calculated
    if total != calculated:
        raise PaperError(f"逐题分值合计 {calculated:g} 分，与满分 {total:g} 分不符")
    if got is None and lost is not None:
        got = total - lost
    if got is not None:
        if not 0 <= got <= total or (lost is not None and got + lost != total):
            raise PaperError("实得分与满分或失分不一致，请核对标注")
        lost = total - got
    marked = wrong_questions(body.wrong_notes)
    focus = {}
    for item in output.focus_items:
        item.q_no = re.sub(r"^第\s*|\s*题$", "", item.q_no).strip()
        if item.q_no not in by_number or item.q_no in focus:
            raise PaperError("重点题题号与原卷明细不一致，请重试")
        if marked:
            item.is_wrong_marked = item.q_no in marked or item.is_wrong_marked
        focus[item.q_no] = item
    if marked - focus.keys():
        raise PaperError("未完整提取老师标注的错题，请核对题号后重试")
    type_rows = []
    for name, questions in by_type.items():
        points = sum(decimal(question.score) for question in questions)
        type_rows.append(dict(type_name=name, count=len(questions), score=float(points),
                              ratio_pct=pct(points, total),
                              modules_and_features="；".join(dict.fromkeys(f"{q.module} · {q.kp_name}" for q in questions))))
    weak = list(dict.fromkeys(item.kp_name for item in focus.values() if item.is_wrong_marked))
    archive = dict(subject=body.subject, grade=grade, exam_type="baseline", total_score=float(total),
                   got_score=float(got) if got is not None else None,
                   lost_score=float(lost) if lost is not None else None,
                   difficulty=round(output.difficulty, 1), weak_points=weak,
                   summary="已提取入学试卷结构", advice="")
    evidence = PaperAnalysisAgentOutput(
        uncertainty_notes=output.uncertainty_notes,
        paper_meta=dict(subject=body.subject, grade=grade, exam_type="baseline", total_score=float(total),
                        duration_minutes=output.duration_minutes, question_count=len(by_number),
                        question_types=[f"{r['type_name']} {r['count']}题 {r['score']:g}分" for r in type_rows],
                        difficulty=archive["difficulty"], discrimination=output.discrimination,
                        discrimination_note=output.discrimination_note),
        question_type_rows=type_rows, questions=output.questions,
        difficulty_ratio={level: pct(levels[level], total) for level in ("基础", "中档", "压轴")},
        knowledge_distribution=[dict(module=q.module, sub_topic=q.sub_topic, kp_name=q.kp_name,
                                     score=q.score, ratio_pct=pct(q.score, total), estimated=False)
                                for q in output.questions],
        overall_review=dict(quality="", balance="", curriculum_fit="", grade_fit=""),
        focus_items=list(focus.values()), improvement_priorities=[], archived_data=archive,
    )
    return dict(mode="llm", status="draft", analysis_json=evidence.model_dump(mode="json"),
                archived_data=archive, got_score=archive["got_score"], total_score=archive["total_score"],
                lost_score=archive["lost_score"], report_markdown="",
                historical_comparison=dict(markdown=COMPARISON_NOTICE, evidence_refs=[]), evidence_refs=[])


def generate(body, exam, grade):
    args, kwargs = _request(body, exam, grade)
    output, _ = llm_gateway.call_json(*args, **kwargs, strict=True)
    return _finish(output, body, grade)


async def generate_stream(body, exam, grade, emit):
    args, kwargs = _request(body, exam, grade)
    output = await llm_gateway.stream_json(*args, **kwargs, emit=emit)
    return _finish(output, body, grade)
