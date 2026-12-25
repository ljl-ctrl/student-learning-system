"""Orchestrate a single-paper alignment using pre-exam classroom evidence."""

import logging

from student_learning_system.agents.diagnosis.schemas import ProfileSnapshot
from student_learning_system.integrations import llm_gateway

from . import scoring, verifier
from .context import aggregate_chapter_states, build_whitelist_payload, filter_lesson_summaries
from .prompt import SYSTEM_PROMPT
from .schemas import (
    AlignmentCard,
    AlignmentNarrativeDraft,
    ExamAlignmentOutput,
    HighlightedQuote,
    RoadmapStep,
    StageSummaryCard,
)

LOGGER = logging.getLogger(__name__)


def _group(row):
    return "reviewed" if row.stage.startswith("reviewed") else row.stage


def _stage_stat(score, group):
    maximum = getattr(score, f"{group}_total")
    achieved = getattr(score, f"{group}_got")
    if achieved is None:
        wrong = getattr(score, f"{group}_wrong_count")
        count = getattr(score, f"{group}_count")
        return f"{wrong}/{count} 题标错 · 卷面 {maximum:g} 分"
    return f"实得 {achieved:g}/{maximum:g} 分"


def fallback(score, questions, chapters, lesson_summaries, chapter_states):
    """Build factual cards and an actionable practice sequence from reconciled rows."""
    descriptions = {
        "reviewed": "已完成讲评巩固的内容可通过独立复做、审题和验算进一步提高答题稳定性。",
        "just_taught": "刚接触的内容仍处于理解向熟练过渡的阶段，可结合课堂练习继续巩固。",
        "not_taught": "考前尚无实际授课记录的内容属于后续学习范围，适合循序渐进补充。",
    }
    lessons = {lesson["lesson_id"]: lesson for lesson in lesson_summaries}
    takeaways, cards = [], []
    references = {}
    for state in chapter_states.values():
        references.setdefault(state["lesson_id"], []).append(state)
    highlighted_id = max(
        references,
        key=lambda lid: (
            len(str(lessons[lid].get("raw_text") or "")) >= 120,
            len(references[lid]),
            sum(row.max_score for row in questions if row.lesson_id == lid),
            lessons[lid]["lesson_date"],
            len(str(lessons[lid].get("raw_text") or "")),
        ),
        default=None,
    )
    highlighted_quotes = []
    for group in scoring.GROUPS:
        group_rows = [row for row in questions if _group(row) == group]
        group_chapters = [chapter for chapter in chapters if chapter.stage_group == group]
        stat = _stage_stat(score, group)
        description = descriptions[group] if group_rows else "本卷没有归入这一进度的题目。"
        takeaway = StageSummaryCard(
            stage_group=group,
            title=scoring.STAGE_LABELS[group],
            stat_label=stat,
            body=description,
        )
        takeaways.append(takeaway)
        for chapter in group_chapters:
            rows = [row for row in group_rows if row.chapter == chapter.chapter]
            _, state = scoring.resolve_question_stage(chapter.chapter, chapter_states)
            lid = state["lesson_id"] if state else None
            evidence = state.get("evidence_quote") if state else None
            if lid and evidence and takeaway.lesson_id is None:
                takeaway.lesson_id = lid
                takeaway.quote_label = f"{lessons[lid]['lesson_date']} 课堂原话"
                takeaway.quote_text = evidence
            score_label = (
                f"实得 {chapter.got_score:g}/{chapter.max_score:g} 分"
                if chapter.got_score is not None
                else f"{chapter.wrong_question_count}/{chapter.question_count} 题标错 · 卷面 {chapter.max_score:g} 分"
            )
            cards.append(
                AlignmentCard(
                    stage_group=group,
                    date_label=lessons[lid]["lesson_date"] if lid else "暂无考前课堂记录",
                    title=chapter.chapter,
                    score_label=score_label,
                    summary=description,
                    homework_note=chapter.lesson_hint or "结合本章答题情况复核练习",
                    question_chips=[dict(q_no=row.q_no, stage=row.stage) for row in rows],
                    footnote="依据考前课堂小结与本卷题目归类",
                    lesson_id=lid,
                    evidence_quote=evidence or None,
                )
            )
            if lid and lid == highlighted_id and evidence:
                quote = HighlightedQuote(
                    lesson_id=lid,
                    quote=evidence,
                    tag={"reviewed": "ok", "just_taught": "jt", "not_taught": "nt"}[group],
                )
                if quote not in highlighted_quotes:
                    highlighted_quotes.append(quote)
    if highlighted_id and highlighted_id in lessons:
        hl_extract = lessons[highlighted_id].get("extract") or {}
        for sig in hl_extract.get("student_risk_signals") or []:
            q = str(sig.get("evidence_quote") or "").strip()
            if q:
                hq = HighlightedQuote(lesson_id=highlighted_id, quote=q, tag="jt")
                if hq not in highlighted_quotes:
                    highlighted_quotes.append(hq)
        hl_struct = lessons[highlighted_id].get("structured_extract") or {}
        for hw in (hl_struct.get("loop_tracking") or {}).get("assigned_homework") or []:
            q = str(hw or "").strip()
            if q:
                hq = HighlightedQuote(lesson_id=highlighted_id, quote=q, tag="hw")
                if hq not in highlighted_quotes:
                    highlighted_quotes.append(hq)

    lead = "结合本次试卷与考前课堂记录，按实际教学进度理解答题表现，明确接下来需要巩固的内容。"
    if score.score_mode == "wrong_ids_only":
        lead += "当前仅有错题标记，各板块实际得失分仍待逐题核实。"
    return AlignmentNarrativeDraft(
        report_title="考试与课堂进度对应分析",
        parent_lead=lead,
        takeaways=takeaways,
        alignment_cards=cards,
        highlighted_lesson_id=highlighted_id,
        highlighted_quotes=highlighted_quotes,
        roadmap=[
            RoadmapStep(
                step_label="第一步",
                title="复核已讲评题目",
                gain_label="提升稳定性",
                description="重做易错题，核对审题、计算和书写过程。",
            ),
            RoadmapStep(
                step_label="第二步",
                title="巩固新授知识",
                gain_label="形成熟练度",
                description="结合课堂练习查缺补漏，逐步独立完成同类题。",
            ),
            RoadmapStep(
                step_label="第三步",
                title="逐步学习后续内容",
                gain_label="补充知识联系",
                description="随课程进度学习新知识，通过练习检验理解。",
            ),
        ],
        parent_closing="每一阶段的学习积累都值得重视，后续将结合练习反馈持续调整巩固重点。",
        staff_wechat_copy="您好，这是本次试卷与考前课堂进度的对应分析，欢迎一起交流后续巩固重点。",
        staff_verify_checklist=["核对试卷分值及错题标注", "核对课堂小结引用与授课进度"],
    )


def generate(
    body,
    *,
    student_name,
    grade,
    feedback_events,
    target_paper,
    profile_snapshot=None,
    enrolled_subjects=None,
    strict=False,
) -> ExamAlignmentOutput:
    lessons = filter_lesson_summaries(
        feedback_events, body.subject, body.exam_date, enrolled_subjects
    )
    chapter_states = aggregate_chapter_states(lessons)
    score, questions, chapters = scoring.reconcile(
        body.questions,
        score_mode=body.score_mode,
        chapter_states=chapter_states,
        total_score=body.total_score,
        got_score=body.got_score,
        wrong_q_nos=body.wrong_q_nos,
    )
    paper = {
        **target_paper,
        "exam_date": body.exam_date.isoformat(),
        "exam_title": body.exam_title,
        "score_mode": body.score_mode,
        "total_score": score.total_score,
        "got_score": score.got_score,
        "lost_score": score.lost_score,
        "wrong_q_nos": [row.q_no for row in questions if row.is_wrong],
        "wrong_questions_note": body.wrong_questions_note,
        "questions": [row.model_dump(mode="json") for row in questions],
    }
    payload = build_whitelist_payload(
        target_paper=paper,
        lesson_summaries=lessons,
        profile_snapshot=profile_snapshot,
        selected_materials=body.selected_materials,
        advisor_note=body.advisor_note,
    )
    deterministic = fallback(score, questions, chapters, lessons, chapter_states)
    try:
        draft, mode = llm_gateway.call_json(
            "exam_alignment",
            SYSTEM_PROMPT,
            payload,
            AlignmentNarrativeDraft,
            tier="reasoning",
            strict=strict,
        )
    except Exception:
        LOGGER.warning(
            "Exam alignment narrative generation failed; using deterministic cards", exc_info=True
        )
        draft, mode = None, "mock_fallback"

    def assemble(narrative, generation_mode):
        highlighted = next(
            (
                lesson
                for lesson in lessons
                if lesson["lesson_id"] == narrative.highlighted_lesson_id
            ),
            None,
        )
        output = ExamAlignmentOutput(
            **narrative.model_dump(),
            student_name=student_name,
            subject=body.subject,
            grade=grade,
            teacher_name=body.teacher_name,
            exam_date=body.exam_date.isoformat(),
            exam_title=body.exam_title,
            lesson_date_range=f"{lessons[0]['lesson_date']} 至 {lessons[-1]['lesson_date']}"
            if lessons
            else "",
            lesson_count=len(lessons),
            profile_snapshot_used=(
                ProfileSnapshot.model_validate(payload["profile_snapshot"])
                if payload["profile_snapshot"] is not None
                else None
            ),
            score_summary=score,
            questions=questions,
            chapters=chapters,
            highlighted_lesson={
                key: value for key, value in highlighted.items() if key != "structured_extract"
            } if highlighted else None,
            generation_mode=generation_mode,
        )
        output.verified_ok, output.verification_issues = verifier.verify_output(output, lessons)
        return output

    if draft is not None and {card.stage_group for card in draft.takeaways} == set(scoring.GROUPS):
        output = assemble(draft, mode)
        if output.verified_ok:
            # Narrative cards cannot supply numerical headline metrics.
            for card in output.takeaways:
                card.stat_label = _stage_stat(score, card.stage_group)
            accurate_cards = {
                (card.stage_group, card.title): card for card in deterministic.alignment_cards
            }
            if not output.alignment_cards:
                output.alignment_cards = deterministic.alignment_cards
            for card in output.alignment_cards:
                match = accurate_cards.get((card.stage_group, card.title))
                card.score_label = (
                    match.score_label if match else _stage_stat(score, card.stage_group)
                )
                card.question_chips = (
                    match.question_chips
                    if match
                    else [
                        dict(q_no=row.q_no, stage=row.stage)
                        for row in questions
                        if _group(row) == card.stage_group
                    ]
                )
            if output.highlighted_lesson is None and deterministic.highlighted_lesson_id:
                output.highlighted_lesson_id = deterministic.highlighted_lesson_id
                output.highlighted_quotes = deterministic.highlighted_quotes
                output.highlighted_lesson = next(
                    lesson
                    for lesson in lessons
                    if lesson["lesson_id"] == output.highlighted_lesson_id
                )
            output.verified_ok, output.verification_issues = verifier.verify_output(output, lessons)
            if output.verified_ok:
                return output
    return assemble(deterministic, "mock_fallback")
