# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import Mutation
from .helpers_exams import f4_classroom

router = APIRouter()
@router.get(
    API_PREFIX + "/students/{student_id}/meetings",
    description="所有角色可查看会议与承诺。",
)
def list_meetings(student_id: str, role: CurrentRole) -> meeting_service.MeetingList:
    today = date.fromisoformat(DEMO_DAY)
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id)
        return meeting_service.MeetingList(
            student_id=student_id,
            meetings=domain.meetings(connection, student_id),
            promises=[
                meeting_service.promise_view(row, today)
                for row in domain.promises(connection, student_id)
            ],
        )
@router.post(
    API_PREFIX + "/students/{student_id}/meetings/briefing",
    description="所有角色可生成并保存内部家长会报告。",
)
def create_briefing(
    student_id: str,
    role: CurrentRole,
    body: meeting_service.BriefingInput | None = None,
    idempotency_key: OptionalIdempotencyKey = None,
) -> meeting_service.BriefingResult:
    body = body or meeting_service.BriefingInput()
    mutation = Mutation(idempotency_key, "meeting-briefing", role, student_id, body=body)
    today = date.fromisoformat(DEMO_DAY)
    meeting_day = body.meeting_date or today
    end = body.date_to or min(meeting_day, today)
    start = body.date_from or end - timedelta(days=min(29, end.toordinal() - 1))
    if not start <= end <= min(meeting_day, today):
        raise BusinessError(422, "INVALID_INPUT", "报告起止日期必须有序，且不得晚于会期或演示当天")
    receipt, lesson_record = f4_classroom(student_id)
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        if previous := mutation.replay(connection, meeting_service.BriefingResult):
            return previous
        data = meeting_service.StudentEvidence(connection, profile, receipt, lesson_record, end)
        if body.date_from is None:
            # The profile action should include earlier records without a manual date selection.
            dates = [event.occurred_on for event in data.events] + [
                score.exam_date for score in data.scores
            ]
            dates.extend(item.occurred_on for item in data.lessons)
            start = min([start, *dates])
    briefing, mode = meeting_service.generate_briefing(data, start, end)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if previous := mutation.replay(connection, meeting_service.BriefingResult):
            return previous
        meeting = domain.add_meeting(
            connection,
            student_id,
            meeting_day.isoformat(),
            mode,
            ACTORS[role],
            date_from=start.isoformat(),
            date_to=end.isoformat(),
            briefing=briefing.model_dump(mode="json"),
        )
        return mutation.finish(
            connection, meeting_service.BriefingResult(meeting=meeting, mode=mode)
        )
@router.put(
    API_PREFIX + "/students/{student_id}/meetings/{meeting_id}/memory",
    description="保存或编辑同一次家长会的会后记录，保留原报告，不生成承诺待办。",
)
def save_meeting_memory(
    student_id: str, meeting_id: str, body: meeting_service.MeetingMemoryInput, role: CurrentRole
) -> meeting_service.Meeting:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        existing = domain.meeting(connection, meeting_id)
        if not existing or existing["student_id"] != student_id:
            raise BusinessError(404, "MEETING_NOT_FOUND", "没有这次家长会记录")
        if existing["transcript"] == body.transcript:
            return meeting_service.Meeting.model_validate(existing)
        if existing["transcript"] != body.previous_transcript:
            raise BusinessError(409, "MEMORY_CHANGED", "记录已被更新，请复制当前内容后刷新核对。")
        return meeting_service.Meeting.model_validate(
            domain.save_meeting_memory(connection, meeting_id, body.transcript)
        )
@router.post(
    API_PREFIX + "/students/{student_id}/meetings/notes",
    description="所有角色可保存纪要并创建机构待办。",
)
def create_meeting_notes(
    student_id: str,
    body: meeting_service.NotesInput,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> meeting_service.NotesResult:
    mutation = Mutation(idempotency_key, "meeting-notes", role, student_id, body=body)
    today = date.fromisoformat(DEMO_DAY)
    meeting_day = body.meeting_date or today
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id)
        if previous := mutation.replay(connection, meeting_service.NotesResult):
            return previous
        if body.meeting_id is not None:
            existing = require_open_meeting(connection, student_id, body.meeting_id)
            meeting_day = date.fromisoformat(existing["meeting_date"])
            if body.meeting_date is not None and body.meeting_date != meeting_day:
                raise BusinessError(422, "INVALID_INPUT", "纪要日期必须与所关联的家长会一致")
    extracted, mode = meeting_service.extract_notes(body.transcript, meeting_day)
    payload = extracted.model_dump(mode="json")
    with domain.connect(DATABASE_NAME, write=True) as connection:
        if previous := mutation.replay(connection, meeting_service.NotesResult):
            return previous
        if body.meeting_id is not None:
            require_open_meeting(connection, student_id, body.meeting_id)
            meeting = domain.finish_meeting(
                connection, body.meeting_id, body.transcript, payload, mode
            )
        else:
            meeting = domain.add_meeting(
                connection,
                student_id,
                meeting_day.isoformat(),
                mode,
                ACTORS[role],
                transcript=body.transcript,
                extracted=payload,
            )
        created = [
            meeting_service.promise_view(
                domain.add_promise(connection, student_id, meeting["id"], item), today
            )
            for item in payload["commitments"]
        ]
        return mutation.finish(
            connection,
            meeting_service.NotesResult(meeting=meeting, created_promises=created, mode=mode),
        )
@router.patch(
    API_PREFIX + "/promises/{promise_id}",
    description="所有角色可补齐承诺的状态、负责人或到期日。",
)
def patch_promise(
    promise_id: str, body: meeting_service.PromisePatch, role: CurrentRole
) -> meeting_service.Promise:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        fields = body.model_dump(mode="json", exclude_unset=True)
        if "status" in fields and fields["status"] is None:
            raise BusinessError(422, "INVALID_INPUT", "承诺状态不可为空")
        promise = domain.update_promise(connection, promise_id, fields)
        if promise is None:
            raise BusinessError(404, "PROMISE_NOT_FOUND", "没有该机构承诺")
        return meeting_service.promise_view(promise, date.fromisoformat(DEMO_DAY))
@router.get(
    API_PREFIX + "/students/{student_id}/monthly-report",
    description="按自然月读取或生成月报；persist=false 保证不写库，旧客户端有当月纪要时保存首份快照。",
)
def monthly_report(
    student_id: str,
    role: CurrentRole,
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
    persist: bool | None = None,
) -> meeting_service.MonthlyReport:
    try:
        start, end = meeting_service.month_bounds(month)
    except ValueError as exc:
        raise BusinessError(422, "INVALID_INPUT", "月份必须是有效的 YYYY-MM") from exc
    receipt, lesson_record = f4_classroom(student_id)
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        existing = domain.monthly_report(connection, student_id, month)
        if existing is not None:
            included = {row["lesson_id"] for row in existing["report"].get("classroom_records", [])}
            if domain.free_lesson_ids(connection, student_id, month) <= included:
                return meeting_service.MonthlyReport.model_validate(existing)
        data = meeting_service.StudentEvidence(connection, profile, receipt, lesson_record, end)
        report = meeting_service.build_monthly_report(data, start, end)
        if existing is not None:
            return meeting_service.MonthlyReport.model_validate({**existing, "report": report})
        save = (
            persist
            if persist is not None
            else any(
                meeting["transcript"] and meeting["meeting_date"][:7] == month
                for meeting in domain.meetings(connection, student_id)
            )
        )
    if save:
        with domain.connect(DATABASE_NAME, write=True) as connection:
            existing = domain.monthly_report(connection, student_id, month)
            return meeting_service.MonthlyReport.model_validate(
                existing
                or domain.put_monthly_report(
                    connection, student_id, month, report.model_dump(mode="json"), "mock_fallback"
                )
            )
    return meeting_service.MonthlyReport(
        student_id=student_id,
        month=month,
        report=report,
        mode="mock_fallback",
        created_at=f"{DEMO_DAY}T00:00:00+08:00",
    )
def require_open_meeting(connection, student_id, meeting_id):
    meeting = domain.meeting(connection, meeting_id)
    if not meeting or meeting["student_id"] != student_id:
        raise BusinessError(404, "MEETING_NOT_FOUND", "没有该学生的此家长会")
    if meeting["transcript"] is not None:
        raise BusinessError(409, "MEETING_NOTES_EXISTS", "此家长会已保存纪要，不能重复生成承诺")
    return meeting
