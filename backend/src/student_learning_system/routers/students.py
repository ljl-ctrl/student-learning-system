# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .exams import exams
from .helpers_assessments import consultation_context
from .helpers_class_summaries import save_followup
from .helpers_common import (
    campus_scope,
    check_campus,
    lesson,
    replay_or_conflict,
    require_student,
    roster_names,
    saved,
    scoped_students,
    summary,
    todos,
    write_event,
)
from .helpers_renewals import package_view

router = APIRouter()

@router.get(API_PREFIX + "/students")
def students(
    role: CurrentRole,
    q: str = "",
    grade: str = "",
    page: Page = 1,
    page_size: PageSize = 20,
    quick_filter: StudentQuickFilter | None = None,
    todo: Literal["renewal", "missing", "paper", "feedback"] | None = None,
    subject: str = "",
    owner: str = "",
    followup: Literal["overdue", "today", "scheduled", "none"] | None = None,
) -> StudentList:
    done = saved()
    task_items = todos(role, done=done)
    query = q.strip().casefold()
    today = date.fromisoformat(DEMO_DAY)
    if quick_filter in ("renewal", "missing"):
        todo = quick_filter
    stage_filter = "studying" if quick_filter == "planned" else quick_filter
    enrolled_only = bool(todo) or quick_filter == "active"
    with domain.connect(DATABASE_NAME) as connection:
        profiles = scoped_students(connection, role)
        grade_options = sorted({profile["grade"] for profile in profiles if profile["grade"]})
        owner_options = sorted({profile["owner"] for profile in profiles if profile["owner"]})
        subject_options = sorted(
            {value for profile in profiles for value in profile.get("subjects") or [] if value}
        )
        rows = [
            summary(profile, task_items)
            for profile in profiles
            if (not enrolled_only or profile["stage"] in ACTIVE)
            and grade in ("", profile["grade"])
            and (not subject or subject in (profile.get("subjects") or []))
            and owner in ("", profile["owner"])
            and (
                not followup or student_list_service.followup_status(profile, DEMO_DAY) == followup
            )
            and any(
                query in profile[field].casefold()
                for field in ("id", "name", "school", "grade", "owner")
            )
        ]
        if todo:
            rows = student_list_service.filtered_rows(connection, rows, todo, today, done)
        counts = {stage: sum(row["stage"] == stage for row in rows) for stage in STAGES}
        counts["all"] = len(rows)
        if stage_filter in STAGES:
            rows = [row for row in rows if row["stage"] == stage_filter]
        visible = rows[(page - 1) * page_size : page * page_size]
        if not todo:
            visible = student_list_service.filtered_rows(connection, visible, None, today, done)
    return StudentList(
        stage_counts=counts,
        items=visible,
        total=len(rows),
        page=page,
        page_size=page_size,
        grade_options=grade_options,
        owner_options=owner_options,
        subject_options=subject_options,
    )


@router.get(
    API_PREFIX + "/students/check-duplicate",
    description="授权角色查重；教师只可查本校区，且不返回手机号。",
)
def check_duplicate(role: CurrentRole, name: str = "", phone: str = "") -> DuplicateCheck:
    scope = campus_scope(role)
    with domain.connect(DATABASE_NAME) as connection:
        rows = domain.duplicates(connection, name, phone, campus=scope)
        matches = [
            DuplicateMatch(**{key: row[key] for key in DuplicateMatch.model_fields}) for row in rows
        ]
    return DuplicateCheck(
        matches=matches,
        has_exact_match=any(row.match_type == "exact" for row in matches),
        has_possible_match=any(row.match_type == "possible" for row in matches),
    )
@router.post(API_PREFIX + "/students")
def create_student(body: Enrollment, role: CurrentRole, idempotency_key: IdempotencyKey) -> Detail:
    check_campus(role, body.campus)
    request_digest = domain.digest(["enroll", body.model_dump(mode="json")])
    with domain.connect(DATABASE_NAME, write=True) as connection:
        previous = replay_or_conflict(connection, idempotency_key, request_digest)
        if previous is not None:
            current = require_student(connection, previous["id"], role)
            # Preserve the original creation receipt on retries, including after a stage change.
            if previous.get("stage") not in STAGES:
                previous.update(
                    stage=current["stage"], status=current["stage"], stage_at=current["stage_at"]
                )
            return Detail.model_validate(previous | stage_access(current, role))
        domain.lock_enrollment_phone(connection, body.guardian_phone)
        if not body.allow_duplicate and domain.duplicates(connection, phone=body.guardian_phone):
            raise BusinessError(
                409, "DUPLICATE_STUDENT", "监护人手机号已关联学员，请核对后确认是否继续建档"
            )
        profile = domain.enroll(connection, body.model_dump(mode="json", exclude={"allow_duplicate"}))
        response = Detail(
            **summary(profile, []), **stage_access(profile, role), tasks=[], packages=[]
        )
        domain.remember(
            connection, idempotency_key, request_digest, response.model_dump(mode="json")
        )
        return response
@router.post(API_PREFIX + "/students/{student_id}/stage")
def change_stage(student_id: str, body: StageChange, role: CurrentRole) -> Detail:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        access = stage_access(profile, role)
        if not access["can_manage_stage"]:
            raise BusinessError(403, "FORBIDDEN", "仅负责人或管理人员可确认业务阶段")
        current = profile["stage"]
        target = body.target
        if current != body.expected_stage:
            raise BusinessError(409, "STALE_STAGE", "业务阶段已变更，请刷新档案")
        if current == target and not (target == "enrolled" and body.transfer_to):
            raise BusinessError(409, "INVALID_STAGE", "不支持该阶段变更")
        owner = None
        if body.transfer_to is not None:
            owner = access["transfer_targets"].get(body.transfer_to)
            if not owner or target != "enrolled":
                raise BusinessError(403, "INVALID_TRANSFER", "请选择同校区的班主任或管理人员")
        if target == "enrolled" and current != "enrolled":
            if not body.confirm_baseline:
                raise BusinessError(422, "BASELINE_CONFIRMATION", "请确认入学基线")
            domain.lock_entry_snapshot(connection, profile, ACTORS[role])
        domain.move_student(connection, profile, target, ACTORS[role], owner=owner)
    return detail(student_id, role)
@router.get(API_PREFIX + "/students/{student_id}")
def detail(student_id: str, role: CurrentRole) -> Detail:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        packs = [package_view(row) for row in domain.student_packages(connection, student_id)]
        snapshot = domain.baseline(connection, student_id)
        initial = snapshot["reports"]["comprehensive_diagnosis"]["summary"] if snapshot else ""
        habits_updated_at = domain.habits_updated_at(connection, student_id)
        current_habits = domain.habits(connection, student_id)
        if not current_habits and not habits_updated_at and snapshot:
            current_habits = snapshot["assessment"]["habits_personality"]
        habits = diagnostic.canonical_habits(current_habits)
        changes = diagnostic.habit_observation(habits)
        if snapshot:
            initial_changes = diagnostic.habit_observation(snapshot["assessment"]["habits_personality"])
            if initial_changes and initial_changes not in changes:
                changes = f"入学时：{initial_changes}；近期：{changes}" if changes else initial_changes
        assessment_status = domain.assessment_status(connection, student_id)
        exams = meeting_service.profile_exams(connection, profile, DEMO_DAY)
    task_items = [task for task in todos(role) if task.student_id == student_id]
    return Detail(
        **summary(profile, task_items),
        **stage_access(profile, role),
        tasks=task_items,
        packages=packs,
        initial_summary=initial,
        habit_changes=changes,
        habits_updated_at=habits_updated_at,
        current_habits_personality=habits,
        assessment_status=assessment_status,
        exams=exams,
    )
@router.patch(API_PREFIX + "/students/{student_id}")
def edit_student(student_id: str, body: StudentPatch, role: CurrentRole) -> Detail:
    if body.campus is not None:
        check_campus(role, body.campus)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        profile = require_student(connection, student_id, role)
        if (
            (body.owner and body.owner != profile["owner"])
            or (body.campus and body.campus != profile["campus"])
        ) and role not in OPS_ROLES:
            raise BusinessError(
                403, "FORBIDDEN", "请由管理人员分配校区及负责人，成交交接请使用阶段操作"
            )
        changes = body.model_dump(mode="json", exclude_unset=True, exclude={"habits_personality"})
        domain.update_student_profile(connection, student_id, changes)
        if body.habits_personality is not None:
            observations = diagnostic.canonical_habits(domain.habits(connection, student_id))
            observations.update(diagnostic.canonical_habits(body.habits_personality))
            domain.put_habits(connection, student_id, observations, domain.now())
    return detail(student_id, role)
@router.post(API_PREFIX + "/students/{student_id}/followups")
def add_followup(
    student_id: str,
    body: FollowupInput,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> TimelineEvent:
    return write_event(student_id, body, role, idempotency_key, "followup", save_followup)
@router.get(API_PREFIX + "/lessons/{lesson_id}")
def get_lesson(lesson_id: str, role: CurrentRole) -> Lesson:
    lesson(lesson_id)
    rows = saved()
    roster = []
    names = roster_names(role)
    for student_id in ATTENDANCE:
        if student_id not in names:
            continue
        name = names[student_id]
        attendance = ATTENDANCE[student_id]
        status = (
            "not_required"
            if attendance == "absent"
            else "submitted"
            if student_id in rows
            else "pending"
        )
        roster.append(
            Person(
                student_id=student_id,
                name=name,
                attendance=attendance,
                can_submit=status == "pending",
                receipt=rows.get(student_id),
                student_name=name,
                attendance_status=attendance,
                feedback_status=status,
            )
        )
    return Lesson(
        id=lesson_id,
        subject=SUBJECT,
        teacher="陈老师",
        version=1,
        occurred_at=LESSON_OCCURRED_AT,
        topic=LESSON_TOPIC,
        roster=roster,
    )
@router.post(
    API_PREFIX + "/students/{student_id}/plan/extract",
    description="按学科提取教师原文，仅供预览，不写入草稿或生效版本。",
)
def extract_plan(student_id: str, body: PlanExtractionInput, role: CurrentRole) -> ExtractedPlan:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
    preview = extract_teacher_plan(body)
    if preview is None:
        raise BusinessError(503, "PLAN_AI_UNAVAILABLE", "AI 暂未返回可用结果，请重试或手动录入。")
    if not preview.stages:
        raise BusinessError(
            422, "NO_PLAN_STAGES", "未提取到教学阶段，请核对学科和原文，每次最多提取 30 个阶段。"
        )
    return preview
@router.post(
    API_PREFIX + "/students/{student_id}/plan/generate-draft",
    description="所有角色可生成待确认草稿，不变更当前计划。",
)
def generate_plan_draft(
    student_id: str, role: CurrentRole, body: GenerateDraftInput | None = None
) -> GeneratedPlan:
    subject = body.subject if body else SUBJECT
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        data, _, _ = consultation_context(connection, student_id)
        points = (
            POINTS
            if subject == SUBJECT
            else {
                row["code"]: row["label"]
                for row in (
                    domain.catalog(connection, subject=subject, grade=profile["grade"])
                    or domain.catalog(connection, subject=subject)
                )[:30]
            }
        )
        if not points:
            raise BusinessError(422, "INVALID_SUBJECT", "暂无该科目的教学计划模板")
    content, mode = generate_plan(profile, subject, data, points)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        plan = domain.put_plan_draft(
            connection, student_id, content.model_dump(), ACTORS[role], "ai_draft"
        )
        return GeneratedPlan(plan=plan, mode=mode)
@router.put(
    API_PREFIX + "/students/{student_id}/plan/draft",
    description="所有角色可保存或替换未确认草稿。",
)
def save_plan_draft(student_id: str, body: PlanContent, role: CurrentRole) -> LearningPlan:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id)
        return LearningPlan.model_validate(
            domain.put_plan_draft(connection, student_id, body.model_dump(), ACTORS[role])
        )
@router.post(
    API_PREFIX + "/students/{student_id}/plan/confirm",
    description="所有角色可使用幂等键确认草稿。",
)
def confirm_plan(
    student_id: str,
    role: CurrentRole,
    idempotency_key: IdempotencyKey,
    body: ConfirmPlanInput | None = None,
) -> LearningPlan:
    body = body or ConfirmPlanInput()
    request_digest = domain.digest(["plan.confirm", student_id, body.model_dump(mode="json")])
    with domain.connect(DATABASE_NAME, write=True) as connection:
        previous = replay_or_conflict(connection, idempotency_key, request_digest)
        if previous is not None:
            return LearningPlan.model_validate(previous)
        require_student(connection, student_id)
        plan = domain.confirm_plan(connection, student_id, ACTORS[role], body.adjustment_reason)
        if plan is None:
            raise BusinessError(409, "NO_PLAN_DRAFT", "该生没有待确认教学计划草稿")
        result = LearningPlan.model_validate(plan)
        domain.remember(connection, idempotency_key, request_digest, result.model_dump(mode="json"))
        return result
def stage_access(profile, role):
    # The demo has one account per role. Never accept a free-text transfer target.
    managed = role in OPS_ROLES or profile["owner"] in (ACTORS[role], ACTOR_NAMES[role])
    targets = {
        ACTORS[key]: ACTOR_NAMES[key]
        for key in ("homeroom", "campus_manager", "academic_lead")
        if managed
        and profile["campus"] == DEMO_CAMPUS
        and profile["owner"] not in (ACTORS[key], ACTOR_NAMES[key])
    }
    return dict(can_manage_stage=managed, transfer_targets=targets)
