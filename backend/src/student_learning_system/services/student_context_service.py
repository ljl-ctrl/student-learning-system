"""Read-only aggregation of student evidence for shared agent consumption."""

from datetime import date

from student_learning_system.models.student_stage import ACTIVE
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories.feedback_store import student_feedback

_PROFILE_FIELDS = (
    "id",
    "name",
    "grade",
    "school",
    "campus",
    "subjects",
    "stage",
    "core_needs",
    "textbook",
)
_DIAGNOSTIC_FIELDS = (
    "id",
    "created_at",
    "subject_labels",
    "summary_excerpt",
    "personality_color",
    "radar_scores",
)


def _date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _entry_date(profile):
    dates = [
        _date(change.get("at"))
        for change in profile.get("stage_history", [])
        if change.get("target") == "enrolled"
    ]
    known = [day for day in dates if day is not None]
    if known:
        return min(known)
    if profile.get("stage") in ACTIVE:
        return _date(profile.get("stage_at"))
    return None


def _paper_stage(record, profile, entry_date):
    explicit = record.get("stage") or (record.get("archived_data") or {}).get("stage")
    if explicit == "ongoing" and not record.get("analysis_json"):
        # Legacy rows may have received the ORM default; retain date-based classification.
        explicit = (record.get("archived_data") or {}).get("stage")
    if explicit in ("baseline", "ongoing"):
        return explicit
    if record.get("is_baseline") == 1:
        return "baseline"
    exam_date = _date(record.get("exam_date"))
    if entry_date is not None and exam_date is not None:
        # Date-only exams on the enrollment day cannot prove post-enrollment timing.
        if exam_date < entry_date:
            return "baseline"
        if exam_date > entry_date:
            return "ongoing"
        return "unclassified"
    if profile.get("stage") in ("consulting", "assessed", "planned", "trial"):
        return "baseline"
    return "unclassified"


def _exam_records(connection, profile, subject):
    student_id = profile["id"]
    exams = {exam["id"]: exam for exam in domain.exams(connection)}
    reports = domain.paper_analysis_reports(connection, student_id, subject=subject)
    analyzed = {(row["exam_id"], row["subject"]) for row in reports}
    papers = {
        (row["exam_id"], row["subject"]): row for row in domain.exam_papers(connection, student_id)
    }
    submissions = {
        (row["exam_id"], row["subject"]): row
        for row in domain.submissions(connection, student_id)
        if row["status"] in ("uploaded", "analyzed", "communicated")
        or (row["status"] != "not_taken" and row.get("score") is not None)
    }
    records = list(reports)
    for key in sorted((papers.keys() | submissions.keys()) - analyzed):
        if subject is None or key[1] == subject:
            records.append({**papers.get(key, {}), **submissions.get(key, {})})
    entry = _entry_date(profile)
    groups = {"baseline_papers": [], "ongoing_papers": [], "unclassified_papers": []}
    for record in records:
        exam = exams.get(record["exam_id"], {})
        item = dict(
            record,
            exam_date=exam.get("exam_date") or record.get("exam_date"),
            exam_title=exam.get("title"),
            exam_type=exam.get("exam_type"),
        )
        stage = _paper_stage(item, profile, entry)
        item["stage"] = stage
        groups[f"{stage}_papers"].append(item)
    for group in groups.values():
        group.sort(
            key=lambda row: (
                row["exam_date"] or "",
                row["exam_id"] or "",
                row["subject"],
                row.get("created_at", ""),
                row.get("id", ""),
            )
        )
    return groups


def _feedback_events(connection, student_id, subject):
    events = domain.events(connection, student_id, include_demo=False)
    receipt = student_feedback(connection, student_id)
    if receipt and not any(event["source_id"] == receipt["id"] for event in events):
        events.append(
            dict(
                receipt,
                kind="feedback",
                source_id=receipt["id"],
                occurred_at=receipt.get("occurred_at") or receipt["created_at"],
                subject=receipt.get("subject") or domain.SUBJECT,
            )
        )
    result = []
    for event in events:
        if event["kind"] not in ("feedback", "trial"):
            continue
        event_subject = event.get("subject")
        if subject is not None and event_subject not in (subject, None, ""):
            continue
        item = dict(
            kind=event["kind"],
            source_id=event["source_id"],
            occurred_at=event["occurred_at"],
            subject=event_subject or None,
            raw_note=event.get("raw_note")
            or event.get("raw")
            or event.get("text")
            or event.get("content"),
            internal_evidence=event.get("internal_evidence"),
            ai_analysis=event.get("ai_analysis"),
        )
        if "structured_tags" in event:
            item["structured_tags"] = event["structured_tags"]
        if event.get("status"):
            item["status"] = event["status"]
        result.append(item)
    return sorted(result, key=lambda row: (row["occurred_at"], row["source_id"]))


def _plans(connection, student_id, subject, exams):
    plans = [
        plan
        for plan in domain.plans(connection, student_id)
        if subject is None or plan["subject"] == subject
    ]
    current = next((plan for plan in plans if plan["status"] == "confirmed"), None)
    pre_exam = []
    seen = set()
    for paper in exams["ongoing_papers"]:
        key = (paper["exam_id"], paper["subject"])
        cutoff = paper["exam_date"]
        if key in seen or not cutoff:
            continue
        seen.add(key)
        candidates = [
            plan
            for plan in plans
            if plan["subject"] == key[1]
            and plan.get("confirmed_at")
            and plan["confirmed_at"][:10] < cutoff
        ]
        if candidates:
            plan = max(candidates, key=lambda row: (row["confirmed_at"], row["version"]))
            pre_exam.append(dict(plan, exam_id=key[0], exam_date=cutoff))
    return dict(current_plan=current, pre_exam_plans=pre_exam)


def build_student_context(connection, student_id, *, subject=None, include_events=True):
    """Return independent baseline, current habits and exam evidence.

    Missing students return None. Uncertain legacy exam dates remain unclassified;
    report upload dates are never used as examination or enrollment dates.
    The archived snapshot remains intact even when a subject is selected.
    """
    profile = domain.student(connection, student_id)
    if profile is None:
        return None
    baseline_reports = [
        dict({key: report.get(key) for key in _DIAGNOSTIC_FIELDS}, is_baseline=True)
        for report in domain.diagnostic_reports(connection, student_id)
        if report["is_baseline"] and (subject is None or subject in report["subject_labels"])
    ]
    exams = _exam_records(connection, profile, subject)
    return dict(
        student={key: profile.get(key) for key in _PROFILE_FIELDS},
        baseline=dict(
            baseline_snapshot=domain.baseline(connection, student_id),
            diagnostic_reports=baseline_reports,
        ),
        current_habits=domain.habits(connection, student_id),
        exams=exams,
        feedback_events=_feedback_events(connection, student_id, subject) if include_events else [],
        plans=_plans(connection, student_id, subject, exams),
    )
