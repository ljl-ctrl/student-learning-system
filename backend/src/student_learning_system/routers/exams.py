# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import Mutation, require_roles, todos
from .helpers_exams import _paper_file, _paper_html, exam_overview, require_exam

router = APIRouter()

@router.get(
    API_PREFIX + "/exams",
    description="矩阵限符合考试年级、学校及学科的在读学生；无交卷记录的应交卷行标为 missing。",
)
def exams(role: CurrentRole) -> catalog_service.ExamOverview:
    with domain.connect(DATABASE_NAME) as connection:
        return exam_overview(connection, role)


@router.get(API_PREFIX + "/students/{student_id}/remediations")
def student_remediations(student_id: str, role: CurrentRole) -> dict[str, list[review.Remediation]]:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        return {"items": domain.student_remediations(connection, student_id)}
@router.post(
    API_PREFIX + "/exams",
    status_code=201,
    description="所有角色可新增考试。状态按演示基准日计算。",
)
def create_exam(
    body: catalog_service.ExamInput,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> catalog_service.Exam:
    mutation = Mutation(idempotency_key, "create-exam", role, body=body)
    data = body.model_dump(mode="json")
    data["id"] = body.id or "EX-" + uuid.uuid4().hex
    data["status"] = catalog_service.exam_status(body.exam_date, date.fromisoformat(DEMO_DAY))
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if previous := mutation.replay(connection, catalog_service.Exam):
            return previous
        if not domain.add_exam(connection, data):
            raise BusinessError(409, "EXAM_ID_EXISTS", "考试编号已存在")
        return mutation.finish(connection, catalog_service.Exam.model_validate(data))
@router.put(API_PREFIX + "/exams/reminder-rules", description="仅大老板和校区老板可批量调整规则。")
def put_reminder_rules(
    body: catalog_service.RulesUpdate, role: CurrentRole
) -> catalog_service.Rules:
    require_roles(role, BOSS_ROLES)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        for rule in sorted(body.rules, key=lambda item: item.code):
            if not domain.update_reminder_rule(connection, rule.model_dump()):
                raise BusinessError(404, "RULE_NOT_FOUND", "没有该提醒规则")
        return catalog_service.Rules(reminder_rules=domain.reminder_rules(connection))
@router.patch(API_PREFIX + "/exams/{exam_id}", description="所有角色可调整考试日期与适用范围。")
def patch_exam(
    exam_id: str, body: catalog_service.ExamPatch, role: CurrentRole
) -> catalog_service.Exam:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        data = require_exam(connection, exam_id, lock=True)
        data.update(body.model_dump(mode="json", exclude_unset=True))
        data["status"] = catalog_service.exam_status(
            date.fromisoformat(data["exam_date"]), date.fromisoformat(DEMO_DAY)
        )
        domain.update_exam(connection, data)
        return catalog_service.Exam.model_validate(data)
@router.put(
    API_PREFIX + "/exams/{exam_id}/submissions/{student_id}/{subject}",
    description="所有角色可更新应交卷行。",
)
def put_submission(
    exam_id: str,
    student_id: str,
    subject: str,
    body: catalog_service.SubmissionInput,
    role: CurrentRole,
) -> catalog_service.Submission:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        exam = catalog_service.Exam.model_validate(require_exam(connection, exam_id))
        student = require_student(connection, student_id)
        if subject not in catalog_service.exam_subjects(exam, student):
            raise BusinessError(422, "SUBMISSION_OUT_OF_SCOPE", "该生不在该考试科目的交卷范围内")
        data = dict(
            body.model_dump(),
            exam_id=exam_id,
            student_id=student_id,
            subject=subject,
            updated_at=domain.now(),
        )
        domain.save_submission(connection, data)
        return catalog_service.Submission.model_validate(data)
@router.get(
    API_PREFIX + "/students/{student_id}/exam-reminders",
    description="仅返回该生适用的当前提醒和对应科目交卷状态。",
)
def student_exam_reminders(student_id: str, role: CurrentRole) -> catalog_service.StudentReminders:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id)
        overview = exam_overview(connection, role)
    items = []
    for reminder in overview.active_reminders:
        rows = [
            row
            for row in overview.matrix
            if row.exam_id == reminder.exam_id and row.student_id == student_id
        ]
        missing = [row.subject for row in rows if row.status == "missing"]
        if rows and (reminder.offset_days <= 0 or missing):
            data = reminder.model_dump(exclude={"missing_students"})
            items.append(
                catalog_service.StudentReminder(
                    **data,
                    submissions=rows,
                    missing_subjects=missing,
                    missing_students=[
                        catalog_service.MissingStudent(student_id=student_id, subjects=missing)
                    ]
                    if missing
                    else [],
                )
            )
    return catalog_service.StudentReminders(
        student_id=student_id, today=overview.today, items=items
    )
@router.get(API_PREFIX + "/students/{student_id}/exam-matrix")
def student_exam_matrix(student_id: str, role: CurrentRole) -> StudentExamMatrix:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        return paper_analysis.matrix(connection, profile, date.fromisoformat(DEMO_DAY))
@router.get(PAPER_FILES + "/html", response_class=HTMLResponse)
def get_paper_html(student_id: str, analysis_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        row = domain.paper_asset(connection, student_id, analysis_id)
        if row is None:
            raise BusinessError(404, "PAPER_NOT_FOUND", "未找到试卷分析报告")
        directory = report_pdf_service.asset_directory(student_id, analysis_id)
        html = _paper_html(row, directory, profile["name"])
    return HTMLResponse(html, headers={
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
    })
@router.get(PAPER_FILES + "/pdf")
def get_paper_pdf(student_id: str, analysis_id: str, role: CurrentRole, download: bool = True):
    path = _paper_file(student_id, analysis_id, role)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"试卷分析报告-{analysis_id}.pdf",
        content_disposition_type="attachment" if download else "inline",
    )
@router.get(PAPER_FILES + "/pages/{page_no}.png")
def get_paper_page(student_id: str, analysis_id: str, page_no: int, role: CurrentRole):
    return FileResponse(_paper_file(student_id, analysis_id, role, page_no), media_type="image/png")
@router.patch(
    API_PREFIX + "/remediations/{remediation_id}",
    description="顺序推进复测状态或记录变式题，离开复测阶段时标记该次复测完成。",
)
def patch_exam_remediation(
    remediation_id: str, body: review.RemediationPatch, role: CurrentRole
) -> review.Remediation:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        task = domain.remediation(connection, remediation_id)
        if task is None:
            raise BusinessError(404, "REMEDIATION_NOT_FOUND", "没有该错题复测任务")
        status = body.status or task["status"]
        try:
            todos = review.progress_remediation(task, status)
        except ValueError as exc:
            raise BusinessError(409, "INVALID_REMEDIATION_TRANSITION", str(exc)) from exc
        note = body.variation_note if body.variation_note is not None else task["variation_note"]
        return review.Remediation.model_validate(
            domain.update_remediation(connection, remediation_id, status, note, todos)
        )
