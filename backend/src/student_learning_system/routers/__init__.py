from fastapi import FastAPI

from . import (
    assessment_reports,
    assessments,
    class_summaries,
    coach,
    coach_sessions,
    exam_alignments,
    exam_reviews,
    exams,
    meetings,
    operations,
    parent_meetings,
    renewals,
    student_profile,
    students,
    study_plans,
    workbench,
)


def register_routers(app: FastAPI) -> None:
    app.include_router(workbench.router)
    app.include_router(students.router)
    app.include_router(student_profile.router)
    app.include_router(assessments.router)
    app.include_router(assessment_reports.router)
    app.include_router(study_plans.router)
    app.include_router(class_summaries.router)
    app.include_router(exams.router)
    app.include_router(exam_alignments.router)
    app.include_router(exam_reviews.router)
    app.include_router(meetings.router)
    app.include_router(parent_meetings.router)
    app.include_router(renewals.router)
    app.include_router(operations.router)
    app.include_router(coach.router)
    app.include_router(coach_sessions.router)
