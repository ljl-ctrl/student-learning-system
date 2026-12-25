# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_study_plans import mutate_plan

router = APIRouter()

@router.get(
    API_PREFIX + "/students/{student_id}/plan",
    description="授权角色可读。历史不含未确认草稿；进度只针对当前版本。",
)
def get_plan(student_id: str, role: CurrentRole) -> PlanView:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id)
        plans = domain.plans(connection, student_id)
        snapshot = domain.baseline(connection, student_id)
        current = next((plan for plan in plans if plan["status"] == "confirmed"), None)
        if current:
            since = max(current["confirmed_at"] or "", snapshot["frozen_at"] if snapshot else "")
            history = domain.plan_history(connection, student_id, since=since, through=DEMO_DAY)
            receipts = list(
                domain.archived_lessons(
                    domain.events(connection, student_id), since=since, through=DEMO_DAY
                )
            )
    progress = None
    if current is not None:
        content = all_feedback(DATABASE_NAME).get(student_id)
        if content is not None:
            receipt = Receipt.model_validate_json(content)
            if snapshot is None or receipt.created_at >= datetime.fromisoformat(
                snapshot["frozen_at"]
            ):
                receipts.append(receipt.model_dump(mode="json"))
        progress = compute_plan_progress(current, receipts, history)
    return PlanView(
        student_id=student_id,
        current=current,
        progress=progress,
        draft=next((plan for plan in plans if plan["status"] == "draft"), None),
        versions=[plan for plan in plans if plan["status"] != "draft"],
    )


@router.get(TEACHING_PATH, response_model=teaching.PlanHistory)
def teaching_plans(student_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        return plans_store.list_plans(connection, student_id)
@router.post(TEACHING_PATH + "/extract", response_model=teaching.PlanDraft)
def extract_teaching_plan(
    student_id: str,
    role: CurrentRole,
    file: UploadFile | None = None,
    text: str = Form(""),
    subject: str = Form(""),
):
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
    try:
        filename, raw = read_plan_file(file)
        source = plan_parser.parse(filename, raw, text)
        plan, mode = teaching_service.extract(source, subject, profile["grade"])
        return dict(
            plan=plan, mode=mode, source_digest=hashlib.sha256(raw).hexdigest() if raw else None
        )
    except ValueError as exc:
        raise BusinessError(422, "INVALID_PLAN_SOURCE", str(exc)) from exc
@router.post(TEACHING_PATH + "/confirm", response_model=teaching.PublishedVersion)
def confirm_teaching_plan(
    student_id: str,
    role: CurrentRole,
    review: Annotated[Json[teaching.ConfirmPlan], Form()],
    file: UploadFile | None = None,
):
    try:
        with domain.connect(DATABASE_NAME, write=True) as connection:
            require_student(connection, student_id, role)
            filename, raw = read_plan_file(file)
            if review.source_digest != (hashlib.sha256(raw).hexdigest() if raw else None):
                raise ValueError("原件与复核草稿不符，请重新提取")
            if file:
                plan_parser.parse(filename, raw)
            return plans_store.confirm(connection, student_id, review, ACTORS[role], filename, raw)
    except plans_store.PlanConflictError as exc:
        raise BusinessError(409, "STALE_PLAN", str(exc)) from exc
    except ValueError as exc:
        raise BusinessError(422, "INVALID_PLAN", str(exc)) from exc
@router.patch(TEACHING_PATH + "/{plan_id}/statuses", response_model=teaching.PublishedVersion)
def update_teaching_plan_statuses(
    student_id: str, plan_id: str, body: teaching.PlanStatusUpdate, role: CurrentRole
):
    try:
        with domain.connect(DATABASE_NAME, write=True) as connection:
            require_student(connection, student_id, role)
            return plans_store.update_statuses(connection, student_id, plan_id, body, ACTORS[role])
    except plans_store.PlanConflictError as exc:
        raise BusinessError(409, "STALE_PLAN", str(exc)) from exc
    except ValueError as exc:
        raise BusinessError(422, "INVALID_PLAN", str(exc)) from exc
@router.patch(TEACHING_PATH + "/{plan_id}/lifecycle", response_model=teaching.PublishedVersion)
def change_teaching_plan_lifecycle(
    student_id: str, plan_id: str, body: teaching.PlanLifecycleUpdate, role: CurrentRole
):
    return mutate_plan(student_id, role, plans_store.change_lifecycle, plan_id, body, ACTORS[role])
@router.post(TEACHING_PATH + "/{plan_id}/terminate", response_model=teaching.PublishedVersion)
def terminate_teaching_plan(
    student_id: str, plan_id: str, body: teaching.TerminatePlan, role: CurrentRole
):
    return mutate_plan(student_id, role, plans_store.terminate, plan_id, body, ACTORS[role])
@router.get(TEACHING_PATH + "/{plan_id}/deletion-impact", response_model=teaching.PlanDeletionImpact)
def teaching_plan_deletion_impact(student_id: str, plan_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        try:
            return plans_store.deletion_impact(connection, student_id, plan_id)
        except ValueError as exc:
            raise BusinessError(404, "PLAN_NOT_FOUND", str(exc)) from exc
@router.delete(TEACHING_PATH + "/{plan_id}", status_code=204)
def delete_teaching_plan(
    student_id: str, plan_id: str, role: CurrentRole, change_token: str, acknowledged: bool = False
):
    mutate_plan(student_id, role, plans_store.delete_plan, plan_id, change_token, acknowledged)
@router.delete(TEACHING_PATH + "/{plan_id}/revisions/{revision_id}", status_code=204)
def delete_teaching_plan_revision(student_id: str, plan_id: str, revision_id: str, role: CurrentRole):
    mutate_plan(student_id, role, plans_store.delete_revision, plan_id, revision_id)
@router.get(TEACHING_PATH + "/{plan_id}/source")
def teaching_plan_source(student_id: str, plan_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        source = plans_store.original(connection, student_id, plan_id)
        if not source:
            raise BusinessError(404, "NO_PLAN_SOURCE", "该版本没有可下载的原件")
        return Response(
            source.content,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(source.filename),
                "Cache-Control": "no-store",
            },
        )
@router.get(LINK_PATH + "/suggestions", response_model=teaching.PlanSuggestion)
def plan_candidates(student_id: str, summary_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        try:
            event = plans_store.summary_event(connection, student_id, summary_id)
            return {
                **plans_store.suggestions(connection, student_id, event),
                "raw_note": event.get("raw_note") or event["text"],
            }
        except ValueError as exc:
            raise BusinessError(422, "INVALID_SUMMARY", str(exc)) from exc
@router.post(LINK_PATH + "/sync", response_model=teaching.SyncResult)
def sync_teaching_plan(
    student_id: str, summary_id: str, body: teaching.SyncRequest, role: CurrentRole
):
    try:
        with domain.connect(DATABASE_NAME, write=True) as connection:
            require_student(connection, student_id, role)
            return plans_store.sync(connection, student_id, summary_id, body, ACTORS[role])
    except plans_store.PlanConflictError as exc:
        raise BusinessError(409, "STALE_PLAN", str(exc)) from exc
    except ValueError as exc:
        raise BusinessError(422, "INVALID_SYNC", str(exc)) from exc
def read_plan_file(file):
    if file is None:
        return "", b""
    filename = (file.filename or "").replace("\\", "/").split("/")[-1]
    if not filename or len(filename) > 255:
        raise ValueError("请检查文件名")
    return filename, file.file.read(plan_parser.MAX_BYTES + 1)
