# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_assessments import _ensure_report_asset, diagnostic_profile
from .helpers_common import Mutation

router = APIRouter()
@router.post(
    API_PREFIX + "/students/{student_id}/assessments/diagnostic-report",
    responses=LLM_ERROR_RESPONSES,
)
def create_diagnostic_report(
    student_id: str, role: CurrentRole, body: DiagnosticInput | None = None,
    idempotency_key: OptionalIdempotencyKey = None,
) -> DiagnosticReportView:
    mutation = Mutation(idempotency_key, "enrollment-report", role, student_id, body=body)
    with domain.connect(DATABASE_NAME) as connection:
        profile = diagnostic_profile(require_student(connection, student_id, role))
        if previous := mutation.replay(connection, DiagnosticReportView):
            return previous
        stored = domain.assessment(connection, student_id, "draft") or domain.assessment(
            connection, student_id, "archived"
        )
        submitted = body.model_dump(exclude_unset=True) if body else {}
        assessment = domain.merge_dimensions(stored, submitted)
        if body and body.habits:
            assessment["habits"] = body.habits
        if body and body.parent_core_needs:
            assessment["questionnaire"]["parent_core_needs"] = body.parent_core_needs
        if submitted_needs := diagnostic.parent_needs({}, submitted):
            assessment["parent_goals"]["core_needs"] = submitted_needs
        elif "core_needs" in submitted.get("parent_goals", {}):
            assessment["parent_goals"]["core_needs"] = None
            assessment["questionnaire"]["parent_core_needs"] = None
        for score_row in diagnostic.subject_rows(profile, assessment["subject_ability"]):
            full = diagnostic.number(score_row.get("max_score"))
            if score_row.get("max_score") not in (None, "") and (full is None or full <= 0):
                raise BusinessError(422, "INVALID_SCORE", "满分须为大于零的有效数值")
            for key in ("recent_score", "target_score", "usual_score"):
                raw_score = score_row.get(key)
                if raw_score not in (None, ""):
                    value = diagnostic.number(raw_score)
                    if value is None or (full is not None and (full <= 0 or value > full)):
                        raise BusinessError(422, "INVALID_SCORE", "成绩须为有效数值并在满分以内")
        draft_updated_at = stored.get("updated_at") if stored and stored.get("status") == "draft" else None
        selected = assessment["subject_ability"].get("entrance_papers") or []
        if not isinstance(selected, list):
            raise BusinessError(422, "INVALID_BASELINE_PAPER", "入学试卷选择格式无效")
        selected_ids = list(dict.fromkeys(item["analysis_id"] for item in selected
                                         if isinstance(item, dict) and isinstance(item.get("analysis_id"), str)))
        available = {paper["id"]: paper for paper in diagnosis_context.baseline_papers(connection, student_id)}
        if any(id_ not in available for id_ in selected_ids):
            raise BusinessError(422, "INVALID_BASELINE_PAPER", "入学试卷已删除或不属于该学生，请重新选择")
        papers = [available[id_] for id_ in selected_ids]
        subjects = {row["subject_key"] for row in diagnostic.subject_rows(profile, assessment["subject_ability"])}
        if any(diagnostic.normalize_subject_name(paper.get("subject"), profile["subjects"]) not in subjects for paper in papers):
            raise BusinessError(422, "INVALID_BASELINE_PAPER", "所选入学试卷与本次测评科目不一致")
    created_at = domain.now()
    result, personality = diagnosis_agent.generate(
        profile, assessment, created_at, papers, strict=True
    )
    report_id = "DR-" + uuid.uuid4().hex
    if result.get("report_html"):
        try:
            assets = report_pdf_service.generate_report_assets(result["report_html"], student_id, report_id)
            result.update(assets)
        except report_pdf_service.AssetError:
            logging.getLogger(__name__).warning("HTML report generated; PDF assets unavailable")
        result["template_version"] = "v3"
    if not result.get("report_html"):
        raise BusinessError(502, "EMPTY_REPORT", "未生成完整入学测评报告")
    needs = diagnostic.parent_needs({}, assessment)
    habits, answers = diagnostic.habits_answers(assessment)
    observation = diagnostic.canonical_habits(assessment["habits_personality"])
    observation.update(habits=habits, answers=answers)
    report_data = phase_c._compact({
        "最新入学测评报告": phase_c.report_evidence(result),
        "实际成绩": phase_c.score_evidence(phase_c.apply_baseline_paper_scores(
            phase_c.aggregate_scores({"id": student_id, **profile}, [assessment], []), papers
        )),
        "家长诉求": needs,
    })
    overview_summary = (result.get("report_json") or {}).get("overview_summary")
    summary = phase_c.parse_summary(domain.encode(overview_summary)) if overview_summary else None
    if summary:
        text = summary.model_copy(update={"source_label": "基于入学测评报告生成"}).model_dump_json()
        mode = result["mode"]
    else:
        text, mode = phase_c.generate_summary(
            report_data, grade=profile["grade"], source_label="基于入学测评报告生成"
        )
    with domain.connect(DATABASE_NAME, write=True) as connection:
        current = require_student(connection, student_id, role)
        if previous := mutation.replay(connection, DiagnosticReportView):
            return previous
        if any(key in submitted.get("parent_goals", {}) for key in ("core_needs",)) or any(
            key in submitted.get("questionnaire", {}) for key in ("parent_core_needs", "parent_expectations")
        ) or needs:
            domain.update_student_profile(connection, student_id, {"core_needs": needs.strip() if needs else None})
        if phase_c._compact(observation) or "habits_personality" in submitted:
            current_observations = diagnostic.canonical_habits(domain.habits(connection, student_id))
            current_observations.update(observation)
            domain.put_habits(connection, student_id, phase_c._compact(current_observations), domain.now())
        row = domain.put_diagnostic_report(
            connection, student_id, result,
            dict(profile=profile, assessment=assessment, personality=personality, baseline_papers=papers),
            ACTORS[role], created_at, report_id=report_id,
        )
        count, latest, _ = phase_c_store.source_stats(connection, student_id)
        phase_c_store.save_summary(
            connection, student_id, summary_text=text, mode=mode, generated_at=created_at,
            generated_by=ACTORS[role], source_record_count=count, source_latest_at=latest,
            source_report_id=report_id, source_kind="diagnosis",
        )
        if current["stage"] == "consulting":
            domain.move_student(connection, current, "assessed", ACTORS[role])
        current_draft = domain.assessment(connection, student_id, "draft")
        if current_draft and current_draft["updated_at"] == draft_updated_at:
            domain.remove_assessment_draft(connection, student_id)
        return mutation.finish(connection, DiagnosticReportView.model_validate(row))
@router.post(API_PREFIX + "/students/{student_id}/assessments/diagnostic-reports/{report_id}/confirm")
def confirm_diagnostic_report(
    student_id: str, report_id: str, role: CurrentRole
) -> DiagnosticReportView:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        row = domain.confirm_diagnostic_report(connection, student_id, report_id, ACTORS[role])
        if row is None:
            raise BusinessError(404, "DIAGNOSTIC_REPORT_NOT_FOUND", "没有该学情诊断报告")
        return DiagnosticReportView.model_validate(row)
@router.get(API_PREFIX + "/students/{student_id}/assessments/diagnostic-reports")
def list_diagnostic_reports(student_id: str, role: CurrentRole) -> list[DiagnosticReportView]:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        return [
            DiagnosticReportView.model_validate(row)
            for row in domain.diagnostic_reports(connection, student_id)
        ]
@router.get(API_PREFIX + "/students/{student_id}/assessments/diagnostic-reports/{report_id}")
def get_diagnostic_report(
    student_id: str, report_id: str, role: CurrentRole
) -> DiagnosticReportView:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        row = domain.diagnostic_report(connection, student_id, report_id)
        if row is None:
            raise BusinessError(404, "DIAGNOSTIC_REPORT_NOT_FOUND", "没有该学情诊断报告")
        return DiagnosticReportView.model_validate(row)
@router.delete(API_PREFIX + "/students/{student_id}/assessments/diagnostic-reports/{report_id}", status_code=204)
def delete_diagnostic_report(student_id: str, report_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        if not domain.remove_diagnostic_report(connection, student_id, report_id):
            raise BusinessError(404, "DIAGNOSTIC_REPORT_NOT_FOUND", "没有该学情诊断报告")
    return Response(status_code=204)
@router.get(API_PREFIX + "/students/{student_id}/assessments/diagnostic-reports/{report_id}/pdf")
def get_diagnostic_report_pdf(
    student_id: str, report_id: str, role: CurrentRole, download: bool = Query(True)
):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        record = _ensure_report_asset(connection, student_id, report_id, role)
    filename = f"学情诊断报告-{report_id}.pdf"
    disposition = "attachment" if download else "inline"
    return FileResponse(
        record["pdf_path"],
        media_type="application/pdf",
        headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}"},
    )
@router.get(
    API_PREFIX
    + "/students/{student_id}/assessments/diagnostic-reports/{report_id}/pages/{page_no}.png"
)
def get_diagnostic_report_page(student_id: str, report_id: str, page_no: int, role: CurrentRole):
    if page_no < 1:
        raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "报告页码不存在")
    with domain.connect(DATABASE_NAME, write=True) as connection:
        _ensure_report_asset(connection, student_id, report_id, role)
    path = report_pdf_service.asset_directory(student_id, report_id) / f"page_{page_no}.png"
    if not path.is_file() or path.resolve().parent != path.parent:
        raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "报告预览页不存在")
    return FileResponse(path, media_type="image/png")
@router.get("/api/reports/{report_id}/pdf")
def get_report_pdf_alias(report_id: str, role: CurrentRole, download: bool = Query(True)):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        record = domain.diagnostic_report_asset_by_id(connection, report_id)
        if record is None:
            raise BusinessError(404, "DIAGNOSTIC_REPORT_NOT_FOUND", "没有该学情诊断报告")
        record = _ensure_report_asset(connection, record["student_id"], report_id, role)
    filename = f"学情诊断报告-{report_id}.pdf"
    disposition = "attachment" if download else "inline"
    return FileResponse(
        record["pdf_path"],
        media_type="application/pdf",
        headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}"},
    )
@router.get("/api/reports/{report_id}/pages/{page_no}.png")
def get_report_page_alias(report_id: str, page_no: int, role: CurrentRole):
    if page_no < 1:
        raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "报告页码不存在")
    with domain.connect(DATABASE_NAME, write=True) as connection:
        record = domain.diagnostic_report_asset_by_id(connection, report_id)
        if record is None:
            raise BusinessError(404, "DIAGNOSTIC_REPORT_NOT_FOUND", "没有该学情诊断报告")
        record = _ensure_report_asset(connection, record["student_id"], report_id, role)
    path = (
        report_pdf_service.asset_directory(record["student_id"], report_id) / f"page_{page_no}.png"
    )
    if not path.is_file() or path.resolve().parent != path.parent:
        raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "报告预览页不存在")
    return FileResponse(path, media_type="image/png")
