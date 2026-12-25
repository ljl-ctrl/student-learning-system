"""Strict 3-item whitelist context builder for exam-classroom alignment."""

from datetime import date

from student_learning_system.agents.diagnosis.schemas import ProfileSnapshot
from student_learning_system.agents.lesson_summary.service import original_metadata
from student_learning_system.services.diagnostic_service import normalize_subject_name

STAGE_RANK = {
    "preview_mentioned": 1,
    "first_taught": 2,
    "drilled_practiced": 3,
    "reviewed_consolidated": 4,
}


def _iso_day(value) -> str:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _chapter_key(name: str) -> str:
    return str(name or "").strip().replace("《", "").replace("》", "").replace(" ", "")


def _coarse_chapter_keys(name: str) -> list[str]:
    """Return broad syllabus keys so a coarse lesson note matches a detailed paper label."""
    key = _chapter_key(name)
    if not key:
        return []
    groups = []
    aliases = (
        ("圆锥曲线", ("圆锥曲线", "椭圆", "双曲线", "抛物线")),
        ("立体几何", ("立体几何", "空间向量", "外接球", "二面角", "线面角", "点面距")),
        ("导数", ("导数", "零点讨论", "恒成立")),
        ("数列", ("数列", "格路", "等差", "等比")),
        ("计数概率", ("计数原理", "排列组合", "概率", "随机变量")),
        ("统计", ("统计", "回归", "相关系数", "正态分布")),
        ("三角", ("三角", "解三角形", "正弦定理", "余弦定理")),
        ("函数", ("函数", "指数", "对数")),
        ("复数", ("复数",)),
        ("向量", ("平面向量", "向量")),
    )
    for group, needles in aliases:
        if any(needle in key for needle in needles):
            groups.append(group)
    return list(dict.fromkeys([key, *groups]))


def _stage_from_event_fallback(ev: dict) -> list[dict]:
    """Derive basic teaching events from legacy structured_tags when lesson_extract is absent."""
    tags = ev.get("structured_tags") or {}
    raw = str(ev.get("raw_note") or ev.get("text") or "")
    covered = tags.get("covered_kps") or []
    events = []
    for kp in covered:
        stage = "reviewed_consolidated" if tags.get("mastery_level") == "mastered" else "first_taught"
        events.append(
            {
                "chapter": str(kp),
                "kp_names": [str(kp)],
                "teaching_stage": stage,
                "evidence_quote": raw[:200] if raw else str(kp),
            }
        )
    return events


def _normalise_extract(extract: dict) -> dict:
    """Expose the new internal summary schema through the legacy alignment index."""
    if not isinstance(extract, dict) or "knowledge_mastery" not in extract:
        return extract if isinstance(extract, dict) else {}
    mastery = extract.get("knowledge_mastery") or {}
    events = []
    for row in mastery.get("mastered_or_improved") or []:
        events.append({"chapter": row.get("point", ""), "kp_names": [row.get("point", "")], "teaching_stage": "reviewed_consolidated", "evidence_quote": row.get("evidence", "")})
    for row in mastery.get("understood_basic") or []:
        events.append({"chapter": row.get("point", ""), "kp_names": [row.get("point", "")], "teaching_stage": "first_taught", "evidence_quote": row.get("evidence", "")})
    for row in mastery.get("weak_or_unstable") or []:
        events.append({"chapter": row.get("point", ""), "kp_names": [row.get("point", "")], "teaching_stage": "drilled_practiced", "evidence_quote": row.get("gap", "")})
    for row in mastery.get("taught_unverified") or []:
        point = row.get("point", "") if isinstance(row, dict) else str(row)
        events.append({"chapter": point, "kp_names": [point], "teaching_stage": "first_taught", "evidence_quote": ""})
    loop = extract.get("loop_tracking") or {}
    prev_hw_note = str(loop.get("previous_homework_note") or "").strip()
    if prev_hw_note:
        import re as _re

        for title in _re.findall(r"《([^》]{1,24})》", prev_hw_note):
            t = title.strip()
            if t and not any(_chapter_key(e["chapter"]) == _chapter_key(t) for e in events):
                events.append(
                    {
                        "chapter": t,
                        "kp_names": [t],
                        "teaching_stage": "reviewed_consolidated",
                        "evidence_quote": prev_hw_note[:200],
                    }
                )
    previous_status = loop.get("previous_homework_status") or "not_mentioned"
    homework_status = {
        "completed_well": "reviewed_in_class",
        "partial": "reviewed_in_class",
        "not_done": "not_mentioned",
        "not_mentioned": "not_mentioned",
    }.get(previous_status, "not_mentioned")
    if loop.get("assigned_homework"):
        homework_status = "both_reviewed_and_assigned" if homework_status == "reviewed_in_class" else "assigned_pending_review"
    return {
        "teaching_events": events,
        "student_risk_signals": [
            {"summary": item, "evidence_quote": item}
            for item in (extract.get("learning_signals", {}).get("habit_risks") or [])
        ],
        "homework_status": homework_status,
        "homework_related_chapters": [],
        "next_planned_chapters": loop.get("next_lesson_checkpoints") or [],
    }


def aggregate_chapter_states(lesson_summaries: list[dict]) -> dict[str, dict]:
    """Aggregate each chapter's highest teaching stage prior to or on exam_date."""
    states: dict[str, dict] = {}
    ordered = sorted(lesson_summaries, key=lambda item: (item["lesson_date"], item["lesson_id"]))
    for lesson in ordered:
        lid = lesson["lesson_id"]
        ldate = lesson["lesson_date"]
        extract = lesson.get("extract") or {}
        hw_status = extract.get("homework_status") or "not_mentioned"
        hw_chapters = {_chapter_key(c) for c in (extract.get("homework_related_chapters") or [])}
        events = extract.get("teaching_events") or []
        for ev in events:
            chapter = str(ev.get("chapter") or "").strip()
            keys = _coarse_chapter_keys(chapter)
            if not keys:
                continue
            stage = ev.get("teaching_stage") or "first_taught"
            rank = STAGE_RANK.get(stage, 1)
            for key in keys:
                prev = states.get(key)
                if prev is None or rank >= prev["rank"]:
                    lesson_ids = list(dict.fromkeys([*(prev["lesson_ids"] if prev else []), lid]))
                    lesson_dates = list(dict.fromkeys([*(prev["lesson_dates"] if prev else []), ldate]))
                    states[key] = {
                        "chapter": chapter,
                        "highest_stage": stage,
                        "rank": rank,
                        "lesson_id": lid,
                        "lesson_date": ldate,
                        "lesson_ids": lesson_ids,
                        "lesson_dates": lesson_dates,
                        "homework_pending": (
                            key in hw_chapters
                            and hw_status in ("assigned_pending_review", "both_reviewed_and_assigned")
                            and stage != "reviewed_consolidated"
                        ),
                        "evidence_quote": ev.get("evidence_quote") or "",
                    }
                else:
                    if lid not in prev["lesson_ids"]:
                        prev["lesson_ids"].append(lid)
                    if ldate not in prev["lesson_dates"]:
                        prev["lesson_dates"].append(ldate)
                    if stage == "reviewed_consolidated" or prev["highest_stage"] == "reviewed_consolidated":
                        prev["homework_pending"] = False
    return states


def eligible_lesson_events(
    feedback_events: list[dict],
    subject: str,
    exam_date: str | date,
    enrolled_subjects: list[str] | None = None,
) -> list[dict]:
    """Keep evidence from attended, same-subject lessons on or before the exam."""
    cutoff = _iso_day(exam_date)
    target_subject = normalize_subject_name(subject, enrolled_subjects)
    selected: list[dict] = []
    for ev in feedback_events:
        if ev.get("kind") not in ("feedback", "trial"):
            continue
        if ev.get("attendance") == "absent":
            continue
        ev_subject = normalize_subject_name(ev.get("subject") or "", enrolled_subjects)
        if not ev_subject or ev_subject != target_subject:
            continue
        ldate = _iso_day(ev.get("occurred_at") or ev.get("lesson_date"))
        if not ldate or (cutoff and ldate > cutoff):
            continue
        extract = ev.get("lesson_extract") or {}
        meta = extract.get("meta") or {}
        raw_date, raw_subject = original_metadata(ev.get("raw_note") or ev.get("text") or "")
        original_date = _iso_day(raw_date or meta.get("extracted_date"))
        original_subject = normalize_subject_name(raw_subject or meta.get("extracted_subject"), enrolled_subjects)
        has_structured_extract = isinstance(ev.get("lesson_extract"), dict)
        if not has_structured_extract and ((original_date and original_date != ldate) or (original_subject and original_subject != ev_subject)):
            continue
        selected.append(ev)
    return selected


def filter_lesson_summaries(
    feedback_events: list[dict],
    subject: str,
    exam_date: str | date,
    enrolled_subjects: list[str] | None = None,
) -> list[dict]:
    selected = []
    for ev in eligible_lesson_events(feedback_events, subject, exam_date, enrolled_subjects):
        lesson_id = str(ev.get("lesson_id") or ev.get("source_id") or "").strip()
        if not lesson_id:
            continue
        raw_text = str(ev.get("raw_note") or ev.get("text") or "").strip()
        stored_extract = ev.get("lesson_extract")
        if not isinstance(stored_extract, dict):
            extract = {
                "teaching_events": _stage_from_event_fallback(ev),
                "student_risk_signals": [],
                "homework_status": "not_mentioned",
                "homework_related_chapters": [],
                "next_planned_chapters": [],
            }
        else:
            extract = _normalise_extract(stored_extract)
        selected.append(
            {
                "lesson_id": lesson_id,
                "lesson_date": _iso_day(ev.get("occurred_at") or ev.get("lesson_date")),
                "subject": normalize_subject_name(ev["subject"], enrolled_subjects),
                "topic": ev.get("topic") or "",
                "raw_text": raw_text,
                "extract": extract,
                "structured_extract": stored_extract if isinstance(stored_extract, dict) and "knowledge_mastery" in stored_extract else None,
            }
        )
    return sorted(selected, key=lambda item: (item["lesson_date"], item["lesson_id"]))


def build_whitelist_payload(
    *,
    target_paper: dict,
    lesson_summaries: list[dict],
    profile_snapshot: dict | ProfileSnapshot | None = None,
    selected_materials: dict | None = None,
    advisor_note: str = "",
) -> dict:
    """Build model input from the target paper and the server-resolved materials."""
    allowed_paper_keys = {
        "archived_data",
        "exam_date",
        "exam_title",
        "score_mode",
        "total_score",
        "got_score",
        "lost_score",
        "wrong_q_nos",
        "questions",
        "wrong_questions_note",
    }
    clean_paper = {k: v for k, v in target_paper.items() if k in allowed_paper_keys}
    snapshot = None
    if isinstance(profile_snapshot, ProfileSnapshot):
        snapshot = profile_snapshot.model_dump(mode="json")
    elif isinstance(profile_snapshot, dict):
        snapshot = {
            k: profile_snapshot.get(k)
            for k in (
                "overview_summary",
                "habit_risk_tags",
                "baseline_weak_modules",
                "communication_style",
            )
            if k in profile_snapshot
        }
    return {
        "target_paper": clean_paper,
        "lesson_summaries": [
            {
                "lesson_id": item["lesson_id"],
                "lesson_date": item["lesson_date"],
                "subject": item["subject"],
                "raw_text": item["raw_text"],
                "extract": item.get("structured_extract") or item["extract"],
            }
            for item in lesson_summaries
        ],
        "profile_snapshot": snapshot,
        "selected_materials": {
            key: selected_materials[key]
            for key in ("placement_tests", "history_exams", "teaching_plans")
            if selected_materials and key in selected_materials
        },
        "advisor_note": advisor_note,
    }


def resolve_question_stage(
    chapter: str,
    chapter_states: dict[str, dict],
) -> tuple[str, dict | None]:
    """Map a question chapter to its pre-exam highest teaching state bucket."""
    keys = _coarse_chapter_keys(chapter)
    state = next((chapter_states.get(key) for key in keys if chapter_states.get(key)), None)
    if state is None:
        # Handle composite chapter labels like "欧姆定律/电功率" or partial inclusion.
        candidates = [
            st
            for ch_key, st in chapter_states.items()
            if ch_key and any(candidate and (ch_key in candidate or candidate in ch_key) for candidate in keys)
        ]
        if candidates:
            # Take conservative lowest stage if composite mixes taught and untaught chapters.
            if any(c["highest_stage"] == "preview_mentioned" for c in candidates):
                state = min(candidates, key=lambda c: c["rank"])
            else:
                state = max(candidates, key=lambda c: c["rank"])
    if state is None or state["highest_stage"] == "preview_mentioned":
        return "not_taught", state
    if state["highest_stage"] == "reviewed_consolidated":
        return "reviewed", state
    return "just_taught", state
