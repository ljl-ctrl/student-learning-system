from __future__ import annotations

import html
import math
import re
from collections.abc import Iterable

from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.services import diagnostic_service as diagnostic
from student_learning_system.services.math_renderer import format_rich_text

_TEMPLATE = load_prompt_text("diagnosis/report_template_v3.html")
_STYLE = re.search(r"<style>(.*?)</style>", _TEMPLATE, re.DOTALL).group(1)

def _text(value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, (list, tuple)):
        return "、".join(_text(item) for item in value)
    if isinstance(value, dict):
        return "；".join(f"{_text(key)}：{_text(item)}" for key, item in value.items())
    return format_rich_text(value)


def _cell(value) -> str:
    return f"<td>{_text(value)}</td>"


def _badge(text, tone="blue") -> str:
    safe_tone = tone if tone in ("green", "amber", "red", "blue") else "blue"
    return f'<span class="badge b-{safe_tone}">{_text(text)}</span>'


def score_bar_svg(rows: list[dict]) -> str:
    colors = {"recent": "#fb923c", "usual": "#38bdf8", "target": "#FF6600"}
    names = {"recent": "当前考试分数", "usual": "平时基线分数", "target": "目标冲刺分数"}
    items = [
        '<svg viewBox="0 0 760 175" style="width:100%;max-width:760px;height:auto;display:block;margin:0 auto;" role="img" aria-label="成绩对比柱状图" xmlns="http://www.w3.org/2000/svg">',
        '<g stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,3">',
    ]
    for x in (145, 365, 475, 585):
        items.append(f'<line x1="{x}" y1="20" x2="{x}" y2="142"/>')
    items.append('</g><g font-size="11" fill="#64748b" text-anchor="middle">')
    row = rows[0] if rows else {}
    maximum = diagnostic.number(row.get("max_score"))
    for x, label in (
        (145, "0%"),
        (365, "50%"),
        (475, "75%"),
        (585, "100%"),
    ):
        items.append(f'<text x="{x}" y="160">{html.escape(label)}</text>')
    items.append("</g>")
    for index, kind in enumerate(("recent", "usual", "target")):
        y = 30 + index * 40
        value = diagnostic.number(row.get(f"{kind}_score"))
        full = diagnostic.number(row.get(f"{kind}_max_score")) or maximum
        rate = diagnostic.score({**row, "max_score": full}, kind)
        width = max(0.0, min(440.0, (rate or 0) * 4.4))
        items.append(
            f'<text x="132" y="{y + 17}" text-anchor="end" font-size="13" font-weight="700" fill="#1B2A41">{names[kind]}</text>'
        )
        items.append(f'<rect x="145" y="{y}" width="440" height="24" rx="6" fill="#f1f5f9"/>')
        items.append(
            f'<rect x="145" y="{y}" width="{width:.1f}" height="24" rx="6" fill="{colors[kind]}"/>'
        )
        label = (
            f"{value:g} / {full:g}（{rate:.1f}%）"
            if value is not None and rate is not None
            else "暂无数据"
        )
        fill = {"recent": "#c2410c", "usual": "#0369a1", "target": "#9a3412"}[kind]
        items.append(
            f'<text x="598" y="{y + 17}" font-size="13" font-weight="700" fill="{fill}">{html.escape(label)}</text>'
        )
    return "".join(items) + "</svg>"


def _radar_point(index: int, value: float, radius: float = 105.0) -> tuple[float, float]:
    angle = math.tau * index / 8 - math.pi / 2
    return 180 + radius * value / 5 * math.cos(angle), 150 + radius * value / 5 * math.sin(angle)


def radar_svg(scores: dict[str, float]) -> str:
    axes = list(diagnostic.RADAR)
    values = [max(0.0, min(5.0, float(scores.get(axis, 0)))) for axis in axes]

    def polygon(values_: Iterable[float], radius: float = 105.0) -> str:
        return " ".join(
            f"{x:.1f},{y:.1f}"
            for i, value in enumerate(values_)
            for x, y in [_radar_point(i, value, radius)]
        )

    items = [
        '<svg viewBox="-80 0 520 310" style="width:100%;max-width:420px;height:auto;display:block;margin:0 auto;" role="img" aria-label="八维学习力雷达图" xmlns="http://www.w3.org/2000/svg">'
    ]
    for level in range(1, 6):
        stroke = "#cbd5e1" if level == 5 else "#e2e8f0"
        items.append(
            f'<polygon points="{polygon([level] * 8)}" fill="none" stroke="{stroke}" stroke-width="1"/>'
        )
    for index, axis in enumerate(axes):
        x, y = _radar_point(index, 5)
        lx, ly = _radar_point(index, 6.2)
        anchor = "middle" if index in (0, 4) else ("start" if index in (1, 2, 3) else "end")
        items.append(
            f'<line x1="180" y1="150" x2="{x:.1f}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>'
        )
        items.append(
            f'<text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="{anchor}" font-size="11.5" fill="#334155" font-weight="600">{html.escape(axis)} <tspan fill="#ea580c">{values[index]:.1f}</tspan></text>'
        )
    items.append(
        f'<polygon points="{polygon(values)}" fill="rgba(255, 102, 0, 0.18)" stroke="#FF6600" stroke-width="2.4"/>'
    )
    for index, value in enumerate(values):
        x, y = _radar_point(index, value)
        items.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#FF6600" stroke="#fff" stroke-width="1.5"/>'
        )
    return "".join(items) + "</svg>"


def _module_title(number: int, title: str, subtitle: str) -> str:
    return f'<h2 class="mod-title">模块 {number} ｜ {_text(title)} <span class="mod-sub">{_text(subtitle)}</span></h2>'


def _knowledge_group(label: str, values: list[str], tone: str, note: str) -> str:
    if not values:
        return ""
    tags = "".join(f'<span class="kp-tag kt-{tone}">{_text(value)}</span>' for value in values)
    color = {
        "good": "#065f46",
        "mid": "#92400e",
        "bad": "#991b1b",
        "none": "#475569",
    }.get(tone, "#475569")
    note_text = f" · {_text(note)}" if note else ""
    return (
        f'<div class="kp-group">'
        f'<div class="kp-label" style="color:{color};">{_text(label)}（{len(values)} 项{note_text}）</div>'
        f'<div class="kp-tags">{tags}</div></div>'
    )


def _score_label(row: dict, kind: str) -> str:
    value, maximum = row.get(f"{kind}_score"), row.get(f"{kind}_max_score") or row.get("max_score")
    if value is None:
        return "—"
    return f"{value} / {maximum}" if maximum is not None else str(value)


def _module3(paper: dict | None) -> str:
    if paper is None:
        return (
            _module_title(3, "试卷总评", "无试卷样本")
            + '<div class="info-box ib-amber"><strong>当前诊断口径：</strong>'
            "未上传原卷，基于自报基线与卷面反馈诊断，结合学习习惯、知识点自评和四色性格测评制定提升方案。</div>"
        )
    parts = [
        _module_title(3, f'试卷总评（{paper["paper_title"]}）', paper["parsed_note"]),
        '<div class="paper-grid">',
    ]
    for label, value, note in (
        ("总分值与考试时间", paper["total_score_label"], paper["duration_label"]),
        ("题目数量", paper["question_count_label"], paper["question_breakdown"]),
        (
            "难度系数（1.0–5.0）",
            f'{paper["difficulty_score"]:.1f} {paper["difficulty_label"]}' if paper["difficulty_score"] is not None else paper["difficulty_label"],
            paper["ratio_note"],
        ),
        ("区分度评价", paper["discrimination_label"], paper["discrimination_note"]),
    ):
        parts.append(
            f'<div class="paper-stat"><div class="k">{_text(label)}</div>'
            f'<div class="v">{_text(value)}</div><div class="s">{_text(note)}</div></div>'
        )
    if not paper["question_types"]:
        return "".join(parts) + '</div><div class="info-box ib-blue">' + _text(paper["question_breakdown"] or "历史试卷仅保留总评数据") + '</div>'
    parts.append(
        '</div><table><thead><tr><th style="width:16%;">题型</th><th style="width:18%;">题量与分值</th>'
        '<th style="width:10%;">占比</th><th>覆盖核心模块与命题特点</th></tr></thead><tbody>'
    )
    for item in paper["question_types"]:
        parts.append(
            f'<tr><td><strong>{_text(item["type_name"])}</strong></td>'
            f'{_cell(item["count_and_score"])}<td>{float(item["ratio_pct"]):.1f}%</td>'
            f'{_cell(item["modules_and_features"])}</tr>'
        )
    return "".join(parts) + "</tbody></table>"


def _module4(structured: dict, rows: list[dict], radar_scores: dict[str, float], papers: list[dict], answers: dict) -> str:
    module = structured["module4_subject_diagnosis"]
    parts = [_module_title(4, "学科深度诊断", "6 维全量拆解")]
    for subject in module["subjects"]:
        row = next(
            (
                item
                for item in rows
                if item.get("label") == subject["subject"]
                or item.get("display_subject") == subject["subject"]
            ),
            rows[0] if rows else {},
        )
        row = dict(row)
        baseline = diagnostic.number(row.get("usual_score"))
        if baseline is None:
            baseline = diagnostic.number(row.get("recent_score"))
        row["usual_score"] = baseline
        sample = next((p.get("archived_data") or {} for p in papers if diagnostic.normalize_subject_name(p.get("subject")) == diagnostic.normalize_subject_name(row.get("subject_key"))), {})
        sample_score = diagnostic.number(sample.get("got_score"))
        sample_full = diagnostic.number(sample.get("total_score"))
        if sample_score is not None and sample_full and sample_score <= sample_full:
            row.update(recent_score=sample_score, recent_max_score=sample_full)
        parts.append(f'<h3 class="sec-title">(1) {_text(subject["subject"])} · 成绩数据卡片</h3><div class="kpi-grid">')
        for label, kind in (
            ("当前分数（单次原卷）" if row.get("recent_max_score") else "当前分数（自报最近考试）", "recent"),
            ("平时分数（长期基线）", "usual"),
            ("目标分数", "target"),
        ):
            rate = diagnostic.score({**row, "max_score": row.get(f"{kind}_max_score") or row.get("max_score")}, kind)
            cls = "kpi hl" if kind == "target" else "kpi"
            parts.append(
                f'<div class="{cls}"><div class="k">{_text(label)}</div>'
                f'<div class="v">{_text(_score_label(row, kind))}</div>'
                f'<div class="s">{f"得分率 {rate:.1f}%" if rate is not None else "按已提供数据计算"}</div></div>'
            )
        rank = row.get("rank") or "—"
        rank_pct = None
        if isinstance(rank, str) and "/" in rank:
            try:
                first, total = (float(x) for x in rank.split("/", 1))
                rank_pct = first / total * 100 if total else None
            except ValueError:
                pass
        recent_n = diagnostic.number(row.get("recent_score"))
        target_n = diagnostic.number(row.get("target_score"))
        comparable = not row.get("recent_max_score") or row["recent_max_score"] == diagnostic.number(row.get("max_score"))
        gap_base = recent_n if comparable else baseline
        gap = target_n - gap_base if gap_base is not None and target_n is not None else None
        parts.append(
            f'<div class="kpi"><div class="k">班级排名</div><div class="v">{_text(rank)}</div>'
            f'<div class="s">{f"约前 {rank_pct:.1f}%" if rank_pct is not None else "按原始记录展示"}</div></div>'
            f'<div class="kpi"><div class="k">近期趋势</div><div class="v" style="font-size:17px;padding-top:4px;">{_text(row.get("trend") or "按现有记录")}</div>'
            '<div class="s">长期基线与单次发挥分开观察</div></div>'
            f'<div class="kpi hl"><div class="k">目标差距</div><div class="v">{f"{gap:g} 分" if gap is not None else "—"}</div>'
            f'<div class="s">{"当前分数到目标分数" if comparable else "长期基线到目标分数（满分口径不同）"}</div></div></div>'
        )
        parts.append(
            '<h3 class="sec-title">(2) 学习习惯诊断</h3><table><thead><tr>'
            '<th style="width:15%;">学习习惯</th><th style="width:14%;">当前状态</th>'
            '<th>对成绩的具体影响</th></tr></thead><tbody>'
        )
        for habit in subject["habits"]:
            parts.append(
                f'<tr><td><strong>{_text(habit["habit"])}</strong></td>'
                f'<td>{_badge(habit["status"], habit["tone"])}</td>'
                f'<td>{_text(habit["impact"])}</td></tr>'
            )
        kp = subject["knowledge_points"]
        parts.append('</tbody></table><h3 class="sec-title">(3) 知识点掌握情况（纯文字圆角标签）</h3><div class="kp-box">')
        parts.append(_knowledge_group("✅ 掌握较好", kp["good"], "good", kp["good_note"]))
        parts.append(_knowledge_group("⚠️ 掌握一般", kp["mid"], "mid", kp["mid_note"]))
        parts.append(_knowledge_group("❌ 掌握不理想", kp["bad"], "bad", kp["bad_note"]))
        parts.append(_knowledge_group("未学到", kp["not_learned"], "none", ""))
        parts.append(
            f'</div><div class="info-box ib-purple"><strong>💡 亮点发现：</strong>{_text(subject["highlight_finding"])}</div>'
            f'<h3 class="sec-title">(4) 成绩对比柱状图（内联 SVG）</h3><div class="chart-panel">{score_bar_svg([row])}</div>'
            '<h3 class="sec-title">(5) 性格与学习力雷达图（满分 5.0 分 · 原版 8 维）</h3>'
            f'<div class="chart-panel"><div class="radar-section"><div>{radar_svg(radar_scores)}</div><div>'
            f'<div style="font-size:13px;font-weight:700;color:#1B2A41;margin-bottom:10px;">八维学习力评分明细（已答 {len(list(diagnostic.choices(answers)))} / 8 题）</div><div class="dim-grid">'
        )
        for axis in diagnostic.RADAR:
            parts.append(
                f'<div class="dim-card"><span class="dim-name">{_text(axis)}</span>'
                f'<span class="dim-val">{float(radar_scores.get(axis, 0)):.1f}</span></div>'
            )
        ordered = sorted(
            ((float(radar_scores.get(axis, 0)), axis) for axis in diagnostic.RADAR), reverse=True
        )
        parts.append(
            f'</div><div style="font-size:12px;color:#64748b;margin-top:10px;">'
            f'最高维：{_text(ordered[0][1])}（{ordered[0][0]:.1f}）；'
            f'最低维：{_text(ordered[-1][1])}（{ordered[-1][0]:.1f}）。</div></div></div></div>'
            '<h3 class="sec-title">(6) 性格 ⇄ 学习力交叉分析</h3><table><thead><tr>'
            '<th style="width:22%;">性格特质</th><th style="width:30%;">对应的学习行为</th>'
            '<th>数据印证（优势 / 矛盾点 / 短板）</th></tr></thead><tbody>'
        )
        for cross in subject["personality_cross_analysis"]:
            parts.append(
                f'<tr><td><strong>{_text(cross["trait"])}</strong><br>'
                f'<span style="font-size:12px;color:#64748b;">{_text(cross["evidence_items"])}</span></td>'
                f'<td>{_text(cross["learning_behavior"])}</td>'
                f'<td>{_text(cross["strength_or_issue"])}</td></tr>'
            )
        parts.append(
            f'<tr><td><strong>综合关联</strong></td><td colspan="2">{_text(subject["overall_link"])}</td></tr></tbody></table>'
        )
    return "".join(parts)


def render_report_v3(
    profile: dict,
    assessment: dict,
    created_at: str,
    structured: dict,
    baseline_papers=None,
    *,
    for_pdf: bool = False,
) -> str:
    rows = diagnostic.subject_rows(profile, diagnostic.mapping(assessment.get("subject_ability")))
    habits, answers = diagnostic.habits_answers(assessment)
    radar_scores = diagnostic.radar_scores(answers, habits)
    cover_data = structured["module1_cover"]
    name = profile.get("name") or profile.get("student_name") or profile.get("id") or "学生"
    subjects = "、".join(row.get("label", "") for row in rows if row.get("label")) or "综合学科"
    head = (
        f'<div class="rp-head"><h1>学情诊断报告 · {_text(name)} · {_text(created_at[:10])}</h1>'
        f'<div class="sub">{_text(cover_data.get("display_subtitle") or "学情分析系统 · 完整 7 模块结构化诊断")}</div></div>'
    )
    target_summary = "、".join(
        f"{row.get('target_score')} / {row.get('max_score')}" if row.get("max_score") else str(row.get("target_score"))
        for row in rows
        if row.get("target_score") is not None
    ) or "按目标规划"
    baseline_summary = "、".join(
        f"{row.get('usual_score') if row.get('usual_score') is not None else row.get('recent_score')}分"
        + (f" · 班级{row.get('rank')}" if row.get("rank") else "")
        for row in rows
        if row.get("usual_score") is not None or row.get("recent_score") is not None
    ) or "综合自报"
    scope_label = "原卷 + 自报基线" if structured["module3_paper_summary"] else "自报基线 + 综合测评"
    cover = (
        f'<section id="module-1"><div class="cover-card"><div class="cover-top"><div>'
        f'<span class="persona-badge">{_text(cover_data["persona_tag"])}</span>'
        f'<h2 class="cover-title">{_text(cover_data["report_title"])}</h2>'
        f'<div class="cover-meta">{_text(name)}（{_text(profile.get("id"))}） | {_text(profile.get("grade"))} | {_text(profile.get("school"))} | 诊断科目：{_text(subjects)} | {_text(created_at[:10])}</div>'
        f'</div></div><div class="meta-grid">'
        f'<div class="meta-item"><div class="k">学生姓名 / 学号</div><div class="v">{_text(name)} · {_text(profile.get("id"))}</div></div>'
        f'<div class="meta-item"><div class="k">学校 / 年级</div><div class="v">{_text(profile.get("school"))} · {_text(profile.get("grade"))}</div></div>'
        f'<div class="meta-item"><div class="k">诊断科目</div><div class="v">{_text(subjects)}</div></div>'
        f'<div class="meta-item"><div class="k">目标冲刺分数</div><div class="v">{_text(target_summary)}</div></div>'
        f'<div class="meta-item"><div class="k">长期基线 / 排名</div><div class="v">{_text(baseline_summary)}</div></div>'
        f'<div class="meta-item"><div class="k">数据口径</div><div class="v">{_text(scope_label)}</div></div>'
        f'</div><div class="cover-desc"><strong>标签解读：</strong>{_text(cover_data["tag_interpretation"])}</div></div>'
        f'<div class="info-box ib-amber"><strong>数据与试卷口径说明：</strong>{_text(cover_data["data_scope_note"])}</div></section>'
    )
    overview = structured["module2_overview"]
    mod2 = '<section id="module-2">' + _module_title(2, "整体概览", "核心判断") + '<div class="two-col">'
    for item in overview["subject_diagnoses"]:
        mod2 += (
            f'<div class="ov-card warm"><h4>{_text(item["subject"])} · {_text(item["headline"])}</h4>'
            f'<p>{_text(item["detail"])}</p></div>'
        )
    mod2 += (
        f'<div class="ov-card red-top"><h4>{_text(overview["core_problem_title"])}</h4>'
        f'<p>{_text(overview["core_problem_summary"])}</p></div></div></section>'
    )
    mod3 = '<section id="module-3">' + _module3(structured["module3_paper_summary"]) + "</section>"
    mod4 = '<section id="module-4">' + _module4(structured, rows, radar_scores, baseline_papers or [], answers) + "</section>"
    deep = structured["module5_deep_analysis"]
    mod5 = '<section id="module-5">' + _module_title(5, "试卷深度分析", deep["section_subtitle"])
    for card in deep["weak_cards"]:
        mod5 += (
            f'<div class="weak-card"><div class="weak-head"><div class="weak-title">'
            f'{_text(card["index_label"])} {_text(card["title"])}</div>'
            f'<div>{_badge(card["freq_tag"], card["freq_tone"])} {(_badge(card["bias_tag"], card["bias_tone"]) if card["bias_tag"] else "")}</div></div>'
            f'<div class="weak-row"><strong>考查内容：</strong>{_text(card["tested_content"])}</div>'
            f'<div class="weak-row"><strong>学生问题：</strong>{_text(card["student_issue"])}</div>'
            f'<div class="weak-row"><strong>核心归因：</strong>{_text(card["core_attribution"])}</div></div>'
        )
    mod5 += f'<div class="info-box ib-blue"><strong>🔑 自评偏差分析：</strong>{_text(deep["bias_summary"])}</div></section>'
    cross = structured["module6_cross_validation"]
    mod6 = (
        '<section id="module-6">'
        + _module_title(6, "交叉验证与核心归因", "三维交叉")
        + '<table><thead><tr><th style="width:18%;">交叉维度</th><th>验证内容</th><th style="width:15%;">结论</th></tr></thead><tbody>'
    )
    for item in cross["cross_checks"]:
        mod6 += (
            f'<tr><td><strong>{_text(item["dimension"])}</strong></td>'
            f'<td>{_text(item["finding"])}</td>'
            f'<td>{_badge(item["status_tag"], item["tone"])}</td></tr>'
        )
    mod6 += (
        f'</tbody></table><div class="info-box ib-amber"><strong>偏差说明：</strong>{_text(cross["bias_note"])}</div>'
        f'<div class="info-box ib-orange"><strong>🔑 核心归因：{_text(cross["core_attribution_formula"])}</strong><br>'
        f'<strong>具体分析：</strong>{_text(cross["core_attribution_analysis"])}<br>'
        f'<strong>纠正路径：</strong>{_text(cross["correction_path"])}</div></section>'
    )
    plan = structured["module7_improvement_plan"]
    mod7 = (
        '<section id="module-7">'
        + _module_title(7, "个性化提升方案", plan["route_subtitle"])
        + '<h3 class="sec-title">7.1 水平判断与提分策略表</h3>'
        '<table><thead><tr><th>提分类型</th><th>时间线</th><th>主攻板块</th><th>当前得分率</th>'
        '<th>目标得分率</th><th>差距/难度</th><th>核心提分策略</th></tr></thead><tbody>'
    )
    for item in plan["strategies"]:
        mod7 += (
            f'<tr><td>{_badge(item["plan_type"], item["tone"])}</td>'
            f'<td>{_text(item["timeline"])}</td><td>{_text(item["focus_area"])}</td>'
            f'<td>{_text(item["current_rate"])}</td><td>{_text(item["target_rate"])}</td>'
            f'<td>{_text(item["gap_and_difficulty"])}</td><td>{_text(item["strategy"])}</td></tr>'
        )
    mod7 += '</tbody></table><h3 class="sec-title">7.2 课型推荐与组合逻辑（四象限匹配）</h3><div class="quad-grid">'
    for item in plan["quadrants"]:
        mod7 += (
            f'<div class="quad {"hit" if item["hit"] else ""}"><h4>📌 {_text(item["title"])}</h4>'
            f'<p><strong>{_text(item["subtitle"])}</strong> {_text(item["description"])}</p></div>'
        )
    mod7 += (
        f'</div><h3 class="sec-title">7.3 课程推荐</h3>'
        f'<div class="info-box ib-green"><strong>{_text(plan["course_combo_title"])}</strong><br>'
        f'{_text(plan["course_combo_detail"])}</div>'
        '<h3 class="sec-title">7.4 行为修正方案</h3><table><thead><tr>'
        '<th>待修正项</th><th>具体动作</th><th>频率</th><th>预期效果</th><th>三方分工</th></tr></thead><tbody>'
    )
    for item in plan["behavior_corrections"]:
        mod7 += (
            f'<tr><td><strong>{_text(item["item"])}</strong></td>'
            f'{_cell(item["action"])}{_cell(item["frequency"])}'
            f'{_cell(item["expected_effect"])}{_cell(item["three_party_split"])}</tr>'
        )
    mod7 += '</tbody></table><h3 class="sec-title">7.5 家长 · 学生 · 机构三方配合方案</h3><div class="tri-grid">'
    for title_, values in (
        ("👨‍👩‍👧 家长配合", plan["parent_actions"]),
        ("🧑‍🎓 学生执行", plan["student_actions"]),
        ("🏫 机构输出", plan["org_actions"]),
    ):
        mod7 += (
            f'<div class="tri-card"><h4>{_text(title_)}</h4><ul>'
            f'{"".join(f"<li>{_text(value)}</li>" for value in values)}</ul></div>'
        )
    mod7 += '</div><h3 class="sec-title">7.6 预期效果（按方案执行 3 个月）</h3><div class="info-box ib-purple">'
    for outcome in plan["expected_outcomes"]:
        mod7 += (
            f'<div style="margin-bottom:6px;"><strong>🔵 {_text(outcome["subject"])}：'
            f'{_text(outcome["score_shift"])}</strong>（{_text(outcome["path"])}）</div>'
        )
    mod7 += f'<div><strong>🏆 信心建立：</strong>{_text(plan["confidence_note"])}</div></div></section>'
    sections = '<hr class="mod-sep">'.join((cover, mod2, mod3, mod4, mod5, mod6, mod7))
    extra = ".rp-tools{display:none !important;}" if for_pdf else ""
    body = (
        '<div class="rp-tools"><button onclick="window.print()">存为 PDF / 打印</button></div>'
        f'<div class="doc">{head}{sections}'
        '<div class="doc-footer">本报告严格依据原版 7 模块诊断体系生成 · 仅供教学诊断与个性化提分规划使用</div></div>'
    )
    # Remove non-CSS comments/script assumptions; CSS comes verbatim from v3 template.
    style = _STYLE.replace("\r\n", "\n")
    return (
        f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f'<title>学情诊断报告 · {_text(name)}</title>'
        f'<style>{style}{extra}</style></head><body>{body}</body></html>'
    )
