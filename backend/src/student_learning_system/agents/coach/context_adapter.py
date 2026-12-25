"""Read-only student evidence adapter for the Jonny AI coach."""

import json
from collections import Counter

from student_learning_system.repositories import (
    domain_store as domain,
)
from student_learning_system.repositories import (
    parent_meeting_store,
)
from student_learning_system.repositories import (
    profile_phase_c_store as phase_c_store,
)
from student_learning_system.repositories import (
    teaching_plan_store as plans_store,
)
from student_learning_system.services.student_context_service import build_student_context

MAX_BRIEF_CHARS = 5000
MAX_LESSONS = 6
MAX_EXAMS = 3
MAX_FOLLOWUPS = 5
MAX_MEETINGS = 2
MAX_WEAK_TOP = 10
MAX_WRONG_TOP = 6

_STAGE_LABELS = {
    "consulting": "咨询中",
    "assessed": "已测评",
    "planned": "已出方案",
    "trial": "体验课中",
    "enrolled": "已成交",
    "studying": "在读中",
    "completed": "已结课",
    "lost": "已流失",
}


def _text(value) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False)


def _clip(value, limit: int = 240) -> str:
    text = " ".join(_text(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _ordered(items, date_keys=("occurred_at", "record_date", "exam_date", "meeting_date", "created_at")):
    return sorted(
        list(items or []),
        key=lambda item: tuple(str(item.get(key) or "") for key in date_keys),
        reverse=True,
    )


def _event_summary(event: dict) -> str:
    for key in ("summary", "text", "raw_note", "content", "note"):
        val = event.get(key)
        if val:
            return str(val)
    return ""


def _stage_label(stage: str | None) -> str:
    if not stage:
        return "待确认"
    return _STAGE_LABELS.get(stage, stage)


def _package_summary(packages: list[dict]) -> str:
    if not packages:
        return "暂无课包记录"
    total_all = 0.0
    used_all = 0.0
    remain_all = 0.0
    parts = []
    for pkg in packages:
        subjects = "、".join(pkg.get("subjects") or []) or "未分科"
        unit = pkg.get("unit") or "课时"
        total = pkg.get("total_lessons")
        used = pkg.get("used_lessons")
        candidates = (pkg.get("balance"), pkg.get("remaining_lessons"))
        bal = next(
            (value for value in candidates if isinstance(value, (int, float)) and not isinstance(value, bool)),
            None,
        )
        if bal is None and isinstance(total, (int, float)) and isinstance(used, (int, float)):
            bal = max(total - used, 0)
        if isinstance(total, (int, float)):
            total_all += total
        if isinstance(used, (int, float)):
            used_all += used
        if isinstance(bal, (int, float)):
            remain_all += bal
        parts.append(f"{subjects} 剩 {bal if bal is not None else '—'} {unit}")
    head = f"共 {len(packages)} 个课包"
    if total_all > 0:
        head += f"（总 {total_all:g} / 已用 {used_all:g} / 剩 {remain_all:g}）"
    return f"{head}：" + "；".join(parts[:4])


def _extract_paper_insights(item: dict) -> tuple[float | None, list[str], str]:
    rj = item.get("report_json") if isinstance(item.get("report_json"), dict) else {}
    aj = item.get("analysis_json") if isinstance(item.get("analysis_json"), dict) else {}
    difficulty = (rj.get("paper_kpi") or {}).get("difficulty") if isinstance(rj.get("paper_kpi"), dict) else None
    if difficulty is None and isinstance(aj.get("paper_meta"), dict):
        difficulty = aj["paper_meta"].get("difficulty")

    focus_names: list[str] = []
    for ef in rj.get("error_focus") or [] if isinstance(rj.get("error_focus"), list) else []:
        if isinstance(ef, dict):
            kp = str(ef.get("kp_name") or ef.get("title") or "").strip()
            if kp and kp not in focus_names:
                focus_names.append(kp.split("·")[-1].strip() if "·" in kp else kp)
    for fi in aj.get("focus_items") or [] if isinstance(aj.get("focus_items"), list) else []:
        if isinstance(fi, dict):
            kp = str(fi.get("kp_name") or fi.get("topic") or fi.get("title") or "").strip()
            if kp and kp not in focus_names:
                focus_names.append(kp.split("·")[-1].strip() if "·" in kp else kp)
    for wp in aj.get("weak_points") or [] if isinstance(aj.get("weak_points"), list) else []:
        label = str(wp).strip()
        if label and label not in focus_names:
            focus_names.append(label)

    overview = ""
    if isinstance(aj.get("overall_review"), str):
        overview = aj["overall_review"]
    elif isinstance(aj.get("overall_review"), dict):
        overview = str(aj["overall_review"].get("summary") or aj["overall_review"].get("headline") or "")
    elif isinstance(rj.get("paper_evaluation"), dict):
        overview = str(rj["paper_evaluation"].get("summary") or rj["paper_evaluation"].get("comment") or "")
    elif item.get("summary_excerpt"):
        overview = str(item["summary_excerpt"])

    return difficulty, focus_names[:4], overview


def _exam_line(item: dict) -> str:
    title = item.get("exam_title") or item.get("title") or ""
    date_part = str(item.get("exam_date") or item.get("created_at") or "")[:10]
    subject = item.get("subject") or ""
    score = item.get("score")
    if score is None and isinstance(item.get("got_score"), (int, float)):
        score = item.get("got_score")
    full = item.get("full_score") or item.get("total_score")
    score_txt = f"{score:g}/{full:g}" if isinstance(score, (int, float)) and isinstance(full, (int, float)) else (
        f"{score}/{full}" if score is not None and full else (str(score) if score is not None else "未录分")
    )
    difficulty, focus_names, overview = _extract_paper_insights(item)
    status_label = "已归档" if item.get("status") == "confirmed" else ("草稿" if item.get("status") == "draft" else "")
    bits = [b for b in (date_part, subject, title or ("试卷分析" if item.get("report_json") or item.get("analysis_json") else "考试"), score_txt, status_label) if b]
    line = " ".join(bits)
    if isinstance(difficulty, (int, float)):
        line += f"（难度 {difficulty:.1f}）"
    if focus_names:
        line += "｜重点失分：" + "、".join(focus_names)
    elif overview:
        line += "｜" + _clip(overview, 110)
    return _clip(line, 260)


def _meeting_line(item: dict) -> str:
    date_part = str(item.get("meeting_date") or item.get("created_at") or "")[:10]
    subject = item.get("subject") or ""
    parts: list[str] = [p for p in (date_part, subject) if p]

    # New structured ParentMeetingReport
    pr = item.get("parent_report") if isinstance(item.get("parent_report"), dict) else None
    tb = item.get("teacher_brief") if isinstance(item.get("teacher_brief"), dict) else None
    if pr is not None:
        if item.get("parent_sentiment"):
            parts.append(f"家长态度：{item['parent_sentiment']}")
        if pr.get("stage_summary"):
            parts.append("总评：" + _clip(pr["stage_summary"], 90))
        if pr.get("challenge"):
            parts.append("卡点：" + _clip(pr["challenge"], 110))
        if pr.get("progress"):
            parts.append("进展：" + _clip(pr["progress"], 80))
        if tb and tb.get("strategy_title"):
            parts.append("控场策略：" + _clip(tb["strategy_title"], 60))
        if item.get("parent_feedback"):
            parts.append("会后反馈：" + _clip(item["parent_feedback"], 80))
        return "｜".join(parts) or "已记录家长会报告"

    # Legacy MeetingRecord
    if item.get("transcript"):
        parts.append(_clip(item["transcript"], 140))
    elif isinstance(item.get("briefing"), dict):
        brief = item["briefing"]
        summary = brief.get("summary") or brief.get("headline") or ""
        if not summary and isinstance(brief.get("key_points"), list):
            summary = "；".join(str(x) for x in brief["key_points"][:3])
        if summary:
            parts.append("要点：" + _clip(summary, 140))
    elif item.get("briefing"):
        parts.append(_clip(item["briefing"], 140))
    return "｜".join(parts) or "已记录家长会"


def _collect_weak_and_wrong(events: list[dict], all_exams: list[dict], baseline_reports: list[dict]):
    weak_counts: Counter[str] = Counter()
    wrong_counts: Counter[str] = Counter()

    for event in events:
        tags = event.get("structured_tags")
        if isinstance(tags, dict):
            for key in ("stuck_points", "weak_points", "next_focus"):
                vals = tags.get(key)
                if isinstance(vals, list):
                    for val in vals:
                        if val:
                            weak_counts[str(val).strip()] += 1
        elif isinstance(tags, list):
            for tag in tags:
                label = tag.get("label") if isinstance(tag, dict) else str(tag)
                if label:
                    weak_counts[label.strip()] += 1
        for item in event.get("knowledge_points") or [] if isinstance(event.get("knowledge_points"), list) else []:
            if isinstance(item, dict) and item.get("teacher_judgment") == "weak":
                label = item.get("kp_name") or item.get("kp_code") or ""
                if label:
                    weak_counts[str(label).strip()] += 1
        for item in event.get("wrong_questions") or [] if isinstance(event.get("wrong_questions"), list) else []:
            label = item.get("knowledge_point") if isinstance(item, dict) else str(item)
            if label:
                wrong_counts[str(label).strip()] += 1

    for paper in all_exams:
        rj = paper.get("report_json") if isinstance(paper.get("report_json"), dict) else {}
        aj = paper.get("analysis_json") if isinstance(paper.get("analysis_json"), dict) else {}
        for ef in rj.get("error_focus") or [] if isinstance(rj.get("error_focus"), list) else []:
            if isinstance(ef, dict):
                kp = str(ef.get("kp_name") or "").strip()
                if kp:
                    short = kp.split("·")[-1].strip() if "·" in kp else kp
                    wrong_counts[short] += 1
        kd = rj.get("knowledge_distribution")
        kd_items = kd.get("items") or kd.get("rows") or [] if isinstance(kd, dict) else (kd if isinstance(kd, list) else [])
        for row in kd_items:
            if isinstance(row, dict) and (row.get("lost_score") or 0) > 0:
                kp = str(row.get("kp_name") or row.get("name") or row.get("topic") or "").strip()
                if kp:
                    wrong_counts[kp.split("·")[-1].strip() if "·" in kp else kp] += 1
        for wp in aj.get("weak_points") or [] if isinstance(aj.get("weak_points"), list) else []:
            if wp:
                label = str(wp).strip()
                weak_counts[label.split("·")[-1].strip() if "·" in label else label] += 1
        for fi in aj.get("focus_items") or [] if isinstance(aj.get("focus_items"), list) else []:
            if isinstance(fi, dict):
                kp = str(fi.get("kp_name") or fi.get("topic") or "").strip()
                if kp:
                    weak_counts[kp.split("·")[-1].strip() if "·" in kp else kp] += 1

    for rep in baseline_reports:
        rj = rep.get("report_json") if isinstance(rep.get("report_json"), dict) else {}
        m5 = rj.get("module5_deep_analysis") if isinstance(rj.get("module5_deep_analysis"), dict) else {}
        for card in m5.get("weak_cards") or m5.get("cards") or [] if isinstance(m5, dict) else []:
            if isinstance(card, dict):
                kp = str(card.get("title") or card.get("topic") or card.get("kp_name") or "").strip()
                if kp:
                    weak_counts[kp] += 1

    return weak_counts, wrong_counts


def _plan_summary(connection, student_id: str, context: dict) -> tuple[str, int]:
    raw_plans = None
    try:
        raw_plans = plans_store.list_plans(connection, student_id)
    except Exception:
        raw_plans = None

    versions = raw_plans.get("versions") if isinstance(raw_plans, dict) else (raw_plans if isinstance(raw_plans, list) else [])
    active_versions = [
        v for v in (versions or [])
        if isinstance(v, dict) and v.get("is_active") and v.get("plan_status") != "terminated"
    ]
    if active_versions:
        lines: list[str] = []
        for v in _ordered(active_versions, ("created_at",))[:4]:
            pl = v.get("plan") if isinstance(v.get("plan"), dict) else {}
            subj = pl.get("subject") or "未分科"
            title = pl.get("title") or "教学计划"
            status_lbl = {"active": "进行中", "completed": "已结课"}.get(v.get("plan_status") or "", v.get("plan_status") or "")
            items = pl.get("items") if isinstance(pl.get("items"), list) else []
            done = [str(i.get("topic") or "").strip() for i in items if isinstance(i, dict) and i.get("status") == "completed"]
            in_prog = [str(i.get("topic") or "").strip() for i in items if isinstance(i, dict) and i.get("status") == "in_progress"]
            pending = [str(i.get("topic") or "").strip() for i in items if isinstance(i, dict) and i.get("status") in (None, "", "pending")]
            parts = [f"- [{subj}] {title}（v{v.get('version', 1)} · {status_lbl} · 已完成 {len(done)}/{len(items)} 讲）"]
            if done:
                parts.append(f"  已完成：{'、'.join(done[-4:])}")
            if in_prog:
                parts.append(f"  进行中：{'、'.join(in_prog[:3])}")
            if pending:
                parts.append(f"  待推进：{'、'.join(pending[:3])}")
            lines.append("\n".join(parts))
        return "\n".join(lines), len(active_versions)

    current_plan = (context.get("plans") or {}).get("current_plan")
    if isinstance(current_plan, dict):
        return (
            _clip(
                f"{current_plan.get('title') or '已确认教学计划'}（{current_plan.get('subject') or ''}）"
                f"：{current_plan.get('goal') or current_plan.get('summary') or ''}",
                300,
            ),
            len((context.get("plans") or {}).get("pre_exam_plans") or []) + 1,
        )
    return "暂未录入教学计划", 0


def build_student_brief(connection, student_id: str) -> dict | None:
    """Aggregate read-only student context with strict token-budget caps."""
    context = build_student_context(connection, student_id, include_events=True)
    if context is None:
        return None
    profile = context["student"]
    events = domain.events(connection, student_id, include_demo=False) or []
    legacy_meetings = domain.meetings(connection, student_id) or []
    meeting_reports = parent_meeting_store.reports(connection, student_id) or []
    packages = domain.student_packages(connection, student_id) or []
    renewal_recs = phase_c_store.records(connection, student_id) or []

    # Read diagnostic reports directly so baseline reports are never missed.
    all_diag = domain.diagnostic_reports(connection, student_id) or []
    baseline_reports = [rep for rep in all_diag if rep.get("is_baseline")]

    baseline_papers = context["exams"].get("baseline_papers") or []
    ongoing_papers = context["exams"].get("ongoing_papers") or []
    unclassified_papers = context["exams"].get("unclassified_papers") or []
    all_exams = [*ongoing_papers, *unclassified_papers, *baseline_papers]

    lessons = [ev for ev in events if ev.get("kind") in {"feedback", "trial", "lesson_summary"}]
    followups = [
        *[ev for ev in events if ev.get("kind") in {"followup", "renewal", "phone", "meeting"}],
        *[
            {
                "kind": "renewal",
                "occurred_at": rec.get("record_date") or rec.get("created_at") or "",
                "summary": f"续课跟进（{rec.get('stage') or '—'} / {rec.get('outcome') or '—'}）：{rec.get('note') or ''}",
            }
            for rec in renewal_recs
        ],
    ]
    # Put structured parent_meeting_reports first when same day.
    all_meetings = [*meeting_reports, *legacy_meetings]

    recent_lessons = list(reversed(_ordered(lessons)[:MAX_LESSONS]))
    recent_ongoing_exams = _ordered([*ongoing_papers, *unclassified_papers])[:MAX_EXAMS]
    recent_baseline_papers = _ordered(baseline_papers)[:MAX_EXAMS]
    recent_followups = list(reversed(_ordered(followups)[:MAX_FOLLOWUPS]))
    recent_meetings = _ordered(all_meetings)[:MAX_MEETINGS]

    weak_counts, wrong_counts = _collect_weak_and_wrong(events, all_exams, baseline_reports)
    plan_text, plan_count = _plan_summary(connection, student_id, context)

    baseline_text = "暂无入学诊断报告"
    if baseline_reports:
        latest_b = _ordered(baseline_reports)[0]
        color = latest_b.get("personality_color") or ""
        subj = "、".join(latest_b.get("subject_labels") or [])
        excerpt = _clip(latest_b.get("summary_excerpt") or "", 300)
        baseline_text = f"基线报告（{str(latest_b.get('created_at') or '')[:10]}" + (f" · {subj}" if subj else "") + "）"
        if color:
            baseline_text += f"｜性格底色：{color}"
        if excerpt:
            baseline_text += f"｜{excerpt}"

    lesson_lines = [
        f"- {str(ev.get('occurred_at') or '')[:10]} "
        + (f"[{ev['subject']}]" if ev.get("subject") else "")
        + f"[{ev.get('kind')}] {_clip(_event_summary(ev), 200)}"
        for ev in recent_lessons
    ]
    ongoing_lines = [f"- {_exam_line(item)}" for item in recent_ongoing_exams]
    baseline_paper_lines = [f"- {_exam_line(item)}" for item in recent_baseline_papers]
    followup_lines = [
        f"- {str(ev.get('occurred_at') or '')[:10]} [{ev.get('kind')}] {_clip(_event_summary(ev), 200)}"
        for ev in recent_followups
    ]
    meeting_lines = [f"- {_meeting_line(item)}" for item in recent_meetings]

    weak_text = "、".join(f"{k}×{v}" if v > 1 else k for k, v in weak_counts.most_common(MAX_WEAK_TOP)) or "暂无"
    wrong_text = "、".join(f"{k}×{v}" for k, v in wrong_counts.most_common(MAX_WRONG_TOP)) or "暂无"

    sections = [
        (
            f"姓名：{profile.get('name') or '未命名'}（{profile.get('id') or student_id}）"
            f"　年级：{profile.get('grade') or '暂未录入'}"
            f"　学校：{profile.get('school') or '暂未录入'}"
            f"　校区：{profile.get('campus') or '暂未录入'}"
        ),
        (
            f"当前阶段：{_stage_label(profile.get('stage'))}"
            f"　在学/关注科目：{'、'.join(profile.get('subjects') or []) or '暂未录入'}"
            f"　教材：{profile.get('textbook') or '暂未录入'}"
        ),
        f"家长原话核心诉求：{profile.get('core_needs') or '暂未录入'}",
        f"课包与课时：{_package_summary(packages)}",
        f"当前教学计划：{plan_text}",
        f"入学基线诊断（与入读后考试严格区分）：{baseline_text}",
        f"入学基线试卷（最多{MAX_EXAMS}份）：\n" + ("\n".join(baseline_paper_lines) or "暂无"),
        f"入读后最近考试/试卷分析（最多{MAX_EXAMS}次）：\n" + ("\n".join(ongoing_lines) or "暂无"),
        f"最近课堂总结/体验课（最多{MAX_LESSONS}条，共{len(lessons)}条）：\n" + ("\n".join(lesson_lines) or "暂无"),
        f"最近谈单/续课跟进记录（最多{MAX_FOLLOWUPS}条，共{len(followups)}条）：\n" + ("\n".join(followup_lines) or "暂无"),
        f"最近家长会记录（最多{MAX_MEETINGS}次，共{len(all_meetings)}次）：\n" + ("\n".join(meeting_lines) or "暂无"),
        f"高频薄弱知识点（Top {MAX_WEAK_TOP}）：{weak_text}",
        f"高频错题考点（Top {MAX_WRONG_TOP}）：{wrong_text}",
    ]
    full = "\n".join(sections)
    truncated = len(full) > MAX_BRIEF_CHARS
    if truncated:
        full = full[: MAX_BRIEF_CHARS - 20].rstrip() + "\n…（上下文超出上限，已按优先级截断）"

    situation_bits = []
    if profile.get("core_needs"):
        situation_bits.append(f"核心诉求：{_clip(profile.get('core_needs'), 160)}")
    if baseline_reports:
        situation_bits.append(f"入学诊断：{_clip(baseline_reports[0].get('summary_excerpt') or '', 120)}")
    if recent_ongoing_exams:
        situation_bits.append(f"最近考试：{_exam_line(recent_ongoing_exams[0])}")
    elif recent_baseline_papers:
        situation_bits.append(f"入学试卷：{_exam_line(recent_baseline_papers[0])}")

    suggested_case = {
        "cs_stuName": profile.get("name") or "",
        "cs_grade": profile.get("grade") or "",
        "cs_role": "",
        "cs_parName": profile.get("guardian_name") or "",
        "cs_parJob": "",
        "cs_budget": "",
        "cs_situation": "；".join(situation_bits)[:400],
        "cs_concern": _clip(profile.get("core_needs"), 220),
        "cs_extra": "档案未记录家长职业与预算态度，开练前请按实际情况补充或保持留空。",
    }
    counts = {
        "lessons": len(lessons),
        "exams": len(all_exams),
        "baseline_papers": len(baseline_papers),
        "ongoing_papers": len(ongoing_papers) + len(unclassified_papers),
        "followups": len(followups),
        "parent_meetings": len(all_meetings),
        "packages": len(packages),
        "plans": plan_count,
        "baseline_reports": len(baseline_reports),
    }
    return {
        "student": {
            "id": profile.get("id") or student_id,
            "name": profile.get("name") or "",
            "grade": profile.get("grade") or "",
            "school": profile.get("school") or "",
            "campus": profile.get("campus") or "",
            "stage": profile.get("stage") or "",
            "stage_label": _stage_label(profile.get("stage")),
            "subjects": profile.get("subjects") or [],
            "core_needs": profile.get("core_needs") or "",
        },
        "counts": counts,
        "truncated": truncated,
        "truncated_note": f"档案上下文超过 {MAX_BRIEF_CHARS} 字上限，已按时间倒序与优先级裁剪。" if truncated else "",
        "brief_text": full,
        "suggested_case": suggested_case,
    }
