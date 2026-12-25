# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import Mutation
from .helpers_exams import (
    _paper_input,
    _paper_record,
    _save_paper,
    classroom_receipt,
    exam_review_context,
    prepare_pdf,
    record_subject,
    require_exam,
    require_matrix_subject,
)

router = APIRouter()
@router.put(REVIEW_PATH + "/subject-record")
def put_subject_record(
    student_id: str, exam_id: str, body: SubjectRecordInput, role: CurrentRole
) -> ExamCell:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        exam = require_exam(connection, exam_id)
        require_matrix_subject(exam, body.subject)
        key = (exam_id, student_id, body.subject)
        status = "missing" if body.status == "missing_paper" else body.status
        submission = record_subject(connection, key, body, status)
        reports = domain.paper_analysis_reports(
            connection, student_id, exam_id=exam_id, subject=body.subject
        )
        return paper_analysis.cell(
            body.subject, submission, reports, domain.exam_paper(connection, key)
        )
@router.post(REVIEW_PATH + "/paper-analysis", responses=PAPER_RESPONSES)
def create_paper_analysis(
    student_id: str, exam_id: str, body: PaperAnalysisInput, role: CurrentRole, request: Request
) -> PaperAnalysis:
    return _paper_response(student_id, exam_id, body, role, request)
@router.post(REVIEW_PATH + "/paper-analyses/{analysis_id}/confirm")
def confirm_paper_analysis(
    student_id: str, exam_id: str, analysis_id: str, role: CurrentRole
) -> PaperAnalysis:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        require_exam(connection, exam_id)
        row = domain.confirm_paper_analysis(
            connection, student_id, exam_id, analysis_id, ACTORS[role]
        )
        if row is None:
            raise BusinessError(404, "PAPER_ANALYSIS_NOT_FOUND", "没有该试卷分析")
        return PaperAnalysis.model_validate(row)
@router.delete(REVIEW_PATH + "/paper-analyses/{analysis_id}", status_code=204)
def delete_paper_analysis(student_id: str, exam_id: str, analysis_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        require_exam(connection, exam_id)
        if not domain.remove_paper_analysis(connection, student_id, exam_id, analysis_id):
            raise BusinessError(404, "PAPER_ANALYSIS_NOT_FOUND", "没有该试卷分析")
    return Response(status_code=204)
@router.get(REVIEW_PATH + "/paper-analyses")
def list_paper_analyses(
    student_id: str,
    exam_id: str,
    role: CurrentRole,
    subject: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
) -> PaperAnalyses:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        require_exam(connection, exam_id)
        return PaperAnalyses(
            items=domain.paper_analysis_reports(
                connection, student_id, exam_id=exam_id, subject=subject
            )
        )
@router.get(REVIEW_PATH, description="读取试卷、考前证据与三份独立受众报告。")
def get_exam_review(
    student_id: str, exam_id: str, role: CurrentRole, subject: review.SubjectName | None = None
) -> review.ExamReview:
    receipt = classroom_receipt(student_id)
    with domain.connect(DATABASE_NAME) as connection:
        exam, profile, key = exam_review_context(connection, student_id, exam_id, subject)
        return exam_review_view(connection, exam, profile, key, receipt)
@router.post(
    REVIEW_PATH + "/import",
    description="本地模拟 OCR，替换同一考生、考试与科目的试卷草稿并撤回原审核状态。",
)
def import_exam_paper(
    student_id: str,
    exam_id: str,
    body: review.ImportInput,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> review.PaperImportResult:
    mutation = Mutation(idempotency_key, "import-exam", role, student_id, exam_id, body=body)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if previous := mutation.replay(connection, review.PaperImportResult):
            return previous
        _, profile, key = exam_review_context(connection, student_id, exam_id, body.subject)
        draft = review.simulate_paper_import(body.source_name, body.subject, profile["grade"])
        draft.score, draft.full_score = body.score, body.full_score
        domain.save_exam_paper(
            connection,
            key,
            draft.score,
            draft.full_score,
            draft.mode,
            draft.source_name,
            [question.model_dump() for question in draft.questions],
        )
        return mutation.finish(connection, draft)
@router.put(
    REVIEW_PATH + "/questions",
    description="保存完整题目列表，重新生成复盘，并撤回原家长报告审核状态。",
)
def put_exam_questions(
    student_id: str, exam_id: str, body: review.QuestionsInput, role: CurrentRole
) -> review.ExamReview:
    receipt = classroom_receipt(student_id)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        exam, profile, key = exam_review_context(connection, student_id, exam_id, body.subject)
        previous = domain.exam_paper(connection, key)
        score = (
            body.score
            if "score" in body.model_fields_set or previous is None
            else previous["score"]
        )
        full_score = (
            body.full_score
            if body.full_score is not None
            else previous["full_score"]
            if previous
            else 100
        )
        if score is not None and score > full_score:
            raise BusinessError(422, "INVALID_INPUT", "卷面得分不能大于满分")
        # Preserve existing evidence links when a teacher corrects a score.
        previous_codes = (
            {str(item["q_no"]): item.get("kp_code", "") for item in previous["questions"]}
            if previous
            else {}
        )
        questions = [
            dict(item.model_dump(), kp_code=previous_codes.get(item.q_no, ""))
            for item in body.questions
        ]
        domain.save_exam_paper(
            connection,
            key,
            score,
            full_score,
            "manual",
            previous["source_name"] if previous else "人工录入",
            questions,
        )
        return exam_review_view(connection, exam, profile, key, receipt)
@router.post(
    REVIEW_PATH + "/approve-parent-report", description="审核通过当前家长版报告，仅返回脱敏模型。"
)
def approve_parent_report(
    student_id: str,
    exam_id: str,
    role: CurrentRole,
    body: review.SubjectInput | None = None,
    idempotency_key: OptionalIdempotencyKey = None,
) -> review.ParentAnalysisReport:
    body = body or review.SubjectInput()
    mutation = Mutation(
        idempotency_key, "approve-parent-report", role, student_id, exam_id, body=body
    )
    receipt = classroom_receipt(student_id)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if previous := mutation.replay(connection, review.ParentAnalysisReport):
            return previous
        exam, _, key = exam_review_context(connection, student_id, exam_id, body.subject)
        questions = reviewed_questions(connection, require_paper(connection, key), exam, receipt)
        report = review.build_parent_report(questions, approved=True)
        if not report.approved_items:
            raise BusinessError(422, "NO_APPROVED_ITEMS", "至少选择一道已核分题目后再审核")
        domain.approve_exam_paper(connection, key, ACTORS[role])
        return mutation.finish(connection, report)
@router.post(
    REVIEW_PATH + "/remediations", status_code=201, description="分派错题并生成三个间隔复测待办。"
)
def assign_exam_remediation(
    student_id: str,
    exam_id: str,
    body: review.AssignRemediation,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> review.Remediation:
    mutation = Mutation(idempotency_key, "assign-remediation", role, student_id, exam_id, body=body)
    receipt = classroom_receipt(student_id)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if previous := mutation.replay(connection, review.Remediation):
            return previous
        exam, _, key = exam_review_context(connection, student_id, exam_id, body.subject)
        questions = reviewed_questions(connection, require_paper(connection, key), exam, receipt)
        item = next((question for question in questions if question.q_no == body.q_no), None)
        if item is None:
            raise BusinessError(404, "QUESTION_NOT_FOUND", "没有该题目")
        if item.scoring_status == "pending_score":
            raise BusinessError(409, "QUESTION_PENDING_SCORE", "未核分题目不可分派补救")
        if item.error_reason is None:
            raise BusinessError(409, "QUESTION_NOT_INCORRECT", "只可分派有失分原因的题目")
        if not body.force and any(
            task["q_no"] == item.q_no and task["status"] != "mastered"
            for task in domain.exam_remediations(connection, key)
        ):
            raise BusinessError(409, "DUPLICATE_REMEDIATION", "此题已有未闭环补救任务")
        task = domain.add_remediation(
            connection,
            key,
            item,
            body.assigned_teacher,
            body.schedule_days,
            review.retest_todos(DEMO_DAY, body.schedule_days),
        )
        return mutation.finish(connection, review.Remediation.model_validate(task))
def _render_paper(profile, exam_id, body, role, generated):
    report = _paper_record(profile, exam_id, body, role, generated)
    html = paper_renderer.render(report.report_json, profile["name"], report.created_at.isoformat())
    assets = report_pdf_service.generate_report_assets(html, report.student_id, report.id)
    return report, assets
def _paper_response(student_id, exam_id, body, role, request):
    profile, exam, body = _paper_input(student_id, exam_id, body, role)

    async def stream(emit):
        await emit(
            "stage", "正在提取试卷高清图像与文本…" if body.pdf_base64 else "正在读取试卷与老师标注…"
        )
        prepared, _ = await asyncio.to_thread(prepare_pdf, body)
        await emit("stage", "正在识别试卷，请稍候…")
        generated = await paper_agent.generate_stream(prepared, exam, profile["grade"], emit)
        await emit("stage", "正在生成 A4 报告与逐页高清预览…")
        report, assets = await asyncio.to_thread(
            _render_paper, profile, exam_id, prepared, role, generated
        )
        if await request.is_disconnected():
            raise asyncio.CancelledError
        return await asyncio.to_thread(_save_paper, report, assets, exam, role)

    if "text/event-stream" in request.headers.get("accept", ""):
        return event_stream(
            stream, (BusinessError, LLMGatewayError, PaperError, report_pdf_service.AssetError)
        )
    prepared, _ = prepare_pdf(body)
    try:
        generated = paper_agent.generate(prepared, exam, profile["grade"])
        report, assets = _render_paper(profile, exam_id, prepared, role, generated)
    except PaperError as exc:
        raise BusinessError(502, "INVALID_PAPER_REPORT", str(exc)) from exc
    return _save_paper(report, assets, exam, role)
def require_paper(connection, key):
    paper = domain.exam_paper(connection, key)
    if paper is None:
        raise BusinessError(404, "EXAM_PAPER_NOT_FOUND", "该科目尚未导入试卷")
    return paper
def reviewed_questions(connection, paper, exam, receipt):
    known_lesson = (
        receipt is not None and receipt.lesson_id == "L001" and paper["subject"] == SUBJECT
    )
    return review.review_questions(
        connection,
        paper,
        exam,
        receipt=receipt,
        lesson_at=datetime.fromisoformat(LESSON_OCCURRED_AT) if known_lesson else None,
        attendance=ATTENDANCE.get(paper["student_id"]) if known_lesson else None,
    )
def exam_review_view(connection, exam, profile, key, receipt):
    paper = require_paper(connection, key)
    questions = reviewed_questions(connection, paper, exam, receipt)
    approved = bool(paper["parent_report_approved"])
    return review.ExamReview(
        exam=exam,
        student={field: profile[field] for field in review.ReviewStudent.model_fields},
        subject=paper["subject"],
        score=paper["score"],
        full_score=paper["full_score"],
        ocr_mode=paper["ocr_mode"],
        source_name=paper["source_name"],
        questions=questions,
        reports=review.build_reports(questions, approved, DEMO_DAY),
        parent_report_approved=approved,
        remediations=domain.exam_remediations(connection, key),
        available_reasons=list(review.ERROR_REASONS),
    )
