# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import saved

router = APIRouter()
@router.get(API_PREFIX + "/students/{student_id}/ai-summary", description="只读已存摘要与记录统计。")
def get_ai_summary(student_id: str, role: CurrentRole) -> AISummary:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        row = phase_c_store.summary(connection, student_id)
        stats = phase_c_store.source_stats(
            connection, student_id, row["source_latest_at"] if row else None
        )
        return phase_c.summary_view(student_id, row, stats)
@router.post(API_PREFIX + "/students/{student_id}/ai-summary", description="手动生成并覆盖学情摘要。")
def generate_ai_summary(student_id: str, role: CurrentRole) -> AISummary:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        generated_at = domain.now()
        count, latest, _ = phase_c_store.source_stats(connection, student_id)
        data, report = phase_c.summary_evidence(connection, profile)
        if not any(data.get(key) for key in ("最新入学测评报告", "实际成绩", "近期学习与沟通", "近期课堂反馈")):
            raise BusinessError(422, "NO_LEARNING_EVIDENCE", "完成入学测评或录入学习记录后再生成摘要")
    text, mode = phase_c.generate_summary(data, grade=profile["grade"])
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        row = phase_c_store.save_summary(
            connection,
            student_id,
            summary_text=text,
            mode=mode,
            generated_at=generated_at,
            generated_by=ACTORS[role],
            source_record_count=count,
            source_latest_at=latest,
            source_report_id=report["id"] if report else None,
            source_kind="manual",
        )
    return phase_c.summary_view(
        student_id, row, (row["source_record_count"], row["source_latest_at"], 0)
    )
@router.delete(API_PREFIX + "/students/{student_id}/ai-summary", status_code=204)
def delete_ai_summary(student_id: str, role: CurrentRole):
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        phase_c_store.delete_summary(connection, student_id)
    return Response(status_code=204)
@router.get(
    API_PREFIX + "/students/{student_id}/score-overview",
    description="按科目读取基线、最新成绩与目标。",
)
def get_score_overview(student_id: str, role: CurrentRole) -> ScoreOverview:
    with domain.connect(DATABASE_NAME) as connection:
        return phase_c.score_overview(connection, require_student(connection, student_id, role))
@router.get(API_PREFIX + "/students/{student_id}/baseline")
def get_baseline(student_id: str, role: CurrentRole) -> BaselineSnapshot:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id)
        snapshot = domain.baseline(connection, student_id)
        if snapshot is None:
            raise BusinessError(404, "BASELINE_NOT_FOUND", "该生尚未归档入学学情快照")
        return BaselineSnapshot.model_validate(snapshot)
@router.patch(API_PREFIX + "/students/{student_id}/habits")
def patch_habits(student_id: str, body: HabitsInput, role: CurrentRole) -> HabitsUpdate:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id)
        observations = diagnostic.canonical_habits(domain.habits(connection, student_id))
        observations.update(diagnostic.canonical_habits(body.habits_personality))
        updated_at = domain.now()
        domain.put_habits(connection, student_id, observations, updated_at)
        return HabitsUpdate(
            student_id=student_id,
            habits_personality=observations,
            updated_at=updated_at,
        )
@router.get(API_PREFIX + "/students/{student_id}/timeline")
def timeline(
    student_id: str, role: CurrentRole, page: Page = 1, page_size: PageSize = 20
) -> StudentTimeline:
    from student_learning_system.services.timeline_service import build_student_timeline

    return build_student_timeline(
        DATABASE_NAME,
        student_id,
        page=page,
        page_size=page_size,
        require_student=require_student,
        receipt=saved().get(student_id),
        lesson_occurred_at=LESSON_OCCURRED_AT,
        lesson_event_cls=LessonSummaryEvent,
        timeline_cls=StudentTimeline,
    )
