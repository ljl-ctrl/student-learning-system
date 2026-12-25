"""Reconcile teacher-supplied scores without estimating missing marks."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from .context import resolve_question_stage
from .schemas import ChapterAlignmentRow, QuestionAlignmentRow, ScoreSummary, TargetQuestionInput


class AlignmentScoreError(ValueError):
    pass


GROUPS = ("reviewed", "just_taught", "not_taught")
STAGE_LABELS = {
    "reviewed": "已学完并讲评巩固",
    "just_taught": "刚授课，待巩固",
    "not_taught": "尚未授课",
}


def _decimal(value):
    return Decimal(str(value))


def _ratio(part, total, scale=100):
    if part is None or not total:
        return None
    return float((part / total * scale).quantize(Decimal("0.1"), ROUND_HALF_UP))


def _stats(rows, exact):
    maximum = sum((_decimal(row.max_score) for row in rows), Decimal(0))
    got = sum((_decimal(row.got_score) for row in rows), Decimal(0)) if exact else None
    wrong = [row for row in rows if row.is_wrong]
    return dict(
        max_score=maximum,
        got_score=got,
        lost_score=maximum - got if exact else None,
        score_rate=_ratio(got, maximum),
        question_count=len(rows),
        wrong_question_count=len(wrong),
        wrong_q_nos=[row.q_no for row in wrong],
        wrong_max_score=sum((_decimal(row.max_score) for row in wrong), Decimal(0)),
    )


def _json_stats(stats):
    return {
        key: float(value) if isinstance(value, Decimal) else value for key, value in stats.items()
    }


def reconcile(
    questions, *, score_mode, chapter_states, total_score=None, got_score=None, wrong_q_nos=None
) -> tuple[ScoreSummary, list[QuestionAlignmentRow], list[ChapterAlignmentRow]]:
    if score_mode not in ("per_question_scores", "wrong_ids_only"):
        raise AlignmentScoreError("未知计分模式")
    exact = score_mode == "per_question_scores"
    questions = [
        q if isinstance(q, TargetQuestionInput) else TargetQuestionInput.model_validate(q)
        for q in questions
    ]
    ids = {q.q_no for q in questions}
    if not questions or len(ids) != len(questions):
        raise AlignmentScoreError("逐题明细不能为空，题号不可重复")
    wrong_ids = set(wrong_q_nos or [])
    if wrong_ids - ids:
        raise AlignmentScoreError("错题号未在逐题明细中找到")

    rows = []
    groups, chapters, types, levels = (defaultdict(list) for _ in range(4))
    states = {}
    for q in questions:
        maximum = _decimal(q.max_score)
        got = _decimal(q.got_score) if exact and q.got_score is not None else None
        if exact and (got is None or not 0 <= got <= maximum):
            raise AlignmentScoreError(f"第 {q.q_no} 题须提供有效实得分")
        wrong = got < maximum if exact else q.is_wrong or q.q_no in wrong_ids
        if exact and (q.is_wrong or q.q_no in wrong_ids) and not wrong:
            raise AlignmentScoreError(f"第 {q.q_no} 题错题标记与实得分不符")
        group, state = resolve_question_stage(q.chapter, chapter_states)
        stage = ("reviewed_lost" if wrong else "reviewed_ok") if group == "reviewed" else group
        row = QuestionAlignmentRow(
            **q.model_dump(exclude={"got_score", "is_wrong"}),
            got_score=got,
            lost_score=maximum - got if exact else None,
            is_wrong=wrong,
            stage=stage,
            lesson_id=state["lesson_id"] if state else None,
            lesson_date_label=state["lesson_date"] if state else "暂无考前课堂记录",
        )
        rows.append(row)
        groups[group].append(row)
        chapters[(q.chapter, group)].append(row)
        states[q.chapter] = state
        levels[q.difficulty].append(row)
        types[q.question_type].append(row)

    overall = _stats(rows, exact)
    partial_wrong_only = False
    total = overall["max_score"]
    if total_score is not None and total != _decimal(total_score):
        if not exact and total < _decimal(total_score):
            partial_wrong_only = True
            total = _decimal(total_score)
        else:
            raise AlignmentScoreError(f"逐题满分合计 {total:g} 与卷面满分不符")
    achieved = (
        overall["got_score"] if exact else (_decimal(got_score) if got_score is not None else None)
    )
    if achieved is not None and not 0 <= achieved <= total:
        raise AlignmentScoreError("卷面实得分超出有效范围")
    if exact and got_score is not None and achieved != _decimal(got_score):
        raise AlignmentScoreError("逐题得分合计与卷面实得分不符")
    lost = total - achieved if achieved is not None else None
    group_stats = {group: _stats(groups[group], exact) for group in GROUPS}
    if not partial_wrong_only and (
        sum(s["max_score"] for s in group_stats.values()) != total
        or (
            exact
            and (
                sum(s["got_score"] for s in group_stats.values()) != achieved
                or sum(s["lost_score"] for s in group_stats.values()) != lost
            )
        )
    ):
        raise AlignmentScoreError("进度板块分值未通过加总校验")

    metrics = {}
    for group, stats in group_stats.items():
        metrics.update(
            {
                f"{group}_total": stats["max_score"],
                f"{group}_got": stats["got_score"],
                f"{group}_lost": stats["lost_score"],
                f"{group}_count": stats["question_count"],
                f"{group}_wrong_count": stats["wrong_question_count"],
            }
        )
        if group != "not_taught":
            metrics[f"{group}_rate"] = stats["score_rate"]
    contacted_total = metrics["reviewed_total"] + metrics["just_taught_total"]
    contacted_got = metrics["reviewed_got"] + metrics["just_taught_got"] if exact else None
    summary = ScoreSummary(
        score_mode=score_mode,
        total_score=total,
        got_score=achieved,
        lost_score=lost,
        **metrics,
        not_taught_lost_share=_ratio(metrics["not_taught_lost"], lost) if exact else None,
        adjusted_score=(
            float(round(contacted_got / contacted_total * total, 1))
            if exact and contacted_total
            else None
        ),
        wrong_ids_summary=[
            dict(stage_group=group, **_json_stats(stats)) for group, stats in group_stats.items()
        ]
        if not exact
        else [],
        difficulty_breakdown=[
            dict(label=level, difficulty=level, **_json_stats(_stats(levels[level], exact)))
            for level in ("基础", "中档", "压轴")
        ],
        type_breakdown=[
            dict(label=kind, question_type=kind, **_json_stats(_stats(items, exact)))
            for kind, items in types.items()
        ],
        audit_note=(
            "逐题分值与得失分加总核验通过"
            if exact
            else ("基于已录部分试题及卷面分值分布" if partial_wrong_only else "仅统计错题及卷面分值分布")
        ),
    )
    chapter_rows = []
    for (chapter, group), items in chapters.items():
        stats = _stats(items, exact)
        state = states[chapter]
        chapter_rows.append(
            ChapterAlignmentRow(
                chapter=chapter,
                stage_group=group,
                stage_label=STAGE_LABELS[group],
                **{
                    key: stats[key]
                    for key in (
                        "max_score",
                        "got_score",
                        "lost_score",
                        "score_rate",
                        "question_count",
                        "wrong_question_count",
                    )
                },
                lesson_refs=state["lesson_ids"] if state else [],
                lesson_hint="练习待讲评" if state and state["homework_pending"] else "",
            )
        )
    return summary, rows, chapter_rows
