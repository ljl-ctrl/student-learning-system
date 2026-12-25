# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

from ._repo_registry import register as _register
from .common_repo import *


def _assessment(row):
    return (
        dict(
            json.loads(row.data),
            id=row.id,
            student_id=row.student_id,
            status=row.status,
            updated_at=row.updated_at,
        )
        if row
        else None
    )

def assessment(session, student_id, status):
    return _assessment(
        select_one(
            session,
            db.Assessment,
            db.Assessment.student_id == student_id,
            db.Assessment.status == status,
        )
    )

def assessment_status(session, student_id):
    report = session.scalar(
        select(db.DiagnosticReport.id).where(
            db.DiagnosticReport.student_id == student_id,
            db.DiagnosticReport.report_html != "",
        ).limit(1)
    )
    if report or assessment(session, student_id, "archived"):
        return "completed"
    if assessment(session, student_id, "draft") or session.scalar(
        select(db.PaperAnalysisReport.id).where(
            db.PaperAnalysisReport.student_id == student_id,
            db.PaperAnalysisReport.stage == "baseline",
            db.PaperAnalysisReport.exam_id.is_(None),
        ).limit(1)
    ):
        return "draft"
    return "not_started"

def put_draft(session, student_id, data, timestamp):
    _student_row(session, student_id, lock=True)
    row = select_one(
        session,
        db.Assessment,
        db.Assessment.student_id == student_id,
        db.Assessment.status == "draft",
    )
    if row is None:
        row = add(
            session,
            db.Assessment,
            id=f"AS-{student_id}",
            student_id=student_id,
            status="draft",
            data=encode(data),
            updated_at=timestamp,
        )
    else:
        row.data, row.updated_at = encode(data), timestamp
    return _assessment(row)

def remove_assessment_draft(session, student_id):
    row = select_one(session, db.Assessment, db.Assessment.student_id == student_id,
                     db.Assessment.status == "draft", lock=True)
    if row is not None:
        session.delete(row)
        session.flush()

def baseline(session, student_id):
    row = session.get(db.BaselineSnapshot, student_id)
    return json.loads(row.snapshot) if row else None

def freeze(session, student_id, snapshot, assessment_data):
    row = _student_row(session, student_id, lock=True)
    timestamp = snapshot["frozen_at"]
    add(session, db.BaselineSnapshot, student_id=student_id, snapshot=encode(snapshot))
    put_draft(session, student_id, assessment_data, timestamp)
    draft = select_one(
        session,
        db.Assessment,
        db.Assessment.student_id == student_id,
        db.Assessment.status == "draft",
    )
    draft.status = "archived"
    if row.current_habits is None:
        row.current_habits = encode(assessment_data["habits_personality"])
    if row.habits_updated_at is None:
        row.habits_updated_at = timestamp
    event = dict(
        kind="assessment",
        occurred_at=timestamp,
        source_id=draft.id,
        revision=1,
        text="入学测评已确认归档",
        observations=[],
        next_action="查看入学基线与诊断材料",
        summary=snapshot["reports"]["comprehensive_diagnosis"]["summary"],
        report_refs=list(snapshot["reports"]),
    )
    add(
        session,
        db.StudentEvent,
        source_id=draft.id,
        student_id=student_id,
        occurred_at=timestamp,
        event=encode(event),
    )
    return _assessment(draft)

def consultation(session, student_id, student_status=None):
    row = session.get(db.Consultation, student_id)
    extras = {key: getattr(row, key, None) for key in CONSULTATION_EXTRAS}
    extras["enrollment_status"] = student_status or student(session, student_id)["stage"]
    if row is None:
        return dict(
            course_recommendations=[], open_questions=[], notes="", updated_at=None, **extras
        )
    return dict(
        course_recommendations=json.loads(row.course_recommendations_json),
        open_questions=json.loads(row.open_questions_json),
        notes=row.notes,
        updated_at=row.updated_at,
        **extras,
    )

def put_consultation(session, student_id, data, actor):
    _student_row(session, student_id, lock=True)
    values = dict(updated_by=actor, updated_at=now())
    for key in ("course_recommendations", "open_questions"):
        if key in data:
            values[key + "_json"] = encode(data[key])
    for key in ("notes", *CONSULTATION_EXTRAS):
        if key in data:
            values[key] = data[key]
    row = session.get(db.Consultation, student_id)
    if row is None:
        defaults = dict(course_recommendations_json="[]", open_questions_json="[]", notes="")
        add(session, db.Consultation, student_id=student_id, **(defaults | values))
    else:
        for key, value in values.items():
            setattr(row, key, value)
        session.flush()

def put_diagnostic_report(session, student_id, report, snapshot, actor, created_at, report_id=None):
    report_id = report_id or ("DR-" + uuid4().hex)
    fields = report | {key: encode(report[key]) for key in ("subject_labels", "radar_scores")}
    has_previous_report = session.scalar(
        select(db.DiagnosticReport.id)
        .where(db.DiagnosticReport.student_id == student_id)
        .limit(1)
    ) is not None
    fields["is_baseline"] = bool(report.get("is_baseline")) and not has_previous_report
    if fields.get("report_json") is not None:
        fields["report_json"] = encode(fields["report_json"])
    if fields.get("preview_images") is not None and not isinstance(fields["preview_images"], str):
        fields["preview_images"] = encode(fields["preview_images"])
    row = add(
        session,
        db.DiagnosticReport,
        id=report_id,
        student_id=student_id,
        created_at=created_at,
        created_by=actor,
        input_snapshot=encode(snapshot),
        **fields,
    )
    if report.get("report_html"):
        add(session, db.EnrollmentReport, id=report_id, student_id=student_id,
            html_content=report["report_html"], created_at=created_at)
    event = dict(
        kind="assessment",
        occurred_at=created_at,
        source_id=report_id,
        revision=1,
        text="生成学情诊断报告（待人工确认）",
        summary=report["summary_excerpt"],
        observations=[],
        next_action="人工复核",
    )
    add(
        session,
        db.StudentEvent,
        student_id=student_id,
        source_id=report_id,
        occurred_at=created_at,
        event=encode(event),
    )
    return _diagnostic_report(row)

def _diagnostic_report(row):
    if row is None:
        return None
    data = as_dict(row)
    if data is not None:
        snapshot = json.loads(data.pop("input_snapshot"))
        data.update(snapshot["personality"])
        for key in ("subject_labels", "radar_scores"):
            data[key] = json.loads(data[key])
        from student_learning_system.services import diagnostic_service as diagnostic

        profile = snapshot.get("profile", {})
        assessment = snapshot.get("assessment", {})
        habits, answers = diagnostic.habits_answers(assessment)
        rows = diagnostic.subject_rows(profile, assessment.get("subject_ability", {}))
        if answers or habits:
            color, counts, hint = diagnostic.personality_summary(answers)
            data.update(
                personality_color=color,
                personality_counts=counts,
                personality_hint=hint,
                radar_scores=diagnostic.radar_scores(answers, habits),
            )
        papers = (
            snapshot.get("baseline_papers")
            or assessment.get("subject_ability", {}).get("entrance_papers")
            or []
        )
        if not isinstance(papers, list):
            papers = [papers]
        data["report_details"] = dict(
            profile=profile | {"core_needs": diagnostic.parent_needs(profile, assessment)},
            subjects=rows,
            habits={
                item["label"]: habits.get(item["key"]) for item in diagnostic.CATALOG["habits"]
            },
            baseline_papers=[paper for paper in papers if isinstance(paper, dict)],
            score_rates=[
                dict(
                    subject=row["label"],
                    **{kind: diagnostic.score(row, kind) for kind in ("recent", "usual", "target")},
                )
                for row in rows
            ],
        )
        if data["report_json"] is not None:
            parsed_json = json.loads(data["report_json"])
            data["report_json"] = (
                parsed_json
                if isinstance(parsed_json, dict)
                and "module1_cover" in parsed_json
                and "teacher_brief" not in parsed_json
                else None
            )
        if data["status"] == "confirmed":
            data["needs_human_confirm"] = False
            if data["report_json"] is not None:
                data["report_html"] = (
                    data["report_html"]
                    .replace("<p>内部诊断草稿 · 需人工确认；", "<p>入学诊断报告 · 已人工确认；")
                    .replace("<h3>AI 分析 · 待人工确认</h3>", "<h3>分析 · 已人工确认</h3>")
                )
    preview_rows = []
    if data.get("preview_images"):
        try:
            preview_rows = (
                json.loads(data["preview_images"])
                if isinstance(data["preview_images"], str)
                else data["preview_images"]
            )
        except (TypeError, json.JSONDecodeError):
            preview_rows = []
    report_id = data.get("id")
    student_key = data.get("student_id")
    base = f"/api/v1/students/{student_key}/assessments/diagnostic-reports/{report_id}"
    has_pdf_file = bool(data.get("pdf_path") and os.path.exists(data["pdf_path"]))
    data["pdf_available"] = bool(has_pdf_file or data.get("report_html"))
    data["pdf_url"] = f"{base}/pdf?download=false" if data["pdf_available"] else None
    data["pdf_download_url"] = f"{base}/pdf?download=true" if data["pdf_available"] else None
    data["preview_images"] = [
        {
            "page": item.get("page"),
            "url": f"{base}/pages/{item.get('page')}.png",
            "width": item.get("width"),
            "height": item.get("height"),
        }
        for item in preview_rows
        if isinstance(item, dict) and item.get("page")
    ]
    data.pop("pdf_path", None)
    return data

def _diagnostic_order(statement, student_id):
    table = db.DiagnosticReport
    return statement.where(table.student_id == student_id).order_by(
        table.created_at.desc(), table.id.desc()
    )

def diagnostic_reports(session, student_id):
    return [
        _diagnostic_report(row)
        for row in session.scalars(_diagnostic_order(select(db.DiagnosticReport), student_id))
    ]

def diagnostic_report(session, student_id, report_id):
    table = db.DiagnosticReport
    return _diagnostic_report(
        select_one(session, table, table.id == report_id, table.student_id == student_id)
    )

def remove_diagnostic_report(session, student_id, report_id):
    row = select_one(session, db.DiagnosticReport, db.DiagnosticReport.id == report_id,
                     db.DiagnosticReport.student_id == student_id, lock=True)
    if not row:
        return False
    event = select_one(session, db.StudentEvent, db.StudentEvent.source_id == report_id,
                       db.StudentEvent.student_id == student_id, lock=True)
    if event:
        session.delete(event)
    summary = session.get(db.StudentAISummary, student_id)
    if summary and summary.source_report_id == report_id:
        session.delete(summary)
    session.delete(row)
    session.flush()
    return True

def diagnostic_report_by_id(session, report_id):
    return _diagnostic_report(
        select_one(session, db.DiagnosticReport, db.DiagnosticReport.id == report_id)
    )

def diagnostic_report_asset(session, student_id, report_id):
    return as_dict(
        select_one(
            session,
            db.DiagnosticReport,
            db.DiagnosticReport.id == report_id,
            db.DiagnosticReport.student_id == student_id,
        )
    )

def diagnostic_report_asset_by_id(session, report_id):
    return as_dict(select_one(session, db.DiagnosticReport, db.DiagnosticReport.id == report_id))

def update_diagnostic_assets(session, student_id, report_id, assets):
    row = select_one(
        session,
        db.DiagnosticReport,
        db.DiagnosticReport.id == report_id,
        db.DiagnosticReport.student_id == student_id,
        lock=True,
    )
    if row is None:
        return None
    row.pdf_path = assets.get("pdf_path")
    row.preview_images = encode(assets.get("preview_images", []))
    row.template_version = "v3"
    session.flush()
    return row

def confirm_diagnostic_report(session, student_id, report_id, actor):
    row = _confirm(session, db.DiagnosticReport, student_id, report_id, actor)
    if row is not None and row.report_json:
        from student_learning_system.repositories import profile_phase_c_store

        try:
            with session.begin_nested():
                profile_phase_c_store.sync_diagnostic_summary(
                    session,
                    student_id,
                    report_id,
                    json.loads(row.report_json),
                    created_at=row.created_at,
                    actor=row.created_by,
                    mode=row.mode,
                )
        except SQLAlchemyError:
            logging.getLogger(__name__).warning("Diagnostic confirmation summary sync failed")
    return _diagnostic_report(row)

def latest_diagnostic_summary(session, student_id):
    return session.scalar(
        _diagnostic_order(select(db.DiagnosticReport.summary_excerpt), student_id).limit(1)
    )

def diagnostic_inputs(session, student_id, *, limit=None):
    return [
        json.loads(value)["assessment"]
        for value in session.scalars(
            _diagnostic_order(select(db.DiagnosticReport.input_snapshot), student_id).limit(limit)
        )
    ]

__repo_exports__ = ['_assessment', 'assessment', 'assessment_status', 'put_draft', 'remove_assessment_draft', 'baseline', 'freeze', 'consultation', 'put_consultation', 'put_diagnostic_report', '_diagnostic_report', '_diagnostic_order', 'diagnostic_reports', 'diagnostic_report', 'remove_diagnostic_report', 'diagnostic_report_by_id', 'diagnostic_report_asset', 'diagnostic_report_asset_by_id', 'update_diagnostic_assets', 'confirm_diagnostic_report', 'latest_diagnostic_summary', 'diagnostic_inputs']
_register(globals(), __repo_exports__)
