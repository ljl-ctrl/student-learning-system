# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_assessments import consultation_context, diagnostic_profile
from .helpers_common import replay_or_conflict, require_unfrozen
from .helpers_exams import _paper_input, _paper_record, _save_paper, prepare_pdf

router = APIRouter()
@router.get(API_PREFIX + "/students/{student_id}/assessments")
def get_assessments(student_id: str, role: CurrentRole) -> Assessments:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        archived = domain.assessment(connection, student_id, "archived")
        return Assessments(
            student_id=student_id,
            status=profile["status"],
            assessment_status=domain.assessment_status(connection, student_id),
            current_habits_personality=diagnostic.canonical_habits(domain.habits(connection, student_id)),
            draft=domain.assessment(connection, student_id, "draft"),
            archived=[archived] if archived else [],
            baseline_snapshot=domain.baseline(connection, student_id),
        )
@router.get(API_PREFIX + "/catalog/legacy-assessment", response_model_exclude_none=True)
def legacy_assessment_catalog(
    role: CurrentRole, subject_id: Annotated[str | None, Query(max_length=80)] = None
) -> LegacyAssessmentCatalog:
    data = diagnostic.catalog(subject_id)
    if subject_id is not None and data["subject"] is None:
        raise BusinessError(404, "ASSESSMENT_SUBJECT_NOT_FOUND", "没有该测评科目")
    return LegacyAssessmentCatalog.model_validate(data)
@router.put(API_PREFIX + "/students/{student_id}/assessments/draft")
def save_draft(student_id: str, body: AssessmentData, role: CurrentRole, supplemental: bool = False) -> Assessment:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        if not supplemental:
            require_unfrozen(profile)
        draft = domain.assessment(connection, student_id, "draft")
        data = domain.merge_dimensions(draft, body.model_dump(exclude_unset=True))
        return Assessment.model_validate(
            domain.put_draft(connection, student_id, data, domain.now())
        )
@router.delete(API_PREFIX + "/students/{student_id}/assessments/draft", status_code=204)
def delete_assessment_draft(student_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        domain.remove_assessment_draft(connection, student_id)
    return Response(status_code=204)
@router.post(API_PREFIX + "/students/{student_id}/assessments/generate-reports")
def generate_assessment_reports(
    student_id: str, role: CurrentRole, body: AssessmentData | None = None
) -> ReportDraft:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        draft = domain.assessment(connection, student_id, "draft")
        data = domain.merge_dimensions(draft, body.model_dump(exclude_unset=True) if body else {})
    reports, mode = generate_reports(profile, data)
    return ReportDraft(reports=reports, mode=mode, generated_at=domain.now())
@router.post(API_PREFIX + "/students/{student_id}/assessments/archive")
def archive_assessment(
    student_id: str,
    role: CurrentRole,
    idempotency_key: IdempotencyKey,
    body: ArchiveInput | None = None,
) -> ArchiveResult:
    body = body or ArchiveInput()
    request_digest = domain.digest(
        ["archive", student_id, body.model_dump(mode="json", exclude_unset=True)]
    )
    provided = body.model_dump(exclude_unset=True, exclude={"reports"})
    with domain.connect(DATABASE_NAME) as connection:
        previous = replay_or_conflict(connection, idempotency_key, request_digest)
        if previous is not None:
            return ArchiveResult.model_validate(previous)
        profile = require_student(connection, student_id)
        require_unfrozen(profile)
        data = domain.merge_dimensions(domain.assessment(connection, student_id, "draft"), provided)
    if not all(meaningful(data[key]) for key in DIMENSIONS):
        raise BusinessError(
            422, "INVALID_INPUT", "归档前须填写四维测评资料，包含学科初始水平和家长诉求或期望目标"
        )
    if body.reports is None:
        reports, mode = generate_reports(profile, data)
    else:
        reports, mode = normalize_reports(body.reports), "provided"
    with domain.connect(DATABASE_NAME, write=True) as connection:
        previous = replay_or_conflict(connection, idempotency_key, request_digest)
        if previous is not None:
            return ArchiveResult.model_validate(previous)
        current = require_student(connection, student_id)
        require_unfrozen(current)
        latest = domain.merge_dimensions(
            domain.assessment(connection, student_id, "draft"), provided
        )
        if domain.encode(latest) != domain.encode(data):
            raise BusinessError(409, "STALE", "四维测评草稿已更新，请核对资料后重新确认归档")
        needs = diagnostic.parent_needs({}, data)
        if needs:
            domain.update_student_profile(connection, student_id, {"core_needs": needs.strip()})
            current["core_needs"] = needs.strip()
        habits, answers = diagnostic.habits_answers(data)
        observation = phase_c._compact(data["habits_personality"] | {"habits": habits, "answers": answers})
        if observation:
            domain.put_habits(connection, student_id, observation, domain.now())
        snapshot = dict(
            student=StudentProfile(
                **{key: current[key] for key in StudentProfile.model_fields if key in current}
            ).model_dump(mode="json"),
            assessment=data,
            reports=reports.model_dump(mode="json"),
            frozen_at=domain.now(),
            frozen_by=ACTORS[role],
        )
        snapshot["snapshot_hash"] = domain.digest(snapshot)
        archived = domain.freeze(connection, student_id, snapshot, data)
        if current["stage"] == "consulting":
            domain.move_student(connection, current, "assessed", ACTORS[role])
        result = ArchiveResult(assessment=archived, baseline_snapshot=snapshot, mode=mode)
        domain.remember(connection, idempotency_key, request_digest, result.model_dump(mode="json"))
        return result
@router.get(
    API_PREFIX + "/students/{student_id}/consultation",
    description="授权角色可读，仅展示该生谈单资料。",
)
def get_consultation(student_id: str, role: CurrentRole) -> ConsultationView:
    with domain.connect(DATABASE_NAME) as connection:
        return student_consultation(connection, require_student(connection, student_id, role), role)
@router.put(API_PREFIX + "/students/{student_id}/consultation", description="所有角色均可修改。")
def save_consultation(
    student_id: str, body: ConsultationInput, role: CurrentRole
) -> ConsultationView:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        values = body.model_dump(mode="json", exclude_unset=True)
        legacy = values.pop("enrollment_status", None)
        if legacy and legacy != domain.consultation(connection, student_id)["enrollment_status"]:
            if legacy == "trialed" and profile["stage"] in ("consulting", "assessed"):
                domain.move_student(connection, profile, "trial", ACTORS[role])
                profile = require_student(connection, student_id, role)
            else:
                raise BusinessError(409, "USE_STAGE", "请在学生档案的业务阶段中确认变更")
        domain.put_consultation(connection, student_id, values, ACTORS[role])
        return student_consultation(connection, profile, role)
@router.post(API_PREFIX + "/students/{student_id}/consultation/advice")
def generate_consultation_advice(
    student_id: str, role: CurrentRole, body: AdviceInput | None = None
) -> AdviceResult:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        assessment, _, _ = consultation_context(connection, student_id)
        record = domain.consultation(connection, student_id, profile["status"])
        contacts = [
            {
                key: event[key]
                for key in ("kind", "occurred_at", "subject", "topic", "content", "parent_feedback")
                if key in event
            }
            for event in domain.events(connection, student_id)
            if event["kind"] in ("followup", "trial")
        ][:10]
        ability = diagnostic.mapping(assessment.get("subject_ability"))
        score_rows = diagnostic.subject_rows(profile, ability)
        score_anchors = []
        for row in score_rows:
            current = diagnostic.number(row.get("recent_score") or row.get("baseline_score") or row.get("score"))
            target = diagnostic.number(row.get("target_score") or row.get("expected_score"))
            if current is not None and target is not None:
                score_anchors.append({"subject": row.get("label"), "current": current, "target": target, "gap": round(target - current, 1)})
        anchor_date = domain.DEMO_DAY[:10]
        anchor_month = int(anchor_date[5:7])
        academic_term = "上学期" if anchor_month in (9, 10, 11, 12, 1) else "下学期"
        context = dict(
            profile=diagnostic_profile(profile),
            parent_goals=assessment["questionnaire"].get("parent_expectations")
            or assessment["parent_goals"]
            or profile.get("core_needs"),
            diagnostic_summary=domain.latest_diagnostic_summary(connection, student_id),
            paper_summaries=[
                {"stage": row["stage"], **row["archived_data"]}
                for row in domain.paper_analysis_reports(connection, student_id)
                if row.get("status") == "confirmed"
            ][:10],
            recent_contacts=contacts,
            followup_note=body.followup_note if body else "",
            academic_anchor={"date": anchor_date, "grade": profile.get("grade"), "term": academic_term, "score_gaps": score_anchors},
            consultation={
                key: record[key]
                for key in (
                    "course_recommendations",
                    "open_questions",
                    "notes",
                    "enrollment_status",
                )
            },
        )
    advice = diagnostic.consultation_advice(context)
    generated_at = domain.now()
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        domain.put_consultation(
            connection,
            student_id,
            dict(
                advice_text=advice["advice_text"],
                advice_scenario=advice["scenario"],
                advice_mode=advice["mode"],
                advice_generated_at=generated_at,
            ),
            ACTORS[role],
        )
    return AdviceResult(**advice, generated_at=generated_at)
@router.post(
    API_PREFIX + "/students/{student_id}/assessments/paper-analysis", responses=PAPER_RESPONSES
)
def create_baseline_paper_analysis(
    student_id: str, body: PaperAnalysisInput, role: CurrentRole, request: Request
) -> PaperAnalysis:
    profile, exam, body = _paper_input(student_id, None, body, role)

    async def stream(emit):
        await emit("stage", "正在提取入学试卷图像与文本…")
        prepared, _ = await asyncio.to_thread(prepare_pdf, body)
        await emit("stage", "正在识别题型、分值与关键题目…")
        generated = await paper_extractor.generate_stream(prepared, exam, profile["grade"], emit)
        if await request.is_disconnected():
            raise asyncio.CancelledError
        report = _paper_record(profile, None, prepared, role, generated)
        await emit("stage", "正在保存结构化试卷数据…")
        return await asyncio.to_thread(_save_paper, report, None, exam, role)

    if "text/event-stream" in request.headers.get("accept", ""):
        return event_stream(stream, (BusinessError, LLMGatewayError, PaperError))
    prepared, _ = prepare_pdf(body)
    try:
        generated = paper_extractor.generate(prepared, exam, profile["grade"])
    except PaperError as exc:
        raise BusinessError(502, "INVALID_PAPER_EXTRACTION", str(exc)) from exc
    return _save_paper(_paper_record(profile, None, prepared, role, generated), None, exam, role)
@router.get(API_PREFIX + "/students/{student_id}/assessments/paper-analyses")
def list_baseline_paper_analyses(student_id: str, role: CurrentRole) -> PaperAnalyses:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        return PaperAnalyses(
            items=[
                row
                for row in domain.paper_analysis_reports(connection, student_id)
                if row.get("stage") == "baseline"
            ]
        )
@router.post(API_PREFIX + "/students/{student_id}/assessments/paper-analyses/{analysis_id}/confirm")
def confirm_baseline_paper_analysis(
    student_id: str, analysis_id: str, role: CurrentRole
) -> PaperAnalysis:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        row = domain.confirm_paper_analysis(connection, student_id, None, analysis_id, ACTORS[role])
        if row is None:
            raise BusinessError(404, "PAPER_ANALYSIS_NOT_FOUND", "没有该试卷分析")
        return PaperAnalysis.model_validate(row)
def student_consultation(connection, profile, role):
    student_id = profile["id"]
    data, snapshot, source = consultation_context(connection, student_id)
    return consultation_view(
        profile,
        data,
        snapshot,
        source,
        domain.consultation(connection, student_id, profile["status"]),
        role,
    )
