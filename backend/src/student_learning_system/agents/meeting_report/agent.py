"""Evidence-filtered parent reports with an isolated teacher-only briefing."""

import json
import re
from datetime import date, timedelta

from student_learning_system.agents.meeting_report.schemas import (
    AssessmentOption,
    ExamOption,
    GenerateInput,
    GenerateResult,
    Objection,
    ParentMeetingOptions,
    ParentMeetingRecord,
    ParentMessage,
    ParentReport,
    ParentSentimentValue,
    PlanOption,
    ProgressEvidence,
    RoadmapNode,
    SaveMinutesInput,
    SelectedMaterialSummary,
    SourceCount,
    SourceSummary,
    SummaryOption,
    TalkStep,
    TeacherBrief,
    TopicMastery,
    Translation,
    WechatDraft,
    WechatDraftInput,
)
from student_learning_system.agents.teaching_plan import schemas as plan_schemas
from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.integrations import llm_gateway
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import (
    parent_meeting_store,
    profile_phase_c_store,
    teaching_plan_store,
)
from student_learning_system.services.diagnostic_service import normalize_subject_name

__all__ = [
    "AssessmentOption",
    "ExamOption",
    "GenerateInput",
    "GenerateResult",
    "Objection",
    "ParentMeetingOptions",
    "ParentMeetingRecord",
    "ParentMessage",
    "ParentReport",
    "ParentSentimentValue",
    "PlanOption",
    "ProgressEvidence",
    "RoadmapNode",
    "SaveMinutesInput",
    "SelectedMaterialSummary",
    "SourceCount",
    "SourceSummary",
    "SummaryOption",
    "TalkStep",
    "TeacherBrief",
    "TopicMastery",
    "Translation",
    "WechatDraft",
    "WechatDraftInput",
]

ALL_SUBJECTS = "全科"
GOALS = {
    "routine_care": "日常维系 / 稳口碑",
    "post_exam_recovery": "考后止损 / 聚焦下一步",
    "renewal_prep": "续费铺垫 / 阶段规划",
}
PARENT_PRIVATE_TERMS = (
    "剩余课时不足", "建议续费", "建议续课", "建议续报", "催费", "退费", "课包剩余",
    "剩余课时", "剩余", "还剩", "课时余额", "可上课时", "续费", "续课", "续报",
    "销售判断", "转化率", "内部备注", "推班", "成交", "缴费", "费用", "买课", "催单", "流失", "半山腰",
)
PARENT_PUBLIC_FORBIDDEN_TERMS = (
    "续费", "续报", "买课", "课包", "剩余课时", "催单",
    "学员流失", "学生流失", "客户流失", "生源流失", "流失风险", "流失率", "流失预警",
    "退费", "销售", "内部备注", "半山腰",
)


def _normal_subject(value, profile):
    if value == ALL_SUBJECTS:
        return ALL_SUBJECTS
    subject = normalize_subject_name(value, profile.get("subjects") or [])
    enrolled = {
        normalize_subject_name(item, profile.get("subjects") or [])
        for item in profile.get("subjects") or []
    }
    if subject not in enrolled:
        raise ValueError("请选择该学生档案中的科目，或选择全科")
    return subject


def _matches_subject(value, subject, profile):
    return subject == ALL_SUBJECTS or normalize_subject_name(value or "", profile.get("subjects") or []) == subject


def _scoped_text(value, subject, subjects):
    text = str(value or "").strip()
    if not text or subject == ALL_SUBJECTS or len(subjects) <= 1:
        return text
    other_subjects = [
        normalize_subject_name(item, subjects)
        for item in subjects
        if normalize_subject_name(item, subjects) != subject
    ]
    relevant = []
    for segment in re.split(r"[\r\n；;。]+", text):
        segment = segment.strip()
        labelled = re.search(rf"{re.escape(subject)}\s*(?:[：:、])", segment)
        if labelled and not any(other in segment for other in other_subjects):
            relevant.append(segment)
    return "；".join(relevant)


def _scoped_parent_goals(value, subject, subjects):
    if subject == ALL_SUBJECTS or len(subjects) <= 1:
        return value
    if isinstance(value, str):
        parsed = None
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            return _scoped_parent_goals(parsed, subject, subjects)
    if isinstance(value, dict):
        scoped = {}
        for key, item in value.items():
            if normalize_subject_name(str(key), subjects) == subject:
                scoped[key] = item
            elif isinstance(item, (dict, list)):
                child = _scoped_parent_goals(item, subject, subjects)
                if child:
                    scoped[key] = child
            elif text := _scoped_text(item, subject, subjects):
                scoped[key] = text
        return scoped
    if isinstance(value, list):
        return [item for item in (_scoped_parent_goals(item, subject, subjects) for item in value) if item]
    return _scoped_text(value, subject, subjects)


def active_plans(session, student_id, profile, subject):
    history = teaching_plan_store.list_plans(session, student_id)
    legacy_versions = []
    for legacy in domain.plans(session, student_id):
        if legacy.get("status") != "confirmed":
            continue
        legacy_versions.append({
            "id": legacy["id"],
            "plan_id": legacy["id"],
            "version": legacy["version"],
            "is_active": True,
            "plan_status": "active",
            "legacy": True,
            "plan": {
                "title": legacy["title"],
                "subject": legacy["subject"],
                "summary_blocks": None,
                "items": [
                    {
                        "topic": stage["name"],
                        "planned_sessions": stage["planned_lessons"],
                        "status": "pending",
                    }
                    for stage in legacy.get("stages", [])
                ],
            },
            "legacy_adjustment": legacy.get("adjustment_reason", ""),
        })
    history["versions"].extend(legacy_versions)
    active = [
        row
        for row in history["versions"]
        if row["is_active"]
        and row["plan_status"] == "active"
        and _matches_subject(row["plan"].get("subject"), subject, profile)
    ]
    return history, active


def _subject_labels(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = [value]
    if isinstance(value, dict):
        return [str(label) for label in value]
    return [str(label) for label in value] if isinstance(value, list) else []


def _assessment_subject(report, subject, profile):
    if subject == ALL_SUBJECTS:
        return True
    labels = _subject_labels(report.get("subject_labels"))
    return not labels or any(_matches_subject(label, subject, profile) for label in labels)


def _plan_options(session, student_id, profile, subject):
    history = teaching_plan_store.list_plans(session, student_id)
    latest_by_group = {}
    for row in history["versions"]:
        latest_by_group.setdefault(row["plan_id"], row)
    rows = list(latest_by_group.values())
    for legacy in domain.plans(session, student_id):
        if legacy.get("status") != "confirmed":
            continue
        rows.append({
            "id": legacy["id"],
            "plan_id": legacy["id"],
            "version": legacy["version"],
            "is_active": True,
            "plan_status": "active",
            "legacy": True,
            "created_at": legacy.get("created_at", ""),
            "plan": {
                "title": legacy["title"],
                "subject": legacy["subject"],
                "items": [
                    {"topic": stage["name"], "planned_sessions": stage["planned_lessons"], "status": "pending"}
                    for stage in legacy.get("stages", [])
                ],
            },
        })
    adjustments_by_group = {}
    for adjustment in history["adjustments"]:
        group_id = adjustment["plan_group_id"]
        adjustments_by_group.setdefault(group_id, adjustment)
    result = []
    for row in rows:
        plan = row["plan"]
        plan_subject = plan.get("subject") or ""
        if not _matches_subject(plan_subject, subject, profile):
            continue
        items = plan.get("items") or []
        adjustment = adjustments_by_group.get(row["plan_id"], {})
        updated_at = max(row.get("created_at", ""), adjustment.get("adjusted_at", ""))
        result.append({
            "id": row["plan_id"],
            "title": plan.get("title") or "未命名教学计划",
            "subject": plan_subject,
            "status": row.get("plan_status", "active"),
            "completed_sessions": sum(
                item.get("planned_sessions", 0) for item in items if item.get("status") == "completed"
            ),
            "total_sessions": sum(item.get("planned_sessions", 0) for item in items),
            "updated_at": updated_at,
            "adjustment_summary": adjustment.get("diff_summary") or adjustment.get("reason") or "",
            "plan_row": row,
        })
    return result, history


def _exam_options(session, student_id, profile, subject):
    exams_by_id = {row["id"]: row for row in domain.exams(session)}
    result = {}
    for row in domain.scored_exams(session, student_id, prefer_submission=True):
        if not _matches_subject(row.get("subject"), subject, profile):
            continue
        result[row["exam_id"]] = {
            "id": row["exam_id"],
            "date": str(row.get("exam_date") or "")[:10],
            "title": row.get("title") or "考试记录",
            "subject": row.get("subject") or "",
            "score": row.get("score"),
            "full_score": row.get("full_score"),
        }
    for paper in domain.exam_papers(session, student_id):
        if not paper.get("parent_report_approved") or not _matches_subject(paper.get("subject"), subject, profile):
            continue
        exam = exams_by_id.get(paper.get("exam_id")) or {}
        key = paper.get("exam_id")
        if not key:
            continue
        row = result.setdefault(key, {
            "id": key,
            "date": str(exam.get("exam_date") or "")[:10],
            "title": exam.get("title") or paper.get("source_name") or "试卷记录",
            "subject": paper.get("subject") or "",
            "score": paper.get("score"),
            "full_score": paper.get("full_score"),
        })
        if row.get("score") is None:
            row["score"] = paper.get("score")
            row["full_score"] = paper.get("full_score")
    for paper in domain.paper_analysis_reports(session, student_id):
        if paper.get("status") != "confirmed" or not _matches_subject(paper.get("subject"), subject, profile):
            continue
        exam_id = paper.get("exam_id")
        if exam_id:
            exam = exams_by_id.get(exam_id) or {}
            row = result.setdefault(exam_id, {
                "id": exam_id,
                "date": str(exam.get("exam_date") or paper.get("created_at") or "")[:10],
                "title": exam.get("title") or paper.get("source_name") or "试卷分析",
                "subject": paper.get("subject") or "",
                "score": paper.get("got_score", paper.get("score")),
                "full_score": paper.get("total_score", paper.get("full_score")),
            })
            if row.get("score") is None:
                row["score"] = paper.get("got_score", paper.get("score"))
                row["full_score"] = paper.get("total_score", paper.get("full_score"))
        else:
            result[paper["id"]] = {
                "id": paper["id"],
                "date": str(paper.get("created_at") or "")[:10],
                "title": paper.get("source_name") or "试卷分析",
                "subject": paper.get("subject") or "",
                "score": paper.get("got_score", paper.get("score")),
                "full_score": paper.get("total_score", paper.get("full_score")),
            }
    for alignment in domain.exam_alignments(session, student_id):
        exam_id = alignment.get("exam_id")
        if not exam_id or not alignment.get("verified_ok") or not _matches_subject(alignment.get("subject"), subject, profile):
            continue
        exam = exams_by_id.get(exam_id) or {}
        summary = (alignment.get("result_json") or {}).get("score_summary") or {}
        row = result.setdefault(exam_id, {
            "id": exam_id,
            "date": str(alignment.get("exam_date") or exam.get("exam_date") or "")[:10],
            "title": exam.get("title") or "考试与试卷分析",
            "subject": alignment.get("subject") or "",
            "score": summary.get("got_score"),
            "full_score": summary.get("total_score"),
        })
        if row.get("score") is None:
            row["score"] = summary.get("got_score")
            row["full_score"] = summary.get("total_score")
    return sorted(result.values(), key=lambda row: (row.get("date", ""), row["id"]), reverse=True)


def _lesson_options(session, student_id, profile, subject):
    result = []
    for event in domain.events(session, student_id, include_demo=False):
        if not (event.get("lesson_extract") or event.get("lesson_id") or event.get("topic")):
            continue
        if event.get("status") not in (None, "confirmed") or not _matches_subject(_event_subject(event), subject, profile):
            continue
        lesson = _lesson_view(event)
        result.append({
            "id": event.get("source_id") or event.get("lesson_id"),
            "date": str(event.get("occurred_at") or lesson["date"] or "")[:10],
            "topic": lesson["topic"] or "课堂总结",
            "summary": lesson["summary"] or lesson["topic"] or "",
            "subject": _event_subject(event),
        })
    return sorted(result, key=lambda row: (row["date"], row["id"]), reverse=True)


def options(session, student_id, profile, requested_subject=None):
    subject = _normal_subject(requested_subject, profile) if requested_subject else ALL_SUBJECTS
    previous_reports = [
        row for row in parent_meeting_store.reports(session, student_id)
        if _matches_subject(row.get("subject") or ALL_SUBJECTS, subject, profile)
    ]
    last_meeting = previous_reports[0] if previous_reports else None
    cutoff = last_meeting.get("created_at", "") if last_meeting else ""
    cutoff_date = str(last_meeting.get("meeting_date") or cutoff[:10]) if last_meeting else ""

    assessments = []
    for row in domain.diagnostic_reports(session, student_id):
        if not row.get("is_baseline") or not _assessment_subject(row, subject, profile):
            continue
        created_at = row.get("created_at") or ""
        is_new = bool(cutoff and created_at > cutoff)
        assessments.append({
            "id": row["id"],
            "date": created_at[:10],
            "summary": row.get("summary_excerpt") or "已归档入学测评报告",
            "subject": ", ".join(_subject_labels(row.get("subject_labels"))) or None,
            "selected_by_default": not cutoff or is_new,
            "added_since_last_meeting": is_new,
        })

    plan_rows, _ = _plan_options(session, student_id, profile, subject)
    plans = []
    for row in plan_rows:
        updated_at = row.get("updated_at", "")
        is_new = bool(cutoff and updated_at > cutoff)
        selected = not cutoff or row["status"] == "active" or is_new
        plans.append({key: row[key] for key in (
            "id", "title", "subject", "status", "completed_sessions", "total_sessions", "updated_at"
        )} | {"adjustment_summary": row["adjustment_summary"], "selected_by_default": selected, "added_since_last_meeting": is_new})

    summaries = []
    for row in _lesson_options(session, student_id, profile, subject):
        is_new = bool(cutoff_date and row["date"] > cutoff_date)
        summaries.append(row | {"selected_by_default": not cutoff or is_new, "added_since_last_meeting": is_new})

    exam_rows = _exam_options(session, student_id, profile, subject)
    exams = []
    for row in exam_rows:
        is_new = bool(cutoff_date and row["date"] > cutoff_date)
        exams.append(row | {"selected_by_default": not cutoff or is_new, "added_since_last_meeting": is_new})

    active = [
        row for row in plan_rows
        if row["status"] == "active"
    ]
    return ParentMeetingOptions(
        subjects=[*profile.get("subjects", []), ALL_SUBJECTS],
        plans=[
            {"id": row["id"], "subject": row["subject"], "title": row["title"], "version": row["plan_row"].get("version", 1)}
            for row in active
        ],
        today=date.fromisoformat(domain.DEMO_DAY),
        assessments=assessments,
        selectable_plans=plans,
        summaries=summaries,
        exams=exams,
        last_meeting_at=cutoff or None,
    )


def _period(request, today, meetings, subject, profile):
    end = min(request.date_to or today, today)
    if request.date_range == "custom":
        start = request.date_from
    elif request.date_range == "since_last_meeting":
        previous_dates = [
            date.fromisoformat(row["meeting_date"])
            for row in meetings
            if row.get("meeting_date") and row["meeting_date"] <= end.isoformat()
            and _matches_subject(row.get("subject") or ALL_SUBJECTS, subject, profile)
        ]
        start = min(end, max(previous_dates) + timedelta(days=1)) if previous_dates else end - timedelta(days=29)
    elif request.date_range == "all":
        start = date.min
    else:
        start = request.date_from or end - timedelta(days=29)
    if start is None or start > end:
        raise ValueError("统计周期无效")
    return start, end


def _date_for_event(event):
    try:
        return date.fromisoformat(str(event.get("occurred_at", ""))[:10])
    except ValueError:
        return None


def _event_subject(event):
    return event.get("subject") or (event.get("lesson_extract") or {}).get("meta", {}).get("extracted_subject") or ""


def _lesson_view(event):
    """Prefer reviewed AI structure and only retain parent-safe lesson details."""
    extract = event.get("lesson_extract") or {}
    meta = extract.get("meta") or {}
    mastery = extract.get("knowledge_mastery") or {}
    signals = extract.get("learning_signals") or {}
    card = extract.get("parent_card") or {}
    strong = [item.get("point") for item in mastery.get("mastered_or_improved", []) if item.get("point")]
    strong += [item.get("point") for item in mastery.get("understood_basic", []) if item.get("point")]
    gaps = [item.get("point") for item in mastery.get("weak_or_unstable", []) if item.get("point")]
    return {
        "date": (meta.get("extracted_date") or str(event.get("occurred_at", ""))[:10]),
        "topic": meta.get("topic_label") or event.get("topic") or event.get("summary") or "",
        "summary": extract.get("one_line_summary") or card.get("headline") or event.get("summary") or "",
        "highlights": list(dict.fromkeys(str(item) for item in [*strong, *(card.get("student_highlights") or [])] if item)),
        "gaps": list(dict.fromkeys(str(item) for item in gaps)),
        "habits": list(dict.fromkeys(
            str(item) for item in [
                *(signals.get("habit_risks") or []),
                *(signals.get("prerequisite_notes") or []),
            ] if item
        )),
        "attendance": event.get("attendance") or "unknown",
        "duration_hours": meta.get("duration_hours"),
    }


def _in_period(value, start, end):
    return bool(value and start <= value <= end)


def _previous_actions(meetings, subject, profile):
    previous = next(
        (
            row for row in meetings
            if _matches_subject(row.get("subject") or ALL_SUBJECTS, subject, profile)
        ),
        None,
    )
    if previous is None:
        return [], 0
    if previous.get("agreed_actions"):
        return [previous["agreed_actions"]], 1
    data = previous.get("extracted") or {}
    if not data:
        return [], 1
    actions = [item.get("content", "") for item in data.get("commitments", []) if item.get("content")]
    return actions[:5], 1


def _paper_gaps(exam_papers, subject, profile):
    gaps = []
    for paper in exam_papers:
        if not paper.get("parent_report_approved") or not _matches_subject(paper.get("subject"), subject, profile):
            continue
        for question in paper.get("questions", []):
            if question.get("status") == "已标错" and question.get("kp_name"):
                gaps.append(str(question["kp_name"]))
    return list(dict.fromkeys(gaps))[:8]


def build_evidence(session, profile, request, today):
    subject = _normal_subject(request.subject, profile)
    selected_assessment_ids = set(request.selected_assessment_ids)
    selected_plan_ids = set(request.selected_plan_ids)
    selected_summary_ids = set(request.selected_summary_ids)
    selected_exam_ids = set(request.selected_exam_ids)
    selected_material_options = options(session, profile["id"], profile, subject)
    material_sets = (
        (selected_assessment_ids, {row.id for row in selected_material_options.assessments}),
        (selected_plan_ids, {row.id for row in selected_material_options.selectable_plans}),
        (selected_summary_ids, {row.id for row in selected_material_options.summaries}),
        (selected_exam_ids, {row.id for row in selected_material_options.exams}),
    )
    if any(selected - available for selected, available in material_sets):
        raise ValueError("所选学习素材已更新，请刷新后重新勾选")
    selected_assessments = [
        row for row in domain.diagnostic_reports(session, profile["id"])
        if row["id"] in selected_assessment_ids
    ]
    plan_options, history = _plan_options(session, profile["id"], profile, subject)
    selected_plan_option_rows = [row for row in plan_options if row["id"] in selected_plan_ids]
    active = [row["plan_row"] for row in selected_plan_option_rows]
    selected_exam_options = [
        row.model_dump(mode="json") for row in selected_material_options.exams
        if row.id in selected_exam_ids
    ]
    chosen = next((row for row in active if row["plan_id"] == request.plan_id), None) if request.plan_id else None
    if request.plan_id and chosen is None:
        raise ValueError("所选教学计划已更新，请刷新后重新勾选")
    meetings = parent_meeting_store.reports(session, profile["id"])
    for legacy in domain.meetings(session, profile["id"]):
        if not legacy.get("briefing") and not (legacy.get("transcript") or "").strip():
            continue
        lesson_subjects = {
            item.get("subject")
            for item in ((legacy.get("briefing") or {}).get("recent_performance") or [])
            if item.get("subject")
        }
        meetings.append(
            {
                "meeting_date": str(legacy["meeting_date"]),
                "subject": next(iter(lesson_subjects)) if len(lesson_subjects) == 1 else None,
                "extracted": legacy.get("extracted"),
                "agreed_actions": "",
            }
        )
    start, end = _period(request, today, meetings, subject, profile)

    selected_events = []
    attendance_by_lesson = {
        row["lesson_id"]: row["attendance"]
        for row in domain.attendance(session, end.isoformat(), since=start.isoformat(), student_ids=[profile["id"]])
    }
    linked_ids = {
        row["lesson_summary_id"]
        for row in history["links"]
        if chosen and row["plan_group_id"] == chosen["plan_id"]
    }
    for event in domain.events(session, profile["id"], include_demo=False):
        if not (event.get("lesson_extract") or event.get("lesson_id") or event.get("topic")):
            continue
        if event.get("status") not in (None, "confirmed"):
            continue
        if not _matches_subject(_event_subject(event), subject, profile):
            continue
        if event.get("source_id") not in selected_summary_ids and event.get("lesson_id") not in selected_summary_ids:
            continue
        if chosen:
            if chosen.get("legacy"):
                linkage = (event.get("lesson_extract") or {}).get("plan_linkage") or {}
                matched = linkage.get("matched_items") or []
                linked = linkage.get("matched_plan_version") == chosen["plan_id"] or any(
                    item.get("plan_id") == chosen["plan_id"] for item in matched
                )
                if not linked:
                    continue
            elif event.get("source_id") not in linked_ids:
                continue
        selected_events.append(
            _lesson_view({
                **event,
                "attendance": attendance_by_lesson.get(event.get("lesson_id") or event.get("source_id")),
            })
        )

    scores = [
        row
        for row in domain.scored_exams(session, profile["id"], prefer_submission=True)
        if _matches_subject(row.get("subject"), subject, profile)
        and row.get("exam_id") in selected_exam_ids
    ]
    score_rows = [
        {
            "exam_id": row["exam_id"],
            "date": str(row["exam_date"])[:10],
            "title": row["title"],
            "subject": row["subject"],
            "score": row["score"],
            "full_score": row["full_score"],
        }
        for row in scores
    ]
    if selected_exam_options:
        known_exam_ids = {row["exam_id"] for row in score_rows}
        score_rows.extend({
            "exam_id": row["id"],
            "date": row["date"],
            "title": row["title"],
            "subject": row["subject"],
            "score": row["score"],
            "full_score": row["full_score"],
        } for row in selected_exam_options if row["id"] not in known_exam_ids)
    exam_details = {row["id"]: row for row in domain.exams(session)}
    papers = [
        row for row in domain.exam_papers(session, profile["id"])
        if row.get("parent_report_approved")
        and _matches_subject(row.get("subject"), subject, profile)
        and row.get("exam_id") in selected_exam_ids
        and row.get("exam_id") in exam_details
    ]
    weakness = _paper_gaps(papers, subject, profile)
    exam_analysis = []
    for paper in papers:
        report = paper.get("report_json") or {}
        archived = paper.get("archived_data") or {}
        focus = report.get("error_focus") or []
        suggestions = report.get("teaching_suggestions") or {}
        if not focus:
            focus = [
                {
                    "q_no": question.get("q_no", ""),
                    "kp_name": question.get("kp_name", ""),
                    "loss_reason": question.get("error_reason") or question.get("module") or "",
                    "missing_prereq": [],
                }
                for question in paper.get("questions", [])
                if question.get("status") == "已标错"
            ]
        exam_analysis.append({
            "date": str(exam_details[paper["exam_id"]]["exam_date"])[:10],
            "title": exam_details[paper["exam_id"]]["title"],
            "subject": paper["subject"],
            "score": archived.get("got_score", paper.get("got_score")),
            "full_score": archived.get("total_score", paper.get("total_score")),
            "verified_weak_topics": (archived.get("weak_points") or weakness)[:6],
            "question_focus": [
                {
                    "question": item.get("q_no"),
                    "topic": item.get("kp_name"),
                    "observed_gap": item.get("loss_reason"),
                    "prerequisites": item.get("missing_prereq") or [],
                }
                for item in focus[:6]
            ],
            "next_lesson_suggestions": [
                {"topic": item.get("title"), "practice": item.get("method")}
                for item in (suggestions.get("next_3_lessons") or [])[:3]
            ],
        })
    difficulty_by_exam = {}
    for paper in papers:
        if not paper.get("parent_report_approved"):
            continue
        difficulty_values = list(dict.fromkeys(
            str(question["difficulty"])
            for question in paper.get("questions", [])
            if question.get("difficulty") is not None
        ))
        if difficulty_values:
            difficulty_by_exam[paper["exam_id"]] = difficulty_values
    score_keys = {
        (row["exam_id"], normalize_subject_name(row["subject"], profile.get("subjects") or []))
        for row in scores
    }
    for paper in papers:
        paper_subject = normalize_subject_name(paper["subject"], profile.get("subjects") or [])
        if (paper["exam_id"], paper_subject) in score_keys:
            continue
        exam = exam_details[paper["exam_id"]]
        score_rows.append({
            "exam_id": paper["exam_id"],
            "date": str(exam["exam_date"])[:10],
            "title": exam["title"],
            "subject": paper["subject"],
            "score": None,
            "full_score": None,
            "difficulty_profile": difficulty_by_exam.get(paper["exam_id"], []),
        })
    for score, row in zip(scores, score_rows[:len(scores)], strict=True):
        row["difficulty_profile"] = difficulty_by_exam.get(score["exam_id"], [])
    score_rows.sort(key=lambda row: (row["date"], row["exam_id"]))

    paper_reports = [
        row for row in domain.paper_analysis_reports(session, profile["id"])
        if row.get("status") == "confirmed"
        and _matches_subject(row.get("subject"), subject, profile)
        and (row.get("exam_id") in selected_exam_ids or row["id"] in selected_exam_ids)
    ]
    paper_report_context = [
        {
            "date": str(row.get("created_at") or "")[:10],
            "title": row.get("source_name") or "试卷分析",
            "subject": row.get("subject"),
            "score": row.get("got_score", row.get("score")),
            "full_score": row.get("total_score", row.get("full_score")),
            "summary": row.get("report_markdown") or "",
        }
        for row in paper_reports
    ]
    selected_alignment_context = [
        {
            "date": str(row.get("exam_date") or "")[:10],
            "title": (exam_details.get(row.get("exam_id")) or {}).get("title") or "考试与试卷分析",
            "subject": row.get("subject"),
            "summary": row.get("parent_report_text") or "",
        }
        for row in domain.exam_alignments(session, profile["id"])
        if row.get("verified_ok")
        and row.get("exam_id") in selected_exam_ids
        and _matches_subject(row.get("subject"), subject, profile)
    ]
    paper_report_context.extend(selected_alignment_context)

    selected_plans = [chosen] if chosen else active
    plan_context = []
    for row in selected_plans:
        plan = row["plan"]
        items = plan.get("items", [])
        plan_context.append({
            "id": row["plan_id"],
            "title": plan["title"],
            "subject": plan["subject"],
            "status": row["plan_status"],
            "completed_sessions": sum(item.get("planned_sessions", 0) for item in items if item.get("status") == "completed"),
            "planned_sessions": sum(item.get("planned_sessions", 0) for item in items),
            "progress_known": not row.get("legacy", False),
            "completed_topics": [item["topic"] for item in items if item.get("status") == "completed"],
            "pending_topics": [item["topic"] for item in items if item.get("status") != "completed"],
            "summary_blocks": (plan.get("summary_blocks") or {}).model_dump(mode="json") if isinstance(plan.get("summary_blocks"), plan_schemas.SummaryBlocks) else plan.get("summary_blocks"),
            "adjustment_reason": row.get("legacy_adjustment") or "",
        })
    plan_ids = {row["plan_id"] for row in selected_plans}
    adjustments = [
        {"reason": row["reason"], "summary": row["diff_summary"]}
        for row in history["adjustments"]
        if row["plan_group_id"] in plan_ids
    ]
    matching_history = [
        row for row in history["versions"]
        if _matches_subject(row["plan"].get("subject"), subject, profile)
        and (
            row["plan_id"] == chosen["plan_id"] if chosen
            else row["plan_id"] in selected_plan_ids
        )
    ]
    previous_meetings = [
        row for row in meetings
        if row.get("meeting_date") and row["meeting_date"] <= end.isoformat()
        and _matches_subject(row.get("subject") or ALL_SUBJECTS, subject, profile)
    ]
    previous_meetings.sort(key=lambda row: row["meeting_date"], reverse=True)
    previous_actions, previous_count = _previous_actions(previous_meetings, subject, profile)
    public_actions = [
        action for action in previous_actions
        if not any(term in action for term in PARENT_PRIVATE_TERMS)
    ]

    packages = [
        row for row in domain.student_packages(session, profile["id"])
        if subject == ALL_SUBJECTS or subject in row.get("subjects", [])
    ]
    consultation = domain.consultation(session, profile["id"], profile.get("status"))
    consultation_note = _scoped_text(
        consultation.get("notes", ""), subject, profile.get("subjects") or []
    )
    renewal_rows = profile_phase_c_store.records(session, profile["id"])
    renewal_rows = [
        {"date": row["record_date"], "stage": row["stage"], "outcome": row["outcome"],
         "note": _scoped_text(row["note"], subject, profile.get("subjects") or [])}
        for row in renewal_rows
        if _scoped_text(row.get("note"), subject, profile.get("subjects") or [])
    ]
    selected_assessment_context = [
        {"date": str(row.get("created_at", ""))[:10], "summary": row.get("summary_excerpt", "")}
        for row in selected_assessments
    ]
    selected_material_dates = [
        parsed_date for parsed_date in (
            *(_date_for_event({"occurred_at": row.get("date")}) for row in selected_assessment_context),
            *(_date_for_event({"occurred_at": row.get("date")}) for row in selected_events),
            *(_date_for_event({"occurred_at": row.get("date")}) for row in selected_exam_options),
            *(_date_for_event({"occurred_at": row.get("updated_at")}) for row in selected_plan_option_rows),
        ) if parsed_date is not None
    ]
    source_period_start = min([start, *selected_material_dates])
    source_period_end = max([end, *selected_material_dates])
    baseline_parent_goals = "\n".join(
        row["summary"] for row in selected_assessment_context if row["summary"]
    )
    internal_context = {
        "goal": GOALS[request.meeting_goal],
        "internal_note": request.internal_note or "",
        "initial_parent_concerns": baseline_parent_goals,
        "consultation_notes": consultation_note or "",
        "packages": [
            {"remaining_lessons": row["remaining_lessons"], "unit": row["unit"], "as_of": row["as_of"], "expires_on": row["expires_on"]}
            for row in packages
        ],
        "packages_status": f"暂无{subject}课包记录。" if not packages else "",
        "renewal_followups": renewal_rows,
    }
    public_context = {
        "student": {key: profile.get(key) for key in ("name", "grade", "school")},
        "subject": subject,
        "period": {"from": source_period_start.isoformat(), "to": source_period_end.isoformat()},
        "exam_scores": score_rows,
        "exam_analysis": exam_analysis,
        "exam_paper_reports": paper_report_context,
        "exam_paper_weak_points": weakness,
        "placement_assessments": selected_assessment_context,
        "lessons": selected_events,
        "plans": {"items": plan_context, "adjustments": adjustments} if plan_context else None,
        "plan_selection_status": f"暂无{subject}教学计划。" if not plan_context else "存在当前科目的匹配教学计划。",
        "previous_agreed_actions": public_actions or None,
        "meeting_history_status": (
            "已提取最近一次有实际纪要的同科目家长会共识。"
            if public_actions else "首次家长会，无往期约定。"
        ),
        "plan_history": [
            {"title": row["plan"]["title"], "version": row["version"], "status": row["plan_status"]}
            for row in matching_history[:5]
        ],
    }
    summary = SourceSummary(
        exams=SourceCount(count=len(score_rows), available=bool(score_rows)),
        lessons=SourceCount(count=len(selected_events), available=bool(selected_events)),
        plans=SourceCount(count=len(plan_context), available=bool(selected_plans)),
        previous_meetings=SourceCount(count=previous_count, available=bool(public_actions)),
        consultation=SourceCount(count=int(bool(consultation_note)), available=bool(consultation_note)),
        renewal=SourceCount(count=len(renewal_rows), available=bool(renewal_rows)),
        packages=SourceCount(count=len(packages), available=bool(packages)),
        missing_sources=[
            label for label, available in (
                ("考试与试卷", bool(score_rows or weakness)),
                ("课堂总结", bool(selected_events)),
                ("教学计划", bool(selected_plans)),
                ("往期家长会", bool(public_actions)),
                ("入学测评", bool(selected_assessment_context)),
                ("入学与家校沟通", bool(consultation_note)),
                ("续课记录", bool(renewal_rows)),
                ("课包", bool(packages)),
            ) if not available
        ],
        period_start=source_period_start,
        period_end=source_period_end,
        subject=subject,
        plan_title=chosen["plan"]["title"] if chosen else None,
        selected_materials=SelectedMaterialSummary(
            assessment_count=len(selected_assessment_context),
            plan_count=len(plan_context),
            summary_count=len(selected_events),
            exam_count=len(score_rows),
            includes_assessment=bool(selected_assessment_context),
        ),
    )
    return public_context, internal_context, summary


PARENT_DATA_GAP_PHRASES = (
    "资料未提供分题得分",
    "暂不能定位具体失分题型",
)


def _clean_generated_text(value):
    if not isinstance(value, str):
        return value
    value = re.sub(
        r"(?<!\d)26(\d{2})(\d{2})(?=课堂)",
        lambda match: f"{int(match.group(1))}月{int(match.group(2))}日课堂",
        value,
    )
    value = re.sub(
        r"(?<!\d)26(\d{2})(\d{2})(?!\d)",
        lambda match: f"{int(match.group(1))}月{int(match.group(2))}日",
        value,
    )
    value = re.sub(
        r"(?<!\d)2026[-年](\d{1,2})[-月](\d{1,2})(?=课堂)",
        lambda match: f"{int(match.group(1))}月{int(match.group(2))}日课堂",
        value,
    )
    value = re.sub(
        r"(?<!\d)2026-(\d{1,2})-(\d{1,2})(?!\d)",
        lambda match: f"{int(match.group(1))}月{int(match.group(2))}日",
        value,
    )
    value = re.sub(r"[。．]\s*[；;]", "。", value)
    value = re.sub(r"[；;]\s*[。．]", "。", value)
    value = re.sub(r"[。．]{2,}", "。", value)
    value = re.sub(r"[；;]{2,}", "；", value)
    value = re.sub(r"([！？!?])\1+", r"\1", value)
    return value.strip()


def _clean_parent_text(value):
    if not isinstance(value, str):
        return value
    value = _clean_generated_text(value)
    for phrase in PARENT_DATA_GAP_PHRASES:
        value = re.sub(rf"[^。！？!?]*{re.escape(phrase)}[^。！？!?]*[。！？!?]?", "", value)
    return _clean_generated_text(value)


def _ground_parent(report, public):
    plans = public.get("plans")
    plan_rows = plans.get("items", []) if isinstance(plans, dict) else []
    lessons = public.get("lessons", [])
    lessons = lessons if isinstance(lessons, list) else []
    exams = public.get("exam_scores", [])
    exams = exams if isinstance(exams, list) else []
    known_attendance = [lesson.get("attendance") for lesson in lessons if lesson.get("attendance") in {"present", "absent"}]
    total_class_hours = sum(
        lesson["duration_hours"] for lesson in lessons if lesson.get("duration_hours") is not None
    ) or None
    attendance_summary = (
        f"到课 {known_attendance.count('present')} 次，缺勤 {known_attendance.count('absent')} 次。"
        if known_attendance
        else None
    )
    progress_known = all(item.get("progress_known", True) for item in plan_rows)
    completed = sum(item.get("completed_sessions", 0) for item in plan_rows) if plan_rows and progress_known else None
    planned = sum(item.get("planned_sessions", 0) for item in plan_rows) if plan_rows else None
    topics = list(dict.fromkeys([
        *(item for analysis in public.get("exam_analysis", []) for item in analysis.get("verified_weak_topics", [])),
        *report.focus_topics,
    ]))[:6]
    grounded = report.model_copy(update={
        "stage_summary": _clean_parent_text(report.stage_summary),
        "progress": _clean_parent_text(report.progress),
        "exam_summary": _clean_parent_text(report.exam_summary),
        "completed_sessions": completed,
        "planned_sessions": planned,
        "total_class_hours": total_class_hours,
        "attendance_summary": attendance_summary,
        "exam_score": exams[-1].get("score") if exams else None,
        "full_score": exams[-1].get("full_score") if exams else None,
        "latest_exam_date": date.fromisoformat(str(exams[-1]["date"])[:10]) if exams and exams[-1].get("date") else None,
        "lesson_count": len(lessons) or None,
        "focus_topics": [_clean_parent_text(item) for item in topics],
        "progress_evidence": [
            item.model_copy(update={
                "date": _clean_parent_text(item.date),
                "title": _clean_parent_text(item.title),
                "evidence": _clean_parent_text(item.evidence),
                "learning_value": _clean_parent_text(item.learning_value),
            })
            for item in report.progress_evidence
        ],
        "topic_mastery": [
            item.model_copy(update={
                "topic": _clean_parent_text(item.topic),
                "parent_explanation": _clean_parent_text(item.parent_explanation),
            })
            for item in report.topic_mastery
        ],
        "score_interpretation": _clean_parent_text(report.score_interpretation),
        "latest_progress": _clean_parent_text(report.latest_progress),
        "baseline_comparison": (
            _clean_parent_text(report.baseline_comparison)
            if public.get("placement_assessments") else None
        ),
        "challenge": _clean_parent_text(report.challenge),
        "family_actions": [_clean_parent_text(item) for item in report.family_actions],
        "classroom_moments": [_clean_parent_text(item) for item in report.classroom_moments],
        "habit_focus": _clean_parent_text(report.habit_focus),
        "roadmap": [
            node.model_copy(update={
                "title": _clean_parent_text(node.title),
                "detail": _clean_parent_text(node.detail),
                "focus_items": [_clean_parent_text(item) for item in node.focus_items],
                "training_action": _clean_parent_text(node.training_action),
                "stage_goal": _clean_parent_text(node.stage_goal),
            })
            for node in report.roadmap
        ],
        "prior_review": (
            _clean_parent_text(report.prior_review)
            if isinstance(public.get("previous_agreed_actions"), list) and public.get("previous_agreed_actions")
            else None
        ),
        "parent_message": _clean_parent_text(report.parent_message),
    })
    return grounded



def _parent_validation_reason(report, internal, public):
    if report is None:
        return "家长展示版返回内容为空或结构无效"
    content = json.dumps(report.model_dump(mode="json"), ensure_ascii=False)
    hits = [word for word in PARENT_PUBLIC_FORBIDDEN_TERMS if word in content]
    if hits:
        return f"包含内部商业或敏感禁用词（{'、'.join(hits)}）"
    if any(phrase in content for phrase in (*PARENT_DATA_GAP_PHRASES, "暂无往期约定")):
        return "包含数据缺失免责声明或系统占位词"
    if re.search(r"26\d{4}课堂|(?:。\s*[；;]|[；;]\s*。|[。！？!?]{2,})", content):
        return "包含异常日期编号或重复标点符号"
    if report.parent_message and not 40 <= len(report.parent_message.strip()) <= 100:
        return "parent_message 字数需在 40 至 100 字之间"
    note = internal.get("internal_note", "")
    if note and len(note.strip()) >= 4 and note.strip() in content:
        return "泄露了内部备注原文"
    public_scores = {str(item.get("score")) for item in public.get("exam_scores", []) if isinstance(item, dict) and item.get("score") is not None}
    public_full_scores = {str(item.get("full_score")) for item in public.get("exam_scores", []) if isinstance(item, dict) and item.get("full_score") is not None}
    if report.exam_score is not None and str(report.exam_score) not in public_scores:
        return "exam_score 与已选考试证据不一致"
    if report.full_score is not None and str(report.full_score) not in public_full_scores:
        return "full_score 与已选考试证据不一致"
    return ""


def _teacher_validation_reason(teacher):
    if teacher is None:
        return "内参返回内容为空或结构无效"
    content = json.dumps(
        {
            "conversation_script": [item.model_dump(mode="json") for item in teacher.conversation_script],
            "objections": [item.model_dump(mode="json") for item in teacher.objections],
        },
        ensure_ascii=False,
    )
    if any(item in content for item in ("没查清", "记不清", "记录模糊", "会后核对", "暂无记录")):
        return "包含自曝系统问题的话术"
    if re.search(r"(?:。\s*[；;]|[；;]\s*。|。{2,}|！{2,}|？{2,})", content):
        return "包含重复标点"
    if not 2 <= len(teacher.translations) <= 3:
        return "translations 数量需为 2 至 3"
    if len({item.learning_issue for item in teacher.translations}) < 2:
        return "translations 需覆盖至少两个不同薄弱点"
    if len(teacher.conversation_script) != 4:
        return "conversation_script 必须包含 4 步"
    if len(teacher.objections) < 3:
        return "objections 至少包含 3 项"
    if len({item.question for item in teacher.objections}) < 3:
        return "objections 问题不可重复"
    return ""


def _wechat_validation_reason(result):
    if result is None:
        return "微信文案返回内容为空"
    text = result.text.strip()
    if not 110 <= len(text) <= 260:
        return "字数需在 110 至 260 字之间"
    if not re.match(r"^(?:各位家长好|.{0,12}家长.{0,4}(?:您好|好))", text):
        return "开头需带家长称呼（如“各位家长好”或“林女士/某某家长您好”）"
    if not text.endswith(("。", "！", "？")):
        return "结尾需以完整中文句号、感叹号或问号收尾"
    if re.search(r"。\s*[；;]|[；;]\s*。|[。！？!?]{2,}", text):
        return "包含重复标点"
    if any(word in text for word in PARENT_PUBLIC_FORBIDDEN_TERMS):
        return "包含商业或内部禁用词"
    return ""

def _unsafe_parent(report, internal, public):
    content = json.dumps(report.model_dump(mode="json"), ensure_ascii=False)
    if any(word in content for word in PARENT_PUBLIC_FORBIDDEN_TERMS):
        return True
    if any(phrase in content for phrase in (*PARENT_DATA_GAP_PHRASES, "暂无往期约定")):
        return True
    if re.search(r"26\d{4}课堂|(?:。\s*[；;]|[；;]\s*。|[。！？!?]{2,})", content):
        return True
    if report.parent_message and not 50 <= len(report.parent_message) <= 80:
        return True
    note = internal.get("internal_note", "")
    if note and len(note.strip()) >= 4 and note.strip() in content:
        return True
    public_scores = {
        str(item.get("score"))
        for item in public.get("exam_scores", [])
        if isinstance(item, dict) and item.get("score") is not None
    }
    public_full_scores = {
        str(item.get("full_score"))
        for item in public.get("exam_scores", [])
        if isinstance(item, dict) and item.get("full_score") is not None
    }
    if report.exam_score is not None and str(report.exam_score) not in public_scores:
        return True
    if report.full_score is not None and str(report.full_score) not in public_full_scores:
        return True
    return False


def _generate_parent_message(public):
    prompt = load_prompt_text("meeting_report/parent_message_system.txt")
    draft, mode = llm_gateway.call_json(
        "parent_meeting_parent_message",
        prompt,
        {"public_evidence": public},
        ParentMessage,
        tier="fast_text",
        strict=True,
        validate_output=lambda result: (
            50 <= len(result.text.strip()) <= 80
            and not any(term in result.text for term in PARENT_PUBLIC_FORBIDDEN_TERMS)
            and not re.search(r"[。！？!?]{2,}|。\s*[；;]|[；;]\s*。", result.text)
        ),
    )
    if draft is None or mode != "llm":
        raise llm_gateway.LLMGatewayError(
            "parent_meeting_parent_message", "fast_text", "error", "invalid_output",
            "给家长的寄语模型输出未通过长度或隐私校验，请重试", 0
        )
    return _clean_parent_text(draft.text)


def _unsafe_teacher(teacher):
    content = json.dumps(
        {
            "conversation_script": [item.model_dump(mode="json") for item in teacher.conversation_script],
            "objections": [item.model_dump(mode="json") for item in teacher.objections],
        },
        ensure_ascii=False,
    )
    forbidden = ("没查清", "记不清", "记录模糊", "会后核对", "暂无记录")
    return any(item in content for item in forbidden) or bool(
        re.search(r"(?:。\s*[；;]|[；;]\s*。|。{2,}|！{2,}|？{2,})", content)
    )


def _normalise_teacher(teacher):
    return teacher.model_copy(update={
        "strategy": _clean_generated_text(teacher.strategy),
        "taboo_phrases": [_clean_generated_text(item) for item in teacher.taboo_phrases],
        "check_items": [_clean_generated_text(item) for item in teacher.check_items],
        "warning_radar": [_clean_generated_text(item) for item in teacher.warning_radar],
        "initial_parent_concerns": [_clean_generated_text(item) for item in teacher.initial_parent_concerns],
        "package_overview": _clean_generated_text(teacher.package_overview),
        "renewal_followups": [_clean_generated_text(item) for item in teacher.renewal_followups],
        "translations": [
            item.model_copy(update={
                "learning_issue": _clean_generated_text(item.learning_issue),
                "parent_facing_phrase": _clean_generated_text(item.parent_facing_phrase),
            })
            for item in teacher.translations
        ],
        "conversation_script": [
            item.model_copy(update={
                "title": _clean_generated_text(item.title),
                "dialogue": _clean_generated_text(item.dialogue),
            })
            for item in teacher.conversation_script
        ],
        "objections": [
            item.model_copy(update={
                "question": _clean_generated_text(item.question),
                "response": _clean_generated_text(item.response),
            })
            for item in teacher.objections
        ],
    })


def _parent_report(public, mode_holder):
    prompt = load_prompt_text("meeting_report/parent_report_system.txt")
    correction = ""
    reason = ""
    for _ in range(2):
        result, mode = llm_gateway.call_json(
            "parent_meeting_public_report", prompt + correction, public, ParentReport,
            tier="fast_text", strict=True,
        )
        if result is not None and mode == "llm" and not result.parent_message:
            try:
                result = result.model_copy(update={"parent_message": _generate_parent_message(public)})
            except llm_gateway.LLMGatewayError:
                pass
        reason = _parent_validation_reason(result, {}, public)
        if result is not None and mode == "llm" and not reason:
            mode_holder.append(mode)
            return _ground_parent(result, public)
        correction = f"\n上一次输出未通过校验，原因：{reason or '结构或证据校验失败'}。请严格修正并仅输出合法 JSON。"
    raise llm_gateway.LLMGatewayError(
        "parent_meeting_public_report", "fast_text", "error", "invalid_output",
        f"家长展示版未通过内容校验：{reason}", 0
    )


def generate(session, profile, request, today):
    public, internal, source_summary = build_evidence(session, profile, request, today)
    modes = []
    parent = _parent_report(public, modes)
    internal_payload = {"internal": internal, "public_evidence": public, "parent_report": parent.model_dump(mode="json")}
    teacher_prompt = load_prompt_text("meeting_report/teacher_brief_system.txt")
    correction = ""
    reason = ""
    for _ in range(2):
        teacher, teacher_mode = llm_gateway.call_json(
            "parent_meeting_teacher_brief", teacher_prompt + correction, internal_payload,
            TeacherBrief, tier="fast_text", strict=True,
        )
        reason = _teacher_validation_reason(teacher if teacher_mode == "llm" else None)
        if not reason:
            teacher = _normalise_teacher(teacher)
            return parent, teacher, source_summary, "llm"
        correction = f"\n上一次输出未通过校验，原因：{reason}。请严格修正后仅输出合法 JSON。"
    raise llm_gateway.LLMGatewayError(
        "parent_meeting_teacher_brief", "fast_text", "error", "invalid_output",
        f"班主任控场内参未通过质量校验：{reason}", 0
    )


def list_options(session, student_id, profile, subject=None):
    return options(session, student_id, profile, subject)


def generate_wechat(report, parent_feedback=""):
    payload = {
        "student_name": report.get("request", {}).get("student_name") or "孩子",
        "subject": report.get("subject") or "本学科",
        "parent_report": report.get("parent_report") or {},
        "parent_feedback": parent_feedback or report.get("parent_feedback", ""),
        "agreed_actions": report.get("agreed_actions", ""),
    }
    prompt = load_prompt_text("meeting_report/wechat_draft_system.txt")
    correction = ""
    reason = ""
    for _ in range(2):
        draft, mode = llm_gateway.call_json(
            "parent_meeting_wechat_draft", prompt + correction, payload, WechatDraft,
            tier="fast_text", strict=True,
        )
        reason = _wechat_validation_reason(draft if mode == "llm" else None)
        if not reason:
            return _clean_parent_text(draft.text)
        correction = f"\n上一次输出未通过校验，原因：{reason}。请按 110–260 字自然老师口吻重新生成，保留家长称呼与完整句号结尾。"
    raise llm_gateway.LLMGatewayError(
        "parent_meeting_wechat_draft", "fast_text", "error", "invalid_output",
        f"微信文案未通过质量校验：{reason}", 0
    )


def generate_wechat_draft(parent, student_name, subject, parent_feedback="", agreed_actions=""):
    report = {
        "parent_report": parent.model_dump(mode="json") if isinstance(parent, ParentReport) else parent,
        "request": {"student_name": student_name},
        "subject": subject,
        "parent_feedback": parent_feedback,
        "agreed_actions": agreed_actions,
    }
    return generate_wechat(report, parent_feedback)
