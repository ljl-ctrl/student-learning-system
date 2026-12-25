"""Build operational filters from the records used by student profiles."""

from collections import defaultdict
from datetime import timedelta

from student_learning_system.models.student_stage import ACTIVE
from student_learning_system.repositories import domain_store as domain
from student_learning_system.services import paper_analysis_service as paper_analysis
from student_learning_system.services.catalog_exam_service import Exam, exam_subjects

RENEWAL_BALANCE = 12


def followup_status(profile, today):
    due = profile.get("next_followup_date")
    if not due:
        return "none"
    if due == today:
        return "today"
    return "overdue" if due < today else "scheduled"


def _missing_feedback(session, student_ids, today, completed_demo_feedback):
    through = today.isoformat()
    since = (today - timedelta(days=29)).isoformat()
    pending = [
        (row["student_id"], row["lesson_id"])
        for row in domain.attendance(session, through, since=since, student_ids=student_ids)
        if row["attendance"] == "present"
    ]
    if not pending:
        return set()
    completed = set(domain.archived_feedback_keys(session, {sid for sid, _ in pending}, through))
    completed.update((sid, "L001") for sid in completed_demo_feedback)
    return {sid for sid, lesson_id in pending if (sid, lesson_id) not in completed}


def _exam_signals(profile, exams, submissions, papers, analyzed, today):
    recent_exam = None
    missing_paper = False
    for exam in exams:
        subjects = exam_subjects(exam, profile)
        if not subjects:
            continue
        triggered = exam.exam_date < today or paper_analysis.core_collection_started(exam, today)
        statuses = {}
        for subject in subjects:
            key = (exam.id, profile["id"], subject)
            submission = submissions.get(key)
            record = submission or papers.get(key, {})
            score = record.get("score")
            saved_status = record.get("status")
            status = paper_analysis.cell_status(
                saved_status,
                has_paper=key in papers and saved_status != "missing",
                has_analysis=key in analyzed,
                has_score=score is not None,
                triggered=triggered,
            )
            statuses[subject] = status
            if status == "missing_paper" and (triggered or exam.exam_date <= today):
                missing_paper = True
        if recent_exam is None and exam.exam_date <= today:
            recent_exam = dict(title=exam.title, exam_date=exam.exam_date, paper_statuses=statuses)
    return recent_exam, missing_paper


def filtered_rows(session, profiles, quick_filter, today, completed_demo_feedback):
    if not profiles:
        return []
    student_ids = {profile["id"] for profile in profiles}
    records = domain.recent_records(session, student_ids)
    balances = defaultdict(list)
    for package in domain.student_packages(session, student_ids=student_ids):
        balances[package["student_id"]].append(
            dict(
                subjects=package["subjects"],
                balance=package["remaining_lessons"],
                unit=package["unit"],
            )
        )
    exams = [Exam.model_validate(row) for row in reversed(domain.exams(session))]
    submissions = {
        (row["exam_id"], row["student_id"], row["subject"]): row
        for row in domain.submissions(session, student_ids=student_ids)
    }
    papers, analyzed = domain.exam_tracking_records(session, student_ids)
    missing_feedback = _missing_feedback(session, student_ids, today, completed_demo_feedback)
    rows = []
    for profile in profiles:
        sid = profile["id"]
        packages = sorted(balances[sid], key=lambda row: row["balance"])
        if quick_filter == "renewal" and (not packages or packages[0]["balance"] > RENEWAL_BALANCE):
            continue
        latest_exam, missing_paper = _exam_signals(
            profile, exams, submissions, papers, analyzed, today
        )
        if quick_filter == "missing" and not (missing_paper or sid in missing_feedback):
            continue
        if quick_filter == "paper" and not missing_paper:
            continue
        if quick_filter == "feedback" and sid not in missing_feedback:
            continue
        stamp, record = records.get(sid, ("", None))
        if profile["stage_at"] and profile["stage_at"] > stamp:
            record = {
                "consulting": "开始咨询",
                "assessed": "完成测评",
                "trial": "安排体验课",
                "enrolled": "确认成交",
                "studying": "查看学习档案",
                "completed": "查看结课档案",
                "lost": "确认流失",
            }.get(profile["stage"])
        rows.append(
            {
                **profile,
                "recent_record": record,
                "lesson_balances": packages if profile["stage"] in ACTIVE else [],
                "recent_exam": latest_exam,
                "missing_paper": missing_paper,
                "missing_feedback": sid in missing_feedback,
            }
        )
    if quick_filter == "renewal":
        rows.sort(key=lambda row: min(p["balance"] for p in balances[row["id"]]))
    return rows
