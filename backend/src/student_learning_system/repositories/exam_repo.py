# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

from ._repo_registry import register as _register
from .common_repo import *


def _exam(row):
    result = as_dict(row)
    if result is not None:
        result["subjects"] = json.loads(result.pop("subjects_json"))
    return result

def exams(session):
    return [
        _exam(row)
        for row in session.scalars(select(db.Exam).order_by(db.Exam.exam_date, db.Exam.id))
    ]

def exam(session, exam_id, *, lock=False):
    return _exam(select_one(session, db.Exam, db.Exam.id == exam_id, lock=lock))

def add_exam(session, exam):
    fields = dict(exam)
    fields["subjects_json"] = encode(fields.pop("subjects"))
    return insert_once(session, db.Exam(**fields))

def update_exam(session, exam):
    row = select_one(session, db.Exam, db.Exam.id == exam["id"], lock=True)
    for key in ("exam_date", "region", "school", "grade", "status"):
        setattr(row, key, exam[key])
    row.subjects_json = encode(exam["subjects"])

def reminder_rules(session):
    return [
        as_dict(row)
        for row in session.scalars(
            select(db.ReminderRule).order_by(db.ReminderRule.offset_days, db.ReminderRule.code)
        )
    ]

def update_reminder_rule(session, rule):
    row = select_one(session, db.ReminderRule, db.ReminderRule.code == rule["code"], lock=True)
    if row is None:
        return False
    row.offset_days, row.enabled = rule["offset_days"], rule["enabled"]
    return True

def submissions(session, student_id=None, *, student_ids=None):
    statement = select(db.ExamSubmission)
    if student_id is not None:
        statement = statement.where(db.ExamSubmission.student_id == student_id)
    if student_ids is not None:
        statement = statement.where(db.ExamSubmission.student_id.in_(student_ids))
    return [as_dict(row) for row in session.scalars(statement)]

def exam_tracking_records(session, student_ids):
    paper = db.ExamPaper
    papers = session.execute(
        select(paper.exam_id, paper.student_id, paper.subject, paper.score, paper.full_score).where(
            paper.student_id.in_(student_ids)
        )
    ).mappings()
    analysis = db.PaperAnalysisReport
    analyzed = session.execute(
        select(analysis.exam_id, analysis.student_id, analysis.subject)
        .where(
            analysis.student_id.in_(student_ids),
            analysis.exam_id.is_not(None),
            (analysis.stage.is_(None) | (analysis.stage != "baseline")),
        )
        .distinct()
    )
    return (
        {(row["exam_id"], row["student_id"], row["subject"]): row for row in papers},
        {tuple(row) for row in analyzed},
    )

def locked_submission(session, key):
    _student_row(session, key[1], lock=True)
    return as_dict(session.get(db.ExamSubmission, key)) or {}

def _paper_view(row):
    record = as_dict(row)
    for field in ("archived_data", "analysis_json", "report_json", "preview_images"):
        if record.get(field):
            record[field] = json.loads(record[field])
    report_id = record["id"]
    base = f"/api/v1/students/{record['student_id']}/paper-analyses/{report_id}"
    record["html_url"] = f"{base}/html"
    record["pdf_available"] = bool(record.pop("pdf_path", None))
    record["pdf_url"] = f"{base}/pdf?download=false" if record["pdf_available"] else None
    record["pdf_download_url"] = f"{base}/pdf?download=true" if record["pdf_available"] else None
    record["preview_images"] = [
        dict(
            page=item["page"],
            width=item.get("width"),
            height=item.get("height"),
            url=f"{base}/pages/{item['page']}.png",
        )
        for item in record.get("preview_images") or []
        if isinstance(item, dict) and item.get("page")
    ]
    record["historical_comparison"] = {"markdown": COMPARISON_NOTICE, "evidence_refs": []}
    record["evidence_refs"] = []
    return record

def paper_asset(session, student_id, analysis_id):
    table = db.PaperAnalysisReport
    return select_one(session, table, table.id == analysis_id, table.student_id == student_id)

def _exam_alignment_view(row):
    if row is None:
        return None
    data = as_dict(row)
    data["result_json"] = json.loads(data["result_json"])
    data["materials_snapshot"] = json.loads(data.get("materials_snapshot") or "{}")
    data["advisor_note"] = data.get("advisor_note") or ""
    data["verified_ok"] = bool(data["verified_ok"])
    base = f"/api/v1/students/{data['student_id']}/exam-alignments/{data['id']}"
    pdf_path = data.pop("pdf_path")
    html = data.pop("report_html")
    data["pdf_available"] = bool(pdf_path or html)
    data["html_url"] = f"{base}/html" if html else None
    data["pdf_url"] = f"{base}/pdf?download=false" if data["pdf_available"] else None
    data["pdf_download_url"] = f"{base}/pdf?download=true" if data["pdf_available"] else None
    data["preview_images"] = [
        dict(
            page=item["page"],
            width=item.get("width"),
            height=item.get("height"),
            url=f"{base}/pages/{item['page']}.png",
        )
        for item in json.loads(data["preview_images"] or "[]")
    ]
    return data

def save_exam_alignment(session, report, assets=None):
    data = {**report, **(assets or {})}
    data["result_json"] = encode(data["result_json"])
    data["preview_images"] = encode(data.get("preview_images") or [])
    return _exam_alignment_view(add(session, db.ExamAlignmentReport, **data))

def exam_alignments(session, student_id):
    table = db.ExamAlignmentReport
    return [
        _exam_alignment_view(row)
        for row in session.scalars(
            select(table)
            .where(table.student_id == student_id)
            .order_by(table.created_at.desc(), table.id.desc())
        )
    ]

def exam_alignment_asset(session, student_id, alignment_id, *, lock=False):
    table = db.ExamAlignmentReport
    return as_dict(
        select_one(
            session, table, table.student_id == student_id, table.id == alignment_id, lock=lock
        )
    )

def exam_alignment(session, student_id, alignment_id):
    table = db.ExamAlignmentReport
    return _exam_alignment_view(
        select_one(session, table, table.student_id == student_id, table.id == alignment_id)
    )

def update_exam_alignment_assets(session, student_id, alignment_id, assets):
    table = db.ExamAlignmentReport
    row = select_one(
        session,
        table,
        table.student_id == student_id,
        table.id == alignment_id,
        lock=True,
    )
    if row is not None:
        row.pdf_path = assets.get("pdf_path")
        row.preview_images = encode(assets.get("preview_images", []))
        session.flush()
    return row

def paper_analysis_reports(session, student_id, *, exam_id=None, subject=None):
    table = db.PaperAnalysisReport
    query = select(table).where(table.student_id == student_id)
    if exam_id is not None:
        query = query.where(table.exam_id == exam_id)
    if subject is not None:
        plain = re.sub(r"^(小学|初中|高中)", "", subject)
        query = query.where(
            table.subject.in_([plain, "初中" + plain, "高中" + plain, "小学" + plain])
        )
    return [
        _paper_view(row)
        for row in session.scalars(query.order_by(table.created_at.desc(), table.id.desc()))
    ]

def save_paper_analysis(session, report, assets=None):
    transient = {"evidence_refs", "html_url", "pdf_available", "pdf_url", "pdf_download_url"}
    data = {key: value for key, value in report.items() if key not in transient}
    if assets:
        data.update(assets)
    for field in (
        "historical_comparison",
        "archived_data",
        "analysis_json",
        "report_json",
        "preview_images",
    ):
        if data.get(field) is not None:
            data[field] = encode(data[field])
    add(session, db.PaperAnalysisReport, **data)
    if report.get("stage") == "baseline" and not report.get("report_json"):
        return _paper_view(session.get(db.PaperAnalysisReport, data["id"]))
    _record_event(
        session,
        data["student_id"],
        data["created_at"][:10],
        data["id"],
        kind="paper_analysis",
        subject=data["subject"],
        text="生成试卷分析报告（待人工确认）",
        summary="生成试卷分析报告（待人工确认）",
        next_action="",
    )
    return _paper_view(session.get(db.PaperAnalysisReport, data["id"]))

def _confirm(session, table, student_id, id_, actor, *criteria):
    row = select_one(
        session, table, table.student_id == student_id, table.id == id_, *criteria, lock=True
    )
    if row is not None and row.status != "confirmed":
        row.status = "confirmed"
        row.confirmed_by = actor
        row.confirmed_at = now()
        session.flush()
    if row is not None and table in (db.PaperAnalysisReport, db.DiagnosticReport):
        text = (
            "生成试卷分析报告（已确认归档）"
            if table is db.PaperAnalysisReport
            else "生成学情诊断报告（已确认基线）"
        )
        for event_row in session.scalars(
            select(db.StudentEvent).where(
                db.StudentEvent.student_id == student_id, db.StudentEvent.source_id == id_
            )
        ):
            event = json.loads(event_row.event)
            _confirmed_event(event, text)
            event_row.event = encode(event)
        session.flush()
    return row

def _confirmed_event(event, text):
    previous = event.get("text")
    if (
        not event.get("summary")
        or event["summary"] == previous
        or event["summary"] in ("生成试卷分析报告（待人工确认）", "生成学情诊断报告（待人工确认）")
    ):
        event["summary"] = text
    event["text"] = text

def confirm_paper_analysis(session, student_id, exam_id, analysis_id, actor):
    table = db.PaperAnalysisReport
    row = _confirm(session, table, student_id, analysis_id, actor, table.exam_id == exam_id)
    if row is None:
        return None
    return next(
        item
        for item in paper_analysis_reports(session, student_id, exam_id=exam_id)
        if item["id"] == analysis_id
    )

def remove_paper_analysis(session, student_id, exam_id, analysis_id):
    table = db.PaperAnalysisReport
    row = select_one(
        session,
        table,
        table.student_id == student_id,
        table.exam_id == exam_id,
        table.id == analysis_id,
        lock=True,
    )
    if row is None:
        return False
    events = db.StudentEvent
    session.execute(
        delete(events).where(events.student_id == student_id, events.source_id == analysis_id)
    )
    session.delete(row)
    return True

def _comparison(row):
    data = as_dict(row)
    if data is None:
        return None
    if data is not None:
        for key in ("analysis_ids", "feedback_source_ids"):
            data[key] = json.loads(data.pop(key + "_json"))
        data["result_json"] = json.loads(data["result_json"])
    return data

def save_paper_comparison(session, student_id, result, mode, actor):
    return _comparison(
        add(
            session,
            db.PaperComparison,
            id="PC-" + uuid4().hex,
            student_id=student_id,
            subject=result["subject"],
            analysis_ids_json=encode([exam["analysis_id"] for exam in result["compared_exams"]]),
            feedback_source_ids_json=encode(
                list(
                    dict.fromkeys(
                        ref["source_id"]
                        for ref in result["evidence_refs"]
                        if ref["source_kind"] in ("feedback", "trial")
                    )
                )
            ),
            result_json=encode(result),
            status="draft",
            mode=mode,
            created_by=actor,
            created_at=now(),
        )
    )

def paper_comparisons(session, student_id, *, subject=None):
    table = db.PaperComparison
    query = select(table).where(table.student_id == student_id)
    if subject is not None:
        query = query.where(table.subject == subject)
    return [
        _comparison(row)
        for row in session.scalars(query.order_by(table.created_at.desc(), table.id.desc()))
    ]

def paper_comparison(session, student_id, comparison_id):
    table = db.PaperComparison
    return _comparison(
        select_one(session, table, table.student_id == student_id, table.id == comparison_id)
    )

def delete_paper_comparison(session, student_id, comparison_id):
    table = db.PaperComparison
    row = select_one(
        session, table, table.student_id == student_id, table.id == comparison_id, lock=True
    )
    if row is None or row.status == "confirmed":
        return False
    session.delete(row)
    return True

def confirm_paper_comparison(session, student_id, comparison_id, actor):
    return _comparison(_confirm(session, db.PaperComparison, student_id, comparison_id, actor))

def save_submission(session, submission):
    _student_row(session, submission["student_id"], lock=True)
    key = tuple(submission[field] for field in ("exam_id", "student_id", "subject"))
    row = session.get(db.ExamSubmission, key)
    if row is None:
        add(session, db.ExamSubmission, **submission)
    else:
        for field, value in submission.items():
            setattr(row, field, value)

def _paper(row):
    data = as_dict(row)
    if data is not None:
        data["questions"] = json.loads(data.pop("questions_json"))
    return data

def exam_paper(session, key):
    return _paper(session.get(db.ExamPaper, key))

def exam_papers(session, student_id):
    return [
        _paper(row)
        for row in session.scalars(
            select(db.ExamPaper).where(db.ExamPaper.student_id == student_id)
        )
    ]

def save_exam_paper(session, key, score, full_score, mode, source, questions, *, timestamp=None):
    _student_row(session, key[1], lock=True)
    stamp = timestamp or now()
    fields = dict(
        score=score,
        full_score=full_score,
        ocr_mode=mode,
        source_name=source,
        questions_json=encode(questions),
        updated_at=stamp,
        parent_report_approved=0,
        approved_by=None,
        approved_at=None,
    )
    row = session.get(db.ExamPaper, key)
    if row is None or timestamp is not None:
        add(session, db.ExamPaper, exam_id=key[0], student_id=key[1], subject=key[2], **fields)
    else:
        for field, value in fields.items():
            setattr(row, field, value)
    if timestamp is None:
        scored = any(q["score"] is not None and q["full_score"] is not None for q in questions)
        sync_paper_submission(
            session,
            key,
            "analyzed" if mode == "manual" and scored else "uploaded",
            score,
            full_score,
            stamp,
        )

def sync_paper_submission(session, key, status, score, full_score, timestamp):
    _student_row(session, key[1], lock=True)
    previous = session.get(db.ExamSubmission, key)
    save_submission(
        session,
        dict(
            exam_id=key[0],
            student_id=key[1],
            subject=key[2],
            status=status,
            score=score,
            full_score=full_score,
            updated_at=timestamp,
            note=previous.note if previous else "",
        ),
    )

def approve_exam_paper(session, key, actor):
    _student_row(session, key[1], lock=True)
    row = session.get(db.ExamPaper, key)
    stamp = now()
    if not row.parent_report_approved:
        row.parent_report_approved, row.approved_by = 1, actor
        row.approved_at, row.updated_at = stamp, stamp
    sync_paper_submission(session, key, "communicated", row.score, row.full_score, stamp)

def pre_exam_plan(session, student_id, subject, exam_date):
    row = session.scalar(
        select(db.LearningPlan)
        .where(
            db.LearningPlan.student_id == student_id,
            db.LearningPlan.subject == subject,
            db.LearningPlan.confirmed_at < exam_date,
        )
        .order_by(db.LearningPlan.confirmed_at.desc(), db.LearningPlan.version.desc())
        .limit(1)
    )
    return as_dict(row)

def pre_exam_archived_evidence(session, student_id, exam_date):
    return [
        (row.kp_code, dict(json.loads(row.evidence_json), occurred_at=row.occurred_at))
        for row in session.scalars(
            select(db.ReviewEvidence).where(
                db.ReviewEvidence.student_id == student_id,
                db.ReviewEvidence.occurred_at < exam_date,
            )
        )
    ]

def _remediation(row):
    data = as_dict(row)
    if data is not None:
        for field in ("schedule_days", "retest_todos"):
            data[field] = json.loads(data.pop(field + "_json"))
    return data

def exam_remediations(session, key):
    return [
        _remediation(row)
        for row in session.scalars(
            select(db.Remediation)
            .where(
                db.Remediation.exam_id == key[0],
                db.Remediation.student_id == key[1],
                db.Remediation.subject == key[2],
            )
            .order_by(db.Remediation.created_at, db.Remediation.id)
        )
    ]

def student_remediations(session, student_id):
    model = db.Remediation
    statement = (
        select(model)
        .where(model.student_id == student_id)
        .order_by(model.status == "mastered", model.updated_at.desc(), model.id)
    )
    return [_remediation(row) for row in session.scalars(statement)]

def remediations(session):
    return [
        _remediation(row)
        for row in session.scalars(select(db.Remediation).order_by(db.Remediation.id))
    ]

def remediation(session, remediation_id):
    return _remediation(
        select_one(
            session,
            db.Remediation,
            db.Remediation.id == remediation_id,
            lock=session.info.get("write", False),
        )
    )

def add_remediation(session, key, question, teacher, days, todos):
    _student_row(session, key[1], lock=True)
    stamp = now()
    row = add(
        session,
        db.Remediation,
        id="REM-" + uuid4().hex,
        student_id=key[1],
        exam_id=key[0],
        subject=key[2],
        q_no=question.q_no,
        kp_code=question.kp_code,
        kp_label=question.kp_label,
        error_reason=question.error_reason,
        assigned_teacher=teacher,
        status="pending",
        schedule_days_json=encode(days),
        retest_todos_json=encode(todos),
        variation_note="",
        created_at=stamp,
        updated_at=stamp,
    )
    return _remediation(row)

def update_remediation(session, remediation_id, status, variation_note, todos):
    row = select_one(session, db.Remediation, db.Remediation.id == remediation_id, lock=True)
    row.status, row.variation_note = status, variation_note
    row.retest_todos_json, row.updated_at = encode(todos), now()
    return _remediation(row)

__repo_exports__ = ['_exam', 'exams', 'exam', 'add_exam', 'update_exam', 'reminder_rules', 'update_reminder_rule', 'submissions', 'exam_tracking_records', 'locked_submission', '_paper_view', 'paper_asset', '_exam_alignment_view', 'save_exam_alignment', 'exam_alignments', 'exam_alignment_asset', 'exam_alignment', 'update_exam_alignment_assets', 'paper_analysis_reports', 'save_paper_analysis', '_confirm', '_confirmed_event', 'confirm_paper_analysis', 'remove_paper_analysis', '_comparison', 'save_paper_comparison', 'paper_comparisons', 'paper_comparison', 'delete_paper_comparison', 'confirm_paper_comparison', 'save_submission', '_paper', 'exam_paper', 'exam_papers', 'save_exam_paper', 'sync_paper_submission', 'approve_exam_paper', 'pre_exam_plan', 'pre_exam_archived_evidence', '_remediation', 'exam_remediations', 'student_remediations', 'remediations', 'remediation', 'add_remediation', 'update_remediation']
_register(globals(), __repo_exports__)
