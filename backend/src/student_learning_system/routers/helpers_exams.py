# Domain-specific route helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403
from .helpers_common import scoped_students


def _alignment_file(student_id, alignment_id, role, page=None):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        row = domain.exam_alignment_asset(connection, student_id, alignment_id, lock=True)
        if row is None or not row["verified_ok"]:
            raise BusinessError(404, "EXAM_ALIGNMENT_NOT_FOUND", "没有可用的试卷对应分析报告")
        directory = report_pdf_service.asset_directory(student_id, alignment_id)
        path = directory / ("report.pdf" if page is None else f"page_{page}.png")
        previews = json.loads(row["preview_images"] or "[]")
        if page is not None and (page < 1 or (previews and page > len(previews))):
            raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "报告页码不存在")
        if not previews or not path.is_file() or not path.stat().st_size:
            assets = report_pdf_service.ensure_report_assets(
                row["report_html"], student_id, alignment_id
            )
            domain.update_exam_alignment_assets(connection, student_id, alignment_id, assets)
        if not path.is_file() or path.resolve().parent != directory:
            raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "没有该报告文件")
        return path


def _alignment_input(connection, student_id, body, profile):
    subject = diagnostic.normalize_subject_name(body.subject, profile["subjects"])
    updates = {"subject": subject}
    target_paper = {}
    if body.paper_source == "custom_upload":
        upload_ids = list(dict.fromkeys(body.custom_paper_file_ids or ([body.custom_paper_file_id] if body.custom_paper_file_id else [])))
        uploads = [connection.get(ExamAlignmentUpload, upload_id) for upload_id in upload_ids]
        uploads = [upload for upload in uploads if upload is not None]
        if not uploads or any(upload.student_id != student_id for upload in uploads):
            raise BusinessError(404, "ALIGNMENT_UPLOAD_NOT_FOUND", "没有该次考情解读上传的试卷")
        updates["total_score"] = body.custom_full_score or 100
        updates["got_score"] = body.custom_score
        updates["score_mode"] = "wrong_ids_only"
        paper_names = [upload.filename for upload in uploads]
        updates["exam_title"] = body.custom_paper_name or "、".join(paper_names)
        extracted_questions = []
        for upload in uploads:
            extracted_questions.extend(json.loads(upload.questions_json or "[]"))
        updates["questions"] = [TargetQuestionInput(
            q_no=item["q_no"], question_type=item.get("question_type", "综合"),
            difficulty=item.get("difficulty", "中档"), chapter=item.get("module") or item.get("kp_name") or "试卷考点",
            kp_name=item.get("kp_name") or item.get("tested_content") or "综合考点",
            max_score=item["score"], is_wrong=item.get("is_wrong_marked", False))
            for item in extracted_questions] or [TargetQuestionInput(q_no="整卷", chapter="试卷整体", kp_name="卷面综合表现", max_score=body.custom_full_score or 100)]
        if body.custom_full_score is None:
            updates["total_score"] = sum(item.max_score for item in updates["questions"])
        target_paper.update({"archived_data": {"paper_name": body.custom_paper_name or "、".join(paper_names),
            "paper_text": "\n\n".join(upload.extracted_text[:12000] for upload in uploads)}})
    if body.paper_analysis_id and body.paper_source != "custom_upload":
        paper = domain.paper_asset(connection, student_id, body.paper_analysis_id)
        if paper is None:
            raise BusinessError(404, "PAPER_ANALYSIS_NOT_FOUND", "没有该学员的试卷分析")
        if diagnostic.normalize_subject_name(paper.subject, profile["subjects"]) != subject:
            raise BusinessError(422, "ALIGNMENT_SUBJECT_MISMATCH", "试卷科目与对应分析科目不符")
        if body.exam_id and paper.exam_id != body.exam_id:
            raise BusinessError(422, "ALIGNMENT_EXAM_MISMATCH", "试卷所属考试不符")
        updates["exam_id"] = paper.exam_id
        archive = json.loads(paper.archived_data or "{}")
        target_paper["archived_data"] = archive
        if body.total_score is None:
            updates["total_score"] = paper.total_score or archive.get("total_score")
        if body.got_score is None:
            updates["got_score"] = paper.got_score
            if updates["got_score"] is None:
                updates["got_score"] = archive.get("got_score")
        if not body.questions:
            report = json.loads(paper.report_json or "{}")
            items = report.get("knowledge_distribution", {}).get("items", [])
            has_got_scores = bool(items) and all(item.get("got_score") is not None for item in items)
            updates["score_mode"] = "per_question_scores" if has_got_scores else "wrong_ids_only"
            updates["questions"] = [
                TargetQuestionInput(
                    q_no=item["q_no"],
                    question_type=item["question_type"],
                    difficulty=item["difficulty"],
                    chapter=item["module"],
                    kp_name=item["kp_name"],
                    max_score=item["score"],
                    got_score=item.get("got_score") if has_got_scores else None,
                    is_wrong=item.get("status") == "已标错",
                )
                for item in items
            ]
    elif body.paper_source == "current_exam" and body.exam_id:
        archived = domain.exam_paper(connection, (body.exam_id, student_id, subject))
        if archived:
            updates["total_score"] = archived.get("full_score")
            updates["got_score"] = archived.get("score")
            items = archived.get("questions") or []
            if items:
                has_question_scores = all(item.get("score") is not None and item.get("full_score") is not None for item in items)
                item_full_total = sum(float(item.get("full_score") or 0) for item in items) if has_question_scores else 0.0
                paper_full = float(archived.get("full_score") or 0)
                matches_full = paper_full <= 0 or abs(item_full_total - paper_full) < 1e-6
                use_exact = has_question_scores and matches_full and body.score_mode != "wrong_ids_only"
                updates["score_mode"] = "per_question_scores" if use_exact else "wrong_ids_only"
                updates["questions"] = [TargetQuestionInput(
                    q_no=str(item.get("q_no") or index + 1), chapter="试卷考点待自动识别",
                    kp_name=(item.get("stem") or "综合题")[:200], max_score=item.get("full_score") or item.get("score") or 1,
                    got_score=item.get("score") if use_exact else None,
                    is_wrong=bool(item.get("score") is not None and item.get("full_score") and item["score"] < item["full_score"]))
                    for index, item in enumerate(items)]
            else:
                updates["score_mode"] = "wrong_ids_only"
                updates["questions"] = [TargetQuestionInput(q_no="整卷", chapter="试卷整体", kp_name="卷面综合表现", max_score=archived.get("full_score") or 100)]
            target_paper["archived_data"] = {"paper_name": archived.get("source_name"), "questions": items}
    exam_id = updates.get("exam_id", body.exam_id)
    if exam_id:
        exam = require_exam(connection, exam_id)
        require_matrix_subject(exam, subject)
        if str(exam["exam_date"])[:10] != body.exam_date.isoformat():
            raise BusinessError(422, "ALIGNMENT_DATE_MISMATCH", "考试日期与档案记录不符")
        if not body.exam_title:
            updates["exam_title"] = exam["title"]
    return body.model_copy(update=updates), target_paper


def _paper_file(student_id, analysis_id, role, page=None):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        row = domain.paper_asset(connection, student_id, analysis_id)
        if row is None or not row.pdf_path or not row.report_json:
            raise BusinessError(404, "PAPER_NOT_FOUND", "此历史报告尚无 PDF，请查看原有分析")
        directory = report_pdf_service.asset_directory(student_id, analysis_id)
        path = directory / ("report.pdf" if page is None else f"page_{page}.png")
        previews = json.loads(row.preview_images or "[]")
        if page is not None and (page < 1 or (previews and page > len(previews))):
            raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "未找到报告页")
        if not previews or not path.is_file() or not path.stat().st_size:
            html = _paper_html(row, directory, profile["name"])
            assets = report_pdf_service.ensure_report_assets(html, student_id, analysis_id)
            row.preview_images = domain.encode(assets["preview_images"])
            row.pdf_path = assets["pdf_path"]
        if not path.is_file() or path.resolve().parent != directory:
            raise BusinessError(404, "REPORT_PAGE_NOT_FOUND", "未找到报告页")
        return path


def _paper_html(row, directory, student_name):
    html_path = directory / "report.html"
    if html_path.resolve().parent == directory and html_path.is_file() and html_path.stat().st_size:
        return html_path.read_text(encoding="utf-8")
    if row.report_json:
        return paper_renderer.render(PaperReport.model_validate_json(row.report_json), student_name, row.created_at)
    return paper_renderer.render_legacy(row, student_name)


def _paper_input(student_id, exam_id, body, role):
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        exam = require_exam(connection, exam_id) if exam_id else {"exam_type": "baseline"}
        subject = diagnostic.normalize_subject_name(body.subject, exam.get("subjects", []))
        if exam_id:
            require_matrix_subject(exam, subject)
    body = body.model_copy(
        update={"stage": "ongoing" if exam_id else "baseline", "subject": subject}
    )
    return profile, exam, body


def _paper_record(profile, exam_id, body, role, generated):
    return PaperAnalysis(
        **body.model_dump(exclude={"images", "score", "full_score"}),
        **generated,
        score=generated["got_score"],
        full_score=generated["total_score"],
        id="PA-" + uuid.uuid4().hex,
        student_id=profile["id"],
        exam_id=exam_id,
        created_at=domain.now(),
        created_by=ACTORS[role],
    )


def _save_paper(report, assets, exam, role):
    student_id, exam_id = report.student_id, report.exam_id
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        if exam_id:
            current_exam = require_exam(connection, exam_id)
            require_matrix_subject(current_exam, report.subject)
            if current_exam["exam_date"] != exam["exam_date"]:
                raise BusinessError(409, "EXAM_DATE_CHANGED", "考试日期已变更，请重新生成报告")
            # A paper-only rerun must not erase a separately registered exam score.
            values = (
                {"score": report.score, "full_score": report.full_score}
                if report.score is not None
                else {}
            )
            record_subject(
                connection, (exam_id, student_id, report.subject), ExamScore(**values), "analyzed"
            )
        row = domain.save_paper_analysis(connection, report.model_dump(mode="json"), assets)
        if exam_id and profile["stage"] == "consulting":
            domain.move_student(connection, profile, "assessed", ACTORS[role])
        return PaperAnalysis.model_validate(row)


def classroom_receipt(student_id):
    """Return the archived classroom receipt, if one exists."""
    content = all_feedback(DATABASE_NAME).get(student_id)
    return Receipt.model_validate_json(content) if content is not None else None


def exam_overview(connection, role):
    today = date.fromisoformat(DEMO_DAY)
    exams = [catalog_service.Exam.model_validate(row) for row in domain.exams(connection)]
    for exam in exams:
        exam.status = catalog_service.exam_status(exam.exam_date, today)
    rules = [
        catalog_service.ReminderRule.model_validate(row)
        for row in domain.reminder_rules(connection)
    ]
    matrix = catalog_service.build_exam_matrix(
        exams, scoped_students(connection, role), domain.submissions(connection)
    )
    if campus_scope(role) is not None:
        visible_exam_ids = {row.exam_id for row in matrix}
        exams = [exam for exam in exams if exam.id in visible_exam_ids]
    return catalog_service.ExamOverview(
        today=today,
        exams=exams,
        reminder_rules=rules,
        matrix=matrix,
        active_reminders=catalog_service.compute_exam_reminders(today, exams, rules, matrix),
    )


def exam_review_context(connection, student_id, exam_id, subject=None):
    profile = require_student(connection, student_id)
    exam = require_exam(connection, exam_id)
    if subject is None or not str(subject).strip():
        subject = next((item for item in exam.get("subjects", []) if item), None)
    if subject not in exam["subjects"]:
        raise BusinessError(422, "INVALID_SUBJECT", "该考试不包含该科目")
    return exam, profile, (exam_id, student_id, subject)
def f4_classroom(student_id):
    attendance = ATTENDANCE.get(student_id)
    receipt = classroom_receipt(student_id) if attendance == "present" else None
    return receipt, meeting_service.classroom_record(
        receipt,
        occurred_on=datetime.fromisoformat(LESSON_OCCURRED_AT).date(),
        attendance=attendance,
        topic=LESSON_TOPIC,
        subject=SUBJECT,
    )


def prepare_pdf(body):
    if not body.pdf_base64:
        return body, []
    try:
        result = pdf_processor.extract_pdf_pages(pdf_processor.decode_pdf(body.pdf_base64))
    except ValueError as exc:
        raise BusinessError(422, "INVALID_PDF", str(exc)) from exc
    text = "\n".join(dict.fromkeys(filter(None, (body.paper_text, result["paper_text"]))))
    return body.model_copy(update={"images": result["images"], "paper_text": text}), result[
        "warnings"
    ]


def record_subject(connection, key, body, status):
    previous = domain.locked_submission(connection, key)
    scores = {
        field: getattr(body, field) if field in body.model_fields_set else previous.get(field)
        for field in ("score", "full_score")
    }
    if status == "not_taken":
        scores = dict(score=None, full_score=None)
    try:
        ExamScore.model_validate(scores)
    except ValidationError as exc:
        raise BusinessError(422, "INVALID_EXAM_SCORE", "得分不能高于满分") from exc
    submission = dict(
        exam_id=key[0],
        student_id=key[1],
        subject=key[2],
        status=status,
        **scores,
        updated_at=domain.now(),
        note=body.note if "note" in body.model_fields_set else previous.get("note", ""),
    )
    domain.save_submission(connection, submission)
    return submission


def require_exam(connection, exam_id, *, lock=False):
    found = domain.exam(connection, exam_id, lock=lock)
    if found is None:
        raise BusinessError(404, "EXAM_NOT_FOUND", "没有该考试")
    return found


def require_matrix_subject(exam, subject):
    if subject not in exam["subjects"]:
        raise BusinessError(422, "SUBMISSION_OUT_OF_SCOPE", "该考试不包含此科目")
