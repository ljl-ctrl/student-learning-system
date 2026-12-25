# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import Mutation, saved

router = APIRouter()
@router.get(
    API_PREFIX + "/students/{student_id}/parent-meetings/options",
    description="读取指定科目可选的入学测评、教学计划、课堂总结和考试记录，并按最近一次家长会计算默认勾选状态。",
)
def parent_meeting_options(
    student_id: str,
    role: CurrentRole,
    subject: str | None = Query(default=None),
) -> parent_meeting_service.ParentMeetingOptions:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        try:
            return parent_meeting_service.list_options(connection, student_id, profile, subject)
        except ValueError as exc:
            raise BusinessError(422, "INVALID_INPUT", str(exc)) from exc
@router.get(
    API_PREFIX + "/students/{student_id}/parent-meetings",
    description="读取双版家长会报告历史和对应会后纪要。",
)
def list_parent_meeting_reports(
    student_id: str, role: CurrentRole
) -> list[parent_meeting_service.ParentMeetingRecord]:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        validated = []
        for row in parent_meeting_store.reports(connection, student_id):
            try:
                validated.append(parent_meeting_service.ParentMeetingRecord.model_validate(row))
            except ValueError as exc:
                logging.getLogger(__name__).warning(
                    "Skip invalid parent meeting report %s for student %s: %s",
                    row.get("id"),
                    student_id,
                    exc,
                )
        return validated
@router.post(
    API_PREFIX + "/students/{student_id}/parent-meetings",
    description="严格按科目和前端勾选的学习素材生成并存档家长展示版和班主任内部控场内参（按学生+日期覆盖更新）。",
)
def create_parent_meeting_report(
    student_id: str,
    body: parent_meeting_service.GenerateInput,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> parent_meeting_service.GenerateResult:
    mutation = Mutation(idempotency_key, "parent-meeting-report", role, student_id, body=body)
    today = date.fromisoformat(DEMO_DAY)
    meeting_date = body.meeting_date or today
    if meeting_date > today:
        raise BusinessError(422, "INVALID_INPUT", "家长会日期不能晚于演示当天")
    try:
        with domain.connect(DATABASE_NAME) as connection:
            profile = require_student(connection, student_id, role)
            if previous := mutation.replay(connection, parent_meeting_service.GenerateResult):
                return previous
            parent_report, teacher_brief, source_summary, mode = parent_meeting_service.generate(
                connection, profile, body, today
            )
            wechat_sync_draft = parent_meeting_service.generate_wechat_draft(
                parent_report, profile["name"], source_summary.subject
            )
    except ValueError as exc:
        raise BusinessError(422, "INVALID_INPUT", str(exc)) from exc
    except LLMGatewayError as exc:
        raise BusinessError(503, "LLM_UNAVAILABLE", str(exc)) from exc
    request = body.model_dump(mode="json") | {
        "meeting_date": meeting_date.isoformat(),
        "student_name": profile["name"],
        "student_grade": profile.get("grade") or "",
    }
    try:
        with domain.connect(DATABASE_NAME, write=True) as connection:
            require_student(connection, student_id, role)
            if previous := mutation.replay(connection, parent_meeting_service.GenerateResult):
                return previous
            saved = parent_meeting_store.save_report(
                connection,
                student_id,
                ACTORS[role],
                {
                    "meeting_date": meeting_date.isoformat(),
                    "subject": source_summary.subject,
                    "plan_id": body.plan_id,
                    "meeting_goal": body.meeting_goal,
                    "wechat_sync_draft": wechat_sync_draft,
                    "request": request,
                    "source_summary": source_summary.model_dump(mode="json"),
                    "parent_report": parent_report.model_dump(mode="json"),
                    "teacher_brief": teacher_brief.model_dump(mode="json"),
                },
            )
            _clear_parent_meeting_assets(student_id, saved["id"])
            return mutation.finish(
                connection,
                parent_meeting_service.GenerateResult(
                    report=parent_meeting_service.ParentMeetingRecord.model_validate(saved),
                    mode=mode,
                ),
            )
    except ValueError as exc:
        raise BusinessError(422, "INVALID_INPUT", str(exc)) from exc
@router.get(
    API_PREFIX + "/students/{student_id}/parent-meetings/{report_id}/html",
    response_class=HTMLResponse,
    description="输出指定版本的家长会独立 HTML 报告（家长版海报 / 教师内部版内参）。",
)
def get_parent_meeting_html(
    student_id: str,
    report_id: str,
    role: CurrentRole,
    variant: Literal["parent", "teacher"] = Query(default="parent"),
):
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        report = parent_meeting_store.report(connection, student_id, report_id)
        if report is None:
            raise BusinessError(404, "PARENT_MEETING_NOT_FOUND", "没有这份家长会报告")
        html = _render_parent_meeting_html(profile["name"], student_id, report, variant)
    return HTMLResponse(
        html,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
        },
    )
@router.get(
    API_PREFIX + "/students/{student_id}/parent-meetings/{report_id}/pdf",
    description="导出指定版本的家长会 PDF 报告（家长版海报 / 教师内部版内参）。",
)
def get_parent_meeting_pdf(
    student_id: str,
    report_id: str,
    role: CurrentRole,
    variant: Literal["parent", "teacher"] = Query(default="parent"),
):
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        report = parent_meeting_store.report(connection, student_id, report_id)
        if report is None:
            raise BusinessError(404, "PARENT_MEETING_NOT_FOUND", "没有这份家长会报告")
        html = _render_parent_meeting_html(profile["name"], student_id, report, variant)
        student_name = profile["name"] or student_id
        meeting_date = str(report.get("meeting_date") or "")
        subject = str(report.get("subject") or "")
    asset_key = f"{report_id}-{variant}"
    try:
        assets = report_pdf_service.ensure_report_assets(html, student_id, asset_key)
    except report_pdf_service.AssetError as exc:
        raise BusinessError(503, "PDF_EXPORT_FAILED", str(exc)) from exc
    label = "家长版报告" if variant == "parent" else "教师内部版内参"
    filename = re.sub(r'[\\/:*?"<>|]', "_", f"{student_name}-{meeting_date}-{subject}-{label}.pdf")
    return FileResponse(assets["pdf_path"], media_type="application/pdf", filename=filename)
@router.delete(
    API_PREFIX + "/students/{student_id}/parent-meetings/{report_id}",
    status_code=204,
    description="删除某天生成的家长会双版报告记录及其会后总结。",
)
def delete_parent_meeting_report(student_id: str, report_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        if not parent_meeting_store.delete_report(connection, student_id, report_id):
            raise BusinessError(404, "PARENT_MEETING_NOT_FOUND", "没有这份家长会报告")
    _clear_parent_meeting_assets(student_id, report_id)
    return Response(status_code=204)
@router.put(
    API_PREFIX + "/students/{student_id}/parent-meetings/{report_id}/minutes",
    description="乐观锁保存家长态度与意见反馈；下阶段共识、跟进日期和群文案均设为可选并兼容旧数据。",
)
def save_parent_meeting_minutes(
    student_id: str,
    report_id: str,
    body: parent_meeting_service.SaveMinutesInput,
    role: CurrentRole,
) -> parent_meeting_service.ParentMeetingRecord:
    allowed_fields = (
        "parent_sentiment",
        "parent_feedback",
        "agreed_actions",
        "next_follow_up_date",
        "wechat_sync_text",
    )
    changes = {
        field: getattr(body, field)
        for field in allowed_fields
        if field in body.model_fields_set
    }
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        try:
            saved = parent_meeting_store.save_minutes(
                connection, student_id, report_id, body.expected_updated_at, changes
            )
        except ValueError as exc:
            raise BusinessError(409, "MINUTES_CHANGED", str(exc)) from exc
        if saved is None:
            raise BusinessError(404, "PARENT_MEETING_NOT_FOUND", "没有这份家长会报告")
        return parent_meeting_service.ParentMeetingRecord.model_validate(saved)
@router.post(
    API_PREFIX + "/students/{student_id}/parent-meetings/{report_id}/wechat-draft",
    description="根据家长展示版报告和双方会后共识生成可编辑的群同步文案。",
)
def generate_parent_meeting_wechat_draft(
    student_id: str,
    report_id: str,
    role: CurrentRole,
    body: parent_meeting_service.WechatDraftInput | None = None,
) -> parent_meeting_service.WechatDraft:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        report = parent_meeting_store.report(connection, student_id, report_id)
        if report is None:
            raise BusinessError(404, "PARENT_MEETING_NOT_FOUND", "没有这份家长会报告")
        parent_feedback = ""
        if body is not None:
            parent_feedback = body.parent_feedback
            report["agreed_actions"] = body.agreed_actions
        try:
            return parent_meeting_service.WechatDraft(
                text=parent_meeting_service.generate_wechat(report, parent_feedback)
            )
        except LLMGatewayError as exc:
            raise BusinessError(503, "LLM_UNAVAILABLE", str(exc)) from exc
def _clear_parent_meeting_assets(student_id: str, report_id: str) -> None:
    for variant in ("parent", "teacher"):
        try:
            asset_dir = report_pdf_service.asset_directory(student_id, f"{report_id}-{variant}")
        except ValueError:
            continue
        if asset_dir.exists():
            shutil.rmtree(asset_dir, ignore_errors=True)
def _render_parent_meeting_html(student_name: str, student_id: str, report: dict, variant: str) -> str:
    if variant == "teacher":
        return parent_meeting_renderer.render_teacher_brief_html(report, student_name, student_id)
    return parent_meeting_renderer.render_parent_report_html(report, student_name, student_id)
