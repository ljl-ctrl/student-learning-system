"""Standalone HTML renderer for dual-version parent meeting reports.

Produces self-contained, print/PDF-ready HTML documents for both the parent-facing
poster and the teacher/internal briefing, with dynamic sequential module numbering
and orphan-safe masthead typography.
"""

from __future__ import annotations

import html
import re
from string import Template
from typing import Any

from student_learning_system.core.prompt_loader import load_prompt_text

GOAL_LABELS = {
    "routine_care": "日常维系",
    "post_exam_recovery": "考后止损",
    "renewal_prep": "续费铺垫",
}


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _format_evidence_date(value: str | None) -> str:
    if not value:
        return ""
    match = re.search(r"(?:20)?\d{2}[-年](\d{1,2})[-月](\d{1,2})", str(value))
    return f"{int(match.group(1))}月{int(match.group(2))}日" if match else str(value)


def _period_text(report: dict[str, Any]) -> str:
    request = report.get("request") or {}
    summary = report.get("source_summary") or {}
    start = summary.get("period_start") or ""
    end = summary.get("period_end") or ""
    if request.get("date_range") == "all":
        return f"全部历史 · 截至 {end}" if end else "全部历史"
    if start and end:
        return f"{start} 至 {end}"
    return start or end or "依据已选学习素材"


def _selected_material_count(report: dict[str, Any]) -> int:
    selected = (report.get("source_summary") or {}).get("selected_materials") or {}
    return sum(
        int(selected.get(key) or 0)
        for key in ("assessment_count", "plan_count", "summary_count", "exam_count")
    )


def _section_counter():
    state = {"n": 0}

    def next_num() -> str:
        state["n"] += 1
        return f"{state['n']:02d}"

    return next_num


def _render_parent_title(display_name: str, grade: str, subject: str) -> str:
    """Keep the suffix phrase grouped so a single character never wraps onto its own line."""
    return (
        f'{_esc(display_name)} · '
        f'<span class="title-phrase">{_esc(grade)}{_esc(subject)}阶段复盘报告</span>'
    )


def _base_css() -> str:
    return load_prompt_text("meeting_report/parent_meeting_styles.css")


def render_parent_report_html(report: dict[str, Any], student_name: str, student_id: str) -> str:
    parent = report.get("parent_report") or {}
    request = report.get("request") or {}
    summary = report.get("source_summary") or {}
    display_name = student_name or student_id
    grade = request.get("student_grade") or "学生"
    subject = report.get("subject") or ""
    meeting_date = str(report.get("meeting_date") or "")
    period = _period_text(report)
    material_count = _selected_material_count(report)

    score = parent.get("exam_score")
    full_score = parent.get("full_score")
    has_score = score is not None and full_score not in (None, 0)
    score_pct = max(0.0, min(100.0, float(score) / float(full_score) * 100.0)) if has_score else 0.0
    score_ptr = f"{min(97.0, max(3.0, score_pct)):.1f}%"

    next_num = _section_counter()
    sections_html: list[str] = []

    if parent.get("stage_summary"):
        sections_html.append(
            '<section class="stage-summary">'
            '<span class="stage-summary__label">阶段总评</span>'
            f'<p>{_esc(parent["stage_summary"])}</p>'
            "</section>"
        )

    # Overview block
    metrics: list[tuple[str, str]] = []
    if parent.get("lesson_count") is not None:
        metrics.append(("专项课堂", f'{parent["lesson_count"]} 次'))
    if parent.get("completed_sessions") is not None and parent.get("planned_sessions") is not None:
        metrics.append(("计划进度", f'{parent["completed_sessions"]} / {parent["planned_sessions"]}'))
    topic_mastery = parent.get("topic_mastery") or []
    focus_topics = parent.get("focus_topics") or []
    if topic_mastery:
        metrics.append(("核心专题", f"{len(topic_mastery)} 个"))
    elif focus_topics:
        metrics.append(("核心专题", f"{len(focus_topics)} 个"))

    if has_score:
        reading = (
            '<div class="score-reading"><strong>家长怎么看这个分数</strong>'
            f'<p>{_esc(parent["score_interpretation"])}</p></div>'
            if parent.get("score_interpretation")
            else ""
        )
        left_overview = (
            '<article class="card-box">'
            '<div class="card-kicker">本次考试成绩水位</div>'
            f'<div class="score-value">{_esc(score)} <small>/ {_esc(full_score)} 分</small></div>'
            '<div class="score-scale">'
            f'<span class="score-pointer" style="left:{score_ptr}" aria-hidden="true"><i></i></span>'
            '<div class="score-gradient"></div>'
            '<div class="score-zones"><span>基础筑基区</span><span>中档突破区</span><span>高分冲刺区</span></div>'
            "</div>"
            f"{reading}"
            "</article>"
        )
    else:
        plan_title = summary.get("plan_title") or "已选课堂学习过程"
        plan_progress = ""
        if parent.get("completed_sessions") is not None and parent.get("planned_sessions"):
            pct = min(100.0, float(parent["completed_sessions"]) / float(parent["planned_sessions"]) * 100.0)
            plan_progress = (
                '<div class="plan-progress">'
                f'<div><span>已完成课次</span><strong>{_esc(parent["completed_sessions"])} / {_esc(parent["planned_sessions"])}</strong></div>'
                f'<span class="plan-progress__track"><i style="width:{pct:.1f}%"></i></span>'
                "</div>"
            )
        prog_text = f'<p class="score-reading__text">{_esc(parent["progress"])}</p>' if parent.get("progress") else ""
        left_overview = (
            '<article class="card-box">'
            '<div class="card-kicker">阶段学习投入与计划进度</div>'
            f'<strong class="plan-water-title">{_esc(plan_title)}</strong>'
            f"{plan_progress}{prog_text}"
            "</article>"
        )

    side_parts: list[str] = []
    if metrics:
        cards = "".join(
            f'<article class="metric-card"><span>{_esc(k)}</span><strong>{_esc(v)}</strong></article>'
            for k, v in metrics
        )
        side_parts.append(f'<div class="metric-grid">{cards}</div>')
    if focus_topics:
        pills = "".join(f"<em>{_esc(t)}</em>" for t in focus_topics)
        side_parts.append(f'<div class="topic-cluster"><span>本阶段聚焦</span><div>{pills}</div></div>')
    if parent.get("progress") and has_score:
        side_parts.append(f'<p class="overview-progress">{_esc(parent["progress"])}</p>')
    if parent.get("exam_summary"):
        side_parts.append(f'<p class="overview-progress">{_esc(parent["exam_summary"])}</p>')

    sections_html.append(
        '<section class="report-block">'
        f'<div class="block-heading"><span>{next_num()}</span><div><h2>当前成绩水位与阶段概览</h2><p>结合本次实际纳入的考试、课堂与计划记录</p></div></div>'
        f'<div class="overview-grid">{left_overview}<div class="overview-side">{"".join(side_parts)}</div></div>'
        "</section>"
    )

    # Mastery block
    if topic_mastery:
        rows = []
        for item in topic_mastery:
            focus_cls = " mastery-row--focus" if item.get("status") == "下阶段重点突破" else ""
            role = item.get("role") or ""
            level = int(item.get("level") or 0)
            bars = "".join(f'<i class="{"on" if idx < level else ""}"></i>' for idx in range(5))
            rows.append(
                f'<article class="mastery-row{focus_cls}">'
                f'<div class="mastery-topic"><strong>{_esc(item.get("topic"))}</strong>'
                f'<span class="role-badge role-badge--{_esc(role)}">{_esc(role)}</span></div>'
                f'<div class="mastery-state"><strong>{_esc(item.get("status"))}</strong>'
                f'<span class="mastery-bars mastery-bars--{_esc(role)}">{bars}</span></div>'
                f'<p>{_esc(item.get("parent_explanation"))}</p>'
                "</article>"
            )
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>核心专题掌握度图谱</h2><p>用已记录的专题事实说明当前状态与下一步</p></div></div>'
            f'<div class="mastery-list">{"".join(rows)}</div>'
            "</section>"
        )

    # Evidence block
    dedup_evidence = []
    seen_ev = set()
    for item in parent.get("progress_evidence") or []:
        t = str(item.get("title") or "").strip()
        e = str(item.get("evidence") or "").strip()
        if not t or not e or (t, e) in seen_ev:
            continue
        seen_ev.add((t, e))
        dedup_evidence.append(item)

    if dedup_evidence or parent.get("latest_progress") or parent.get("baseline_comparison") or parent.get("prior_review"):
        ev_parts = []
        if dedup_evidence:
            cards = []
            for item in dedup_evidence:
                dt = _format_evidence_date(item.get("date"))
                time_html = f'<time>{_esc(dt)}</time>' if dt else ""
                cards.append(
                    '<article class="evidence-card">'
                    f'<span class="evidence-pill">已验证进步</span>{time_html}'
                    f'<h3>{_esc(item.get("title"))}</h3>'
                    f'<p>{_esc(item.get("evidence"))}</p>'
                    f'<footer><strong>提分价值</strong>{_esc(item.get("learning_value"))}</footer>'
                    "</article>"
                )
            ev_parts.append(f'<div class="evidence-grid">{"".join(cards)}</div>')
        if parent.get("latest_progress"):
            ev_parts.append(f'<p class="latest-progress"><strong>最新进展</strong>{_esc(parent["latest_progress"])}</p>')
        comp_cards = []
        if parent.get("baseline_comparison"):
            comp_cards.append(f'<article><span>入班前后对比</span><p>{_esc(parent["baseline_comparison"])}</p></article>')
        if parent.get("prior_review"):
            comp_cards.append(f'<article><span>上次约定兑现复盘</span><p>{_esc(parent["prior_review"])}</p></article>')
        if comp_cards:
            ev_parts.append(f'<div class="comparison-grid">{"".join(comp_cards)}</div>')
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>本阶段已拿稳的进步证据</h2><p>从已选记录中提炼可复核的变化</p></div></div>'
            f'{"".join(ev_parts)}'
            "</section>"
        )

    # Coordination block
    family_actions = parent.get("family_actions") or []
    if parent.get("challenge") or parent.get("habit_focus") or family_actions:
        teacher_items = []
        if parent.get("challenge"):
            teacher_items.append(f'<div class="focus-item"><i></i><p>{_esc(parent["challenge"])}</p></div>')
        if parent.get("habit_focus"):
            teacher_items.append(f'<div class="focus-item focus-item--gold"><i></i><p>{_esc(parent["habit_focus"])}</p></div>')
        coord_parts = [f'<article class="card-box"><span class="card-kicker">机构课堂负责</span>{"".join(teacher_items)}</article>']
        if family_actions:
            li_html = "".join(
                f'<li><span>{idx + 1:02d}</span><p>{_esc(text)}</p></li>'
                for idx, text in enumerate(family_actions)
            )
            coord_parts.append(
                '<article class="card-box family-actions">'
                '<span class="card-kicker">家长每周 10 分钟轻配合清单</span>'
                f'<ol>{li_html}</ol>'
                "</article>"
            )
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>当前卡点与家校协同清单</h2><p>各自聚焦一两件能落实的行动</p></div></div>'
            f'<div class="coordination-grid">{"".join(coord_parts)}</div>'
            "</section>"
        )

    # Roadmap block
    roadmap = parent.get("roadmap") or []
    if roadmap:
        cards = []
        for idx, node in enumerate(roadmap):
            cur = " roadmap-card--current" if idx == 1 else ""
            step_tag = "地基已稳" if idx == 0 else ("即将重点突破" if idx == 1 else "综合冲刺")
            focus_items = node.get("focus_items") or []
            focus_html = (
                f'<div class="roadmap-detail"><span>主攻 / 巩固内容</span><p>{_esc(" · ".join(focus_items))}</p></div>'
                if focus_items
                else ""
            )
            action = node.get("training_action") or node.get("detail") or ""
            action_html = (
                f'<div class="roadmap-detail"><span>训练动作</span><p>{_esc(action)}</p></div>'
                if action
                else ""
            )
            goal_html = (
                f'<div class="roadmap-goal"><span>阶段目标</span><p>{_esc(node["stage_goal"])}</p></div>'
                if node.get("stage_goal")
                else ""
            )
            cards.append(
                f'<li class="roadmap-card{cur}">'
                f'<div class="roadmap-card__top"><strong>STEP {idx + 1:02d}</strong><span>{step_tag}</span></div>'
                f'<h3>{_esc(node.get("title"))}</h3>'
                f"{focus_html}{action_html}{goal_html}"
                "</li>"
            )
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>下阶段三步提分规划</h2><p>每一步都有聚焦内容、训练动作与阶段目标</p></div></div>'
            f'<ol class="roadmap-grid">{"".join(cards)}</ol>'
            "</section>"
        )

    footer_html = ""
    if parent.get("parent_message"):
        footer_html = (
            '<footer class="parent-message">'
            f'<div><span>给家长的话</span><p>{_esc(parent["parent_message"])}</p></div>'
            f'<div class="report-signoff"><strong>教研与学管服务团队</strong><span>报告生成 · {_esc(meeting_date)}</span></div>'
            "</footer>"
        )

    score_badge = ""
    if has_score:
        latest_date = parent.get("latest_exam_date") or summary.get("period_end") or ""
        score_badge = (
            '<aside class="score-badge">'
            "<span>最近一次已选成绩</span>"
            f'<strong>{_esc(score)} <small>/ {_esc(full_score)}</small></strong>'
            f'<span>{_esc(latest_date)} · {_esc(subject)}</span>'
            "</aside>"
        )

    title_text = f"{display_name} · {subject}阶段复盘报告（家长版）"
    return Template(load_prompt_text("meeting_report/parent_meeting_parent_report.html")).substitute(
        title=_esc(title_text),
        base_css=_base_css(),
        period=_esc(period),
        subject=_esc(subject),
        render_title=_render_parent_title(display_name, grade, subject),
        grade_label=_esc(request.get("student_grade") or "年级待填"),
        material_count=material_count,
        score_badge=score_badge,
        sections="".join(sections_html),
        footer=footer_html,
    )


def render_teacher_brief_html(report: dict[str, Any], student_name: str, student_id: str) -> str:
    brief = report.get("teacher_brief") or {}
    request = report.get("request") or {}
    display_name = student_name or student_id
    subject = report.get("subject") or ""
    meeting_date = str(report.get("meeting_date") or "")
    goal_label = GOAL_LABELS.get(str(report.get("meeting_goal") or ""), "阶段沟通")
    next_num = _section_counter()
    sections_html: list[str] = []

    if brief.get("strategy") or brief.get("taboo_phrases"):
        body = []
        if brief.get("strategy"):
            body.append(f'<div class="card-box"><p style="margin:0;color:#334155;font-size:13px;line-height:1.75">{_esc(brief["strategy"])}</p></div>')
        if brief.get("taboo_phrases"):
            li = "".join(f"<li>{_esc(p)}</li>" for p in brief["taboo_phrases"])
            body.append(f'<div style="margin-top:10px"><div class="card-kicker" style="margin-bottom:6px;color:#92400e">禁句提醒</div><ul class="internal-list internal-list--warn">{li}</ul></div>')
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>{_esc(brief.get("strategy_title") or "本场策略定调")}</h2><p>会前沟通基调与表达边界</p></div></div>'
            f'{"".join(body)}'
            "</section>"
        )

    if brief.get("check_items"):
        li = "".join(f"<li>{_esc(item)}</li>" for item in brief["check_items"])
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>会前核查待办</h2><p>仅限内部核对缺失或需确认事项</p></div></div>'
            f'<ul class="internal-list internal-list--check">{li}</ul>'
            "</section>"
        )

    ops_items = []
    if request.get("internal_note"):
        ops_items.append(f'<article class="card-box"><span class="card-kicker">班主任内部备注</span><p style="margin:6px 0 0;font-size:12.5px;color:#334155">{_esc(request["internal_note"])}</p></article>')
    if brief.get("package_overview"):
        ops_items.append(f'<article class="card-box"><span class="card-kicker">课包概况</span><p style="margin:6px 0 0;font-size:12.5px;color:#334155">{_esc(brief["package_overview"])}</p></article>')
    if brief.get("warning_radar"):
        li = "".join(f"<li>{_esc(x)}</li>" for x in brief["warning_radar"])
        ops_items.append(f'<div style="margin-top:6px"><span class="card-kicker" style="margin-bottom:6px">预警雷达</span><ul class="internal-list internal-list--warn">{li}</ul></div>')
    if brief.get("initial_parent_concerns"):
        li = "".join(f"<li>{_esc(x)}</li>" for x in brief["initial_parent_concerns"])
        ops_items.append(f'<div style="margin-top:6px"><span class="card-kicker" style="margin-bottom:6px">入学时家长关注点</span><ul class="internal-list">{li}</ul></div>')
    if brief.get("renewal_followups"):
        li = "".join(f"<li>{_esc(x)}</li>" for x in brief["renewal_followups"])
        ops_items.append(f'<div style="margin-top:6px"><span class="card-kicker" style="margin-bottom:6px">历史续课跟进</span><ul class="internal-list">{li}</ul></div>')
    if ops_items:
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>内部档案与课包参考</h2><p>严格保密，切勿向家长展示或复制原文</p></div></div>'
            f'<div style="display:grid;gap:10px">{"".join(ops_items)}</div>'
            "</section>"
        )

    if brief.get("translations"):
        cards = "".join(
            '<article class="qa-card">'
            f'<h3>卡点：{_esc(item.get("learning_issue"))}</h3>'
            f'<p>建议表达：{_esc(item.get("parent_facing_phrase"))}</p>'
            "</article>"
            for item in brief["translations"]
        )
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>短板的高情商表达</h2><p>把内部问题转化为家长听得懂的学习场景</p></div></div>'
            f'<div class="qa-grid">{cards}</div>'
            "</section>"
        )

    if brief.get("conversation_script"):
        cards = []
        for idx, step in enumerate(brief["conversation_script"]):
            dur = step.get("duration_minutes")
            dur_html = f'<span>约 {_esc(dur)} 分钟</span>' if dur else ""
            cards.append(
                '<article class="script-card">'
                f'<div class="script-card__head"><strong>{idx + 1:02d} · {_esc(step.get("title"))}</strong>{dur_html}</div>'
                f'<p>{_esc(step.get("dialogue"))}</p>'
                "</article>"
            )
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>控场沟通剧本</h2><p>可参考节奏逐段推进</p></div></div>'
            f'<div class="script-list">{"".join(cards)}</div>'
            "</section>"
        )

    if brief.get("objections"):
        cards = "".join(
            '<article class="qa-card">'
            f'<h3>Q{idx + 1}：{_esc(item.get("question"))}</h3>'
            f'<p>{_esc(item.get("response"))}</p>'
            "</article>"
            for idx, item in enumerate(brief["objections"])
        )
        sections_html.append(
            '<section class="report-block">'
            f'<div class="block-heading"><span>{next_num()}</span><div><h2>高频异议拆弹卡</h2><p>提前准备常见疑问的稳妥回应</p></div></div>'
            f'<div class="qa-grid">{cards}</div>'
            "</section>"
        )

    title_text = f"{display_name} · {subject}家长会内部控场内参（内部控场资料）"
    internal_title = f'{_esc(display_name)} · <span class="title-phrase">{_esc(subject)}家长会内部控场内参</span>'
    return Template(load_prompt_text("meeting_report/parent_meeting_teacher_brief.html")).substitute(
        title=_esc(title_text),
        base_css=_base_css(),
        meeting_date=_esc(meeting_date),
        subject=_esc(subject),
        goal_label=_esc(goal_label),
        internal_title=internal_title,
        sections="".join(sections_html),
    )
