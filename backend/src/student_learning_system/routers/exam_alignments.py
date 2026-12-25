# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from student_learning_system.agents.exam_alignment.schemas import (
    ExamAlignmentMaterialsResponse,
    ExamAlignmentParentTextInput,
)

from .deps import *  # noqa: F403
from .helpers_exams import _alignment_file, _alignment_input, require_exam

router = APIRouter()
@router.post(ALIGNMENT_PATH + "/uploads")
def upload_alignment_paper(student_id: str, role: CurrentRole, file: UploadFile):
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    raw = file.file.read(10 * 1024 * 1024 + 1)
    if not name or len(raw) > 10 * 1024 * 1024:
        raise BusinessError(422, "INVALID_ALIGNMENT_UPLOAD", "文件名无效或文件超过 10 MB")
    suffix = name.lower().rsplit(".", 1)[-1]
    if suffix not in {"pdf", "jpg", "jpeg", "png", "webp"}:
        raise BusinessError(422, "INVALID_ALIGNMENT_UPLOAD", "仅支持 PDF、JPG、PNG、WebP")
    extracted = ""
    images = []
    if suffix == "pdf":
        try:
            parsed = pdf_processor.extract_pdf_pages(raw, max_pages=20)
            extracted, images = parsed["paper_text"], parsed["images"]
        except ValueError as exc:
            raise BusinessError(422, "INVALID_ALIGNMENT_UPLOAD", str(exc)) from exc
    else:
        try:
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
            images = [f"data:image/{'jpeg' if suffix == 'jpg' else suffix};base64," + base64.b64encode(raw).decode("ascii")]
        except Exception as exc:
            raise BusinessError(422, "INVALID_ALIGNMENT_UPLOAD", "图片无法解析") from exc
    questions = []
    try:
        extraction, _ = llm_gateway.call_json(
                "paper_analysis",
                paper_extractor.PROMPT,
                {"paper": {"source_name": name, "paper_text": extracted, "wrong_notes": ""}, "grade": "", "exam_type": "ongoing", "canonical_kp_names": []},
                PaperExtraction,
                tier="vision" if images else "fast_text",
                images=images or None,
                strict=True,
            )
        questions = [item.model_dump(mode="json") for item in extraction.questions] if extraction else []
        if extraction and not extracted:
            extracted = "；".join(f"{item.q_no} {item.tested_content or item.kp_name}" for item in extraction.questions)
    except Exception as exc:
        raise BusinessError(422, "ALIGNMENT_PAPER_EXTRACTION_FAILED", "试卷解析失败，请重传清晰文件") from exc
    record_id = "EAP-" + uuid.uuid4().hex
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        connection.add(ExamAlignmentUpload(id=record_id, student_id=student_id, filename=name,
            content_type=file.content_type or "application/octet-stream", content=raw,
            extracted_text=extracted, questions_json=domain.encode(questions), created_at=domain.now()))
    return {"id": record_id, "filename": name, "size": len(raw)}
@router.get(ALIGNMENT_PATH + "/materials")
def exam_alignment_materials(
    student_id: str, exam_id: str, subject: str, role: CurrentRole
) -> ExamAlignmentMaterialsResponse:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        exam = require_exam(connection, exam_id)
        subject = diagnostic.normalize_subject_name(subject, profile["subjects"])
        reports = [r for r in domain.diagnostic_reports(connection, student_id) if r.get("is_baseline")]
        papers = [r for r in domain.paper_analysis_reports(connection, student_id) if r.get("exam_id") != exam_id and diagnostic.normalize_subject_name(r.get("subject", ""), profile["subjects"]) == subject]
        cutoff = str(exam["exam_date"])[:10]
        events = alignment_context.eligible_lesson_events(
            domain.events(connection, student_id, include_demo=False), subject, cutoff, profile["subjects"]
        )
        lesson_options = [
            {
                "source_id": event["source_id"],
                "occurred_at": event["occurred_at"],
                "summary": event.get("summary") or event.get("topic") or event.get("text", "")[:120],
            }
            for event in events
        ]
        plan_views = plans_store.exam_plan_materials(connection, student_id)
    return ExamAlignmentMaterialsResponse(
        placement_tests=reports,
        history_exams=papers,
        lesson_summaries=lesson_options,
        teaching_plans=plan_views,
        exam_date=cutoff,
    )
@router.post(ALIGNMENT_PATH + "/generate")
def generate_exam_alignment(
    student_id: str, body: ExamAlignmentGenerateInput, role: CurrentRole
) -> ExamAlignmentReportView:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        body, target_paper = _alignment_input(connection, student_id, body, profile)
        events = alignment_context.eligible_lesson_events(
            domain.events(connection, student_id, include_demo=False),
            body.subject, body.exam_date, profile["subjects"],
        )
        selected = body.selected_materials or {}
        lesson_ids = set(selected.get("lessonSummaryIds", selected.get("lesson_summary_ids", [])))
        if "lessonSummaryIds" in selected or "lesson_summary_ids" in selected:
            events = [event for event in events if event.get("source_id") in lesson_ids or event.get("lesson_id") in lesson_ids]
        placement_ids = {selected.get("placementTestId")} if selected.get("includePlacementTest") else set()
        placement = [item for item in domain.diagnostic_reports(connection, student_id)
                     if item.get("id") in placement_ids and item.get("is_baseline")]
        history_ids = set(selected.get("historyExamIds", []))
        history = [item for item in domain.paper_analysis_reports(connection, student_id)
                   if item.get("id") in history_ids and item.get("exam_id") != body.exam_id]
        plan_ids = set(selected.get("teachingPlanIds", []))
        plan_node_ids = set(selected.get("teachingPlanNodeIds", []))
        plan_rows = []
        for item in plans_store.exam_plan_materials(connection, student_id):
            if {item["id"], item["revision_id"]} & plan_ids:
                plan_rows.append(item)
                continue
            chosen = [
                (node_id, node)
                for node_id, node in zip(item["item_ids"], item["items"], strict=True)
                if node_id in plan_node_ids
            ]
            if chosen:
                plan_rows.append({
                    **item, "items": [node for _, node in chosen],
                    "item_ids": [node_id for node_id, _ in chosen],
                })
        valid_plans = {ref for plan in plan_rows for ref in (plan["id"], plan["revision_id"])}
        valid_nodes = {node_id for plan in plan_rows for node_id in plan["item_ids"]}
        if plan_ids - valid_plans or plan_node_ids - valid_nodes:
            raise BusinessError(422, "STALE_PLAN_MATERIALS", "教学计划材料已更新，请重新选择后生成")
        selected = {**selected,
            "placement_tests": [{"id": item["id"], "date": item.get("created_at"), "summary": item.get("summary_excerpt"), "report_json": item.get("report_json")} for item in placement],
            "history_exams": [{"id": item["id"], "name": item.get("source_name"), "score": item.get("got_score", item.get("score")), "full_score": item.get("total_score", item.get("full_score")), "summary": item.get("report_markdown", "")[:1200]} for item in history],
            "teaching_plans": plan_rows,
            "lesson_summaries": [item for item in events if item.get("source_id") in lesson_ids or item.get("lesson_id") in lesson_ids],
        }
        body = body.model_copy(update={"selected_materials": selected})
        snapshot = next(
            (
                report["report_json"]["profile_snapshot"]
                for report in domain.diagnostic_reports(connection, student_id)
                if (report.get("report_json") or {}).get("profile_snapshot")
            ),
            None,
        )
    try:
        output = alignment_agent.generate(
            body,
            student_name=profile["name"],
            grade=profile["grade"],
            feedback_events=events,
            target_paper=target_paper,
            profile_snapshot=snapshot,
            enrolled_subjects=profile["subjects"],
        )
    except AlignmentScoreError as exc:
        raise BusinessError(422, "INVALID_ALIGNMENT_SCORES", str(exc)) from exc
    if not output.verified_ok:
        raise BusinessError(
            422, "ALIGNMENT_VERIFICATION_FAILED", "；".join(output.verification_issues)
        )

    from student_learning_system.services import exam_alignment_renderer

    alignment_id = "EA-" + uuid.uuid4().hex
    html = exam_alignment_renderer.render_exam_alignment(output, include_staff=False)
    assets = report_pdf_service.generate_report_assets(html, student_id, alignment_id)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        plans_store.lock_student(connection, student_id)
        upload_ids = list(dict.fromkeys(body.custom_paper_file_ids or ([body.custom_paper_file_id] if body.custom_paper_file_id else [])))
        upload_rows = [connection.get(ExamAlignmentUpload, upload_id) for upload_id in upload_ids]
        materials = {**body.selected_materials, "paper_source": body.paper_source,
                     "custom_paper_file_id": body.custom_paper_file_id,
                     "custom_paper_file_ids": upload_ids,
                     "custom_paper_files": [dict(id=row.id, filename=row.filename, size=len(row.content)) for row in upload_rows if row],
                     "custom_paper_name": body.custom_paper_name,
                     "custom_score": body.custom_score,
                     "custom_full_score": body.custom_full_score,
                     "wrong_questions_note": body.wrong_questions_note}
        live = plans_store.exam_plan_materials(connection, student_id)
        live_plan_ids = {ref for plan in live for ref in (plan["id"], plan["revision_id"])}
        live_item_ids = {key for plan in live for key in plan["item_ids"]}
        plans_store.detach_exam_selections(
            materials,
            set(materials.get("teachingPlanIds") or []) - live_plan_ids,
            set(materials.get("teachingPlanNodeIds") or []) - live_item_ids,
        )
        row = domain.save_exam_alignment(
            connection,
            dict(
                id=alignment_id,
                student_id=student_id,
                paper_analysis_id=body.paper_analysis_id,
                exam_id=body.exam_id,
                subject=body.subject,
                exam_date=body.exam_date.isoformat(),
                score_mode=body.score_mode,
                result_json=output.model_dump(mode="json"),
                materials_snapshot=domain.encode(materials),
                advisor_note=body.advisor_note,
                parent_report_text=None,
                report_html=html,
                verified_ok=output.verified_ok,
                mode=output.generation_mode,
                created_by=ACTORS[role],
                created_at=domain.now(),
            ),
            assets,
        )
    return ExamAlignmentReportView.model_validate(row)
@router.get(ALIGNMENT_PATH)
def list_exam_alignments(
    student_id: str, role: CurrentRole, subject: str | None = None
) -> list[ExamAlignmentReportView]:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        rows = domain.exam_alignments(connection, student_id)
    return [
        ExamAlignmentReportView.model_validate(row)
        for row in rows
        if subject is None
        or diagnostic.normalize_subject_name(row["subject"], profile["subjects"])
        == diagnostic.normalize_subject_name(subject, profile["subjects"])
    ]
@router.get(ALIGNMENT_FILES)
def get_exam_alignment(
    student_id: str, alignment_id: str, role: CurrentRole
) -> ExamAlignmentReportView:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        row = domain.exam_alignment(connection, student_id, alignment_id)
        if row is None:
            raise BusinessError(404, "EXAM_ALIGNMENT_NOT_FOUND", "没有该试卷对应分析报告")
        return ExamAlignmentReportView.model_validate(row)
@router.put(ALIGNMENT_FILES + "/parent-text")
def update_exam_alignment_parent_text(
    student_id: str,
    alignment_id: str,
    body: ExamAlignmentParentTextInput,
    role: CurrentRole,
) -> ExamAlignmentReportView:
    value = body.text[:20000]
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        row = connection.get(ExamAlignmentReport, alignment_id)
        if not row or row.student_id != student_id:
            raise BusinessError(404, "EXAM_ALIGNMENT_NOT_FOUND", "没有该考情解读报告")
        row.parent_report_text = value
        html = "<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>家长版考情解读</title><style>body{font-family:Arial,'Microsoft YaHei',sans-serif;line-height:1.8;margin:48px;color:#202938}pre{white-space:pre-wrap;font:inherit}</style><h1>家长版考情解读</h1><pre>" + escape(value) + "</pre></html>"
        row.report_html = html
        assets = report_pdf_service.generate_report_assets(html, student_id, alignment_id)
        domain.update_exam_alignment_assets(connection, student_id, alignment_id, assets)
        connection.flush()
        return ExamAlignmentReportView.model_validate(domain.exam_alignment(connection, student_id, alignment_id))
@router.get(ALIGNMENT_FILES + "/pdf")
def get_exam_alignment_pdf(
    student_id: str, alignment_id: str, role: CurrentRole, download: bool = True
):
    return FileResponse(
        _alignment_file(student_id, alignment_id, role),
        media_type="application/pdf",
        filename=f"试卷对应分析-{alignment_id}.pdf",
        content_disposition_type="attachment" if download else "inline",
    )
@router.get(ALIGNMENT_FILES + "/html", response_class=HTMLResponse)
def get_exam_alignment_html(student_id: str, alignment_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        row = domain.exam_alignment_asset(connection, student_id, alignment_id)
        if row is None or not row.get("verified_ok") or not row.get("report_html"):
            raise BusinessError(404, "EXAM_ALIGNMENT_NOT_FOUND", "没有可用的考情解读报告")
        html = row["report_html"]
    return HTMLResponse(html, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
    })
@router.get(ALIGNMENT_FILES + "/pages/{page_no}.png")
def get_exam_alignment_page(student_id: str, alignment_id: str, page_no: int, role: CurrentRole):
    return FileResponse(
        _alignment_file(student_id, alignment_id, role, page_no), media_type="image/png"
    )
