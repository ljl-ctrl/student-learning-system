from __future__ import annotations

import math
from textwrap import wrap

from jinja2 import Environment
from markupsafe import Markup, escape

from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.services.math_renderer import format_rich_text

_STAGES = (
    ("reviewed", "已讲评巩固", "#059669", "#d1fae5"),
    ("just_taught", "刚开新课 · 待讲评", "#4f46e5", "#e0e7ff"),
    ("not_taught", "尚未授课 · 进度差", "#0284c7", "#e0f2fe"),
)
_STAGE_MAP = {
    "reviewed_ok": ("reviewed", "已讲评 · 已巩固"),
    "reviewed_lost": ("reviewed_lost", "已讲评 · 细节扣分"),
    "just_taught": ("just_taught", "刚开新课 · 待讲评"),
    "not_taught": ("not_taught", "尚未授课 · 进度差"),
}
_DIFFICULTIES = (("基础", "#059669"), ("中档", "#d97706"), ("压轴", "#c2410c"))
_BAR_WIDTH = 440
_CHAPTER_WIDTH = 360
_DONUT_RADIUS = 54


def _number(value):
    """A finite, nonnegative number for chart geometry, including empty aggregates."""
    if value is None:
        return 0.0
    result = float(value)
    return result if math.isfinite(result) and result > 0 else 0.0


def _num(value):
    return "—" if value is None else f"{float(value):.10g}"


def _rate(value, total):
    return 100 * value / total if total else None


def _pct(value):
    return "—" if value is None else f"{value:.1f}%"


def _segments(items, unit, width=_BAR_WIDTH):
    """Compute contiguous rectangles and their percentages from one denominator."""
    total = sum(item[1] for item in items)
    offset = 0.0
    segments = []
    for label, value, color in items:
        length = width * value / total if total else 0.0
        segments.append(
            {
                "label": label,
                "value": value,
                "unit": unit,
                "color": color,
                "x": offset,
                "width": length,
                "rate": _rate(value, total),
            }
        )
        offset += length
    return segments


def _donut(items, unit):
    circumference = math.tau * _DONUT_RADIUS
    arcs = _segments(items, unit, width=circumference)
    for arc in arcs:
        arc["dasharray"] = f"{arc['width']:.8f} {circumference - arc['width']:.8f}"
        arc["dashoffset"] = -arc["x"]
    return arcs


def _chapter_chart(chapters, scored):
    stage_colors = {key: color for key, _, color, _ in _STAGES}
    stage_short = {
        "reviewed": "已讲评",
        "just_taught": "刚开新课",
        "not_taught": "尚未授课",
    }
    rows = []
    gutter = 24
    column_width = (360 - gutter) // 2  # 168px per column with 24px clean gutter
    row_height = 54
    for index, chapter in enumerate(chapters):
        column = index % 2
        row_index = index // 2
        x = column * (column_width + gutter)
        y = 8 + row_index * row_height
        if scored:
            got = chapter.get("got_score")
            total = _number(chapter.get("max_score"))
            rate = _rate(_number(got), total) if got is not None else None
            metric = f"{_num(got)}/{_num(total)} ({_pct(rate)})"
        else:
            wrong = _number(chapter.get("wrong_question_count"))
            total = _number(chapter.get("question_count"))
            rate = _rate(wrong, total)
            metric = f"错 { _num(wrong) }/{ _num(total) } 题"
        names = wrap(str(chapter.get("chapter", "")), width=14) or ["—"]
        hints = wrap(str(chapter.get("lesson_hint") or ""), width=26)
        bar_y = y + 14 * len(names) + 17
        rows.append(
            {
                "x": x,
                "column_width": column_width,
                "names": [
                    {"text": name, "x": x, "y": y + 11 + 14 * i} for i, name in enumerate(names)
                ],
                "stage_label": stage_short.get(
                    chapter.get("stage_group"), str(chapter.get("stage_label", ""))[:6]
                ),
                "stage_y": bar_y - 4,
                "color": stage_colors.get(chapter.get("stage_group"), "#64748b"),
                "metric": metric,
                "bar_y": bar_y,
                "width": column_width * min(100, rate or 0) / 100,
                "hints": [
                    {"text": hint, "x": x, "y": bar_y + 22 + 12 * i}
                    for i, hint in enumerate(hints[:1])
                ],
            }
        )
    return {"rows": rows, "height": max(((len(chapters) + 1) // 2) * row_height + 6, 42)}


def _highlight_lesson(lesson, quotes):
    """Escape all text and introduce spans only at verified literal quote boundaries."""
    raw = str(lesson.get("raw_text") or "")
    matches = []
    for quote in quotes:
        tag = quote.get("tag")
        needle = str(quote.get("quote") or "").strip()
        if (
            quote.get("lesson_id") != lesson.get("lesson_id")
            or tag not in {"ok", "jt", "nt", "hw"}
            or not needle
        ):
            continue
        candidates = [needle] if raw.find(needle) != -1 else [
            part.strip() for part in needle.split("；") if len(part.strip()) >= 8
        ]
        for candidate in candidates:
            start = raw.find(candidate)
            while start != -1:
                matches.append((start, start + len(candidate), tag))
                start = raw.find(candidate, start + len(candidate))

    parts = []
    cursor = 0
    # Prefer the longer quote at the same start, then keep non-overlapping spans.
    for start, end, tag in sorted(matches, key=lambda item: (item[0], -item[1])):
        if start < cursor:
            continue
        parts.append(escape(raw[cursor:start]))
        parts.append(Markup('<span class="hl-{}">{}</span>').format(tag, raw[start:end]))
        cursor = end
    parts.append(escape(raw[cursor:]))
    return Markup("").join(parts)


_ENV = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True)
_ENV.filters.update(num=_num, pct=_pct)
_ENV.filters["math"] = lambda value: Markup(format_rich_text(value))
_TEMPLATE = _ENV.from_string(
    load_prompt_text("exam_analyzer/exam_alignment_report.html")
)


def render_exam_alignment(output, *, include_staff: bool = False) -> str:
    """Render a self-contained, printable exam alignment report."""
    data = output.model_dump(mode="json") if hasattr(output, "model_dump") else output
    # The parent context never contains the two internal-only fields.
    report = {
        key: value
        for key, value in data.items()
        if key not in {"staff_wechat_copy", "staff_verify_checklist"}
    }
    summary = report["score_summary"]
    scored = summary["score_mode"] == "per_question_scores"
    questions = report.get("questions", [])

    stages = []
    coverage_items = []
    performance_items = []
    distribution_items = []
    for key, label, color, soft in _STAGES:
        total = _number(summary.get(f"{key}_total"))
        count = _number(summary.get(f"{key}_count"))
        wrong = _number(summary.get(f"{key}_wrong_count"))
        coverage_items.append((label, total, color))
        if scored:
            got = _number(summary.get(f"{key}_got"))
            lost = _number(summary.get(f"{key}_lost"))
            loss_color = "#d97706" if key == "reviewed" else color
            earned_color = "#64748b" if key == "not_taught" else color
            bar_loss_color = "#a5b4fc" if key == "just_taught" else loss_color
            performance_items.extend(
                ((f"{label}实得", got, earned_color), (f"{label}失分", lost, bar_loss_color))
            )
            loss_label = "已讲评 · 细节扣分" if key == "reviewed" else label
            distribution_items.append((loss_label, lost, loss_color))
            if key == "not_taught" and summary.get("adjusted_score") is not None:
                metric = f"{_num(summary.get('adjusted_score'))} / {_num(summary.get('total_score'))}"
                share = summary.get("not_taught_lost_share")
                share_text = f" · 占总失分 {_pct(share)}" if share is not None else ""
                detail = f"未授失 {_num(lost)} / {_num(total)} 分{share_text}"
                card_label = "剔除未授 · 折算分"
            else:
                metric = _pct(_rate(got, total))
                detail = f"实得 {_num(got)} / {_num(total)} 分"
                card_label = f"{label} · 得分率"
        else:
            performance_items.append((label, wrong, color))
            distribution_items.append((label, wrong, color))
            metric = f"{_num(wrong)} 题"
            detail = f"共 {_num(count)} 题 · 卷面 {_num(total)} 分"
            card_label = f"{label} · 错题数"
        stages.append(
            {"key": key, "label": label, "card_label": card_label, "metric": metric, "detail": detail}
        )

    difficulty_items = [
        (
            label,
            sum(_number(q.get("max_score")) for q in questions if q.get("difficulty") == label),
            color,
        )
        for label, color in _DIFFICULTIES
    ]
    unit = "分" if scored else "题"
    lesson = report.get("highlighted_lesson")
    staff = None
    if include_staff:
        staff = {
            "copy": data.get("staff_wechat_copy"),
            "checklist": data.get("staff_verify_checklist", []),
        }
    return _TEMPLATE.render(
        r=report,
        s=summary,
        scored=scored,
        stages=stages,
        coverage=_segments(coverage_items, "分"),
        performance=_segments(performance_items, unit),
        performance_title="实得与失分对照" if scored else "错题题量分布",
        donut=_donut(distribution_items[::-1], unit),
        donut_total=sum(item[1] for item in distribution_items),
        donut_title="失分构成环形图" if scored else "错题所属进度分布环形图",
        unit=unit,
        chapter_chart=_chapter_chart(report.get("chapters", []), scored),
        difficulty=_segments(difficulty_items, "分", width=_CHAPTER_WIDTH),
        stage_map=_STAGE_MAP,
        highlighted_text=_highlight_lesson(lesson, report.get("highlighted_quotes", []))
        if lesson
        else None,
        staff=staff,
    )
