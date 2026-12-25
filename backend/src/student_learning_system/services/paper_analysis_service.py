import re
from collections import defaultdict
from datetime import date

from student_learning_system.repositories import domain_store as domain
from student_learning_system.schemas.exam import (
    ExamCell,
    ExamMatrixRow,
    ExamTodo,
    StudentExamMatrix,
)
from student_learning_system.services.catalog_exam_service import Exam, exam_subjects
from student_learning_system.services.diagnostic_service import normalize_subject_name

CORE_MONTHS = {"midterm_1": 11, "final_1": 1, "midterm_2": 4, "final_2": 6}


def _triggered(exam, today, trigger_month):
    year_match = re.fullmatch(r"(\d{4})\s*[-–/]\s*(\d{4})", exam.academic_year)
    trigger_year = (
        int(year_match[1 if trigger_month == 11 else 2]) if year_match else exam.exam_date.year
    )
    trigger = date(trigger_year, trigger_month, 1)
    return today >= min(trigger, exam.exam_date)


def core_collection_started(exam, today):
    month = CORE_MONTHS.get(exam.exam_type)
    return month is not None and _triggered(exam, today, month)


def cell_status(saved, *, has_paper, has_analysis, has_score, triggered):
    if saved == "not_taken":
        return "not_taken"
    if has_analysis or saved in ("analyzed", "communicated"):
        return "analyzed"
    if has_paper or saved == "uploaded":
        return "uploaded"
    if saved == "missing" or has_score or triggered:
        return "missing_paper"
    return "not_started"


def cell(subject, submission, reports, paper=None, *, triggered=False):
    reports = [report for report in reports if report.get("stage") != "baseline"]
    latest = reports[0] if reports else {}
    confirmed = next((r for r in reports if r.get("status") == "confirmed"), {})
    summary = confirmed.get("archived_data") or {}
    saved = submission.get("status")
    has_paper = bool(
        paper
        or saved in ("uploaded", "communicated")
        or any(r["paper_text"] or r.get("report_json") for r in reports)
    )
    if saved == "not_taken":
        score = full_score = None
    else:
        source = submission if submission.get("score") is not None else (paper or submission)
        score, full_score = source.get("score"), source.get("full_score")
    return ExamCell(
        subject=subject,
        status=cell_status(
            saved,
            has_paper=has_paper,
            has_analysis=bool(reports),
            has_score=score is not None,
            triggered=triggered,
        ),
        score=score,
        full_score=full_score,
        has_paper=has_paper,
        difficulty=summary.get("difficulty"),
        weak_points=summary.get("weak_points", []),
        analysis_count=len(reports),
        latest_analysis_id=latest.get("id"),
        latest_report_at=latest.get("created_at"),
        note=submission.get("note", ""),
    )


def matrix(connection, profile, today):
    student_id = profile["id"]
    submissions = {
        (row["exam_id"], row["subject"]): row for row in domain.submissions(connection, student_id)
    }
    papers = {
        (row["exam_id"], row["subject"]): row for row in domain.exam_papers(connection, student_id)
    }
    reports = defaultdict(list)
    exams = domain.exams(connection)
    subjects_by_exam = {row["id"]: row["subjects"] for row in exams}
    for record in domain.paper_analysis_reports(connection, student_id):
        if record.get("stage") != "baseline":
            key = normalize_subject_name(
                record["subject"], subjects_by_exam.get(record["exam_id"], [])
            )
            reports[record["exam_id"], key].append(record)
    rows, pending = [], []
    for record in exams:
        exam = Exam.model_validate(record)
        # Any student can submit a paper. Only the regular roster receives automatic reminders.
        roster = exam_subjects(exam, profile)
        matches = exam.grade == profile["grade"] and (
            not exam.school or exam.school == profile["school"]
        )
        subjects = [
            subject
            for subject in exam.subjects
            if matches
            or (exam.id, subject) in submissions
            or (exam.id, subject) in papers
            or (exam.id, subject) in reports
        ]
        if not subjects:
            continue
        is_core = exam.exam_type in CORE_MONTHS
        month = CORE_MONTHS.get(exam.exam_type, exam.exam_date.month)
        triggered = core_collection_started(exam, today)
        cells = {}
        for subject in subjects:
            key = exam.id, subject
            cells[subject] = cell(
                subject,
                submissions.get(key, {}),
                reports[key],
                papers.get(key),
                triggered=triggered and subject in roster,
            )
        missing = [subject for subject, item in cells.items() if item.status == "missing_paper"]
        common = dict(exam_id=exam.id, title=exam.title, trigger_month=month)
        rows.append(
            ExamMatrixRow(
                **common,
                exam_type=exam.exam_type,
                exam_date=exam.exam_date,
                is_core=is_core,
                cells=cells,
            )
        )
        if missing:
            pending.append(
                ExamTodo(
                    **common,
                    missing_subjects=missing,
                    reason="核心考试已进入收卷窗口" if triggered else "已登记待补试卷",
                )
            )
    return StudentExamMatrix(student_id=student_id, today=today, rows=rows, pending_todos=pending)
