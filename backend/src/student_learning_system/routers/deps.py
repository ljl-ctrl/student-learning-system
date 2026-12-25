# Shared router dependencies and common request helpers.
# ruff: noqa: F401
import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from html import escape
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, Form, Header, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from PIL import Image
from pydantic import Json, ValidationError

from student_learning_system import config as config
from student_learning_system.agents.class_feedback import service as class_feedback
from student_learning_system.agents.class_feedback.schemas import (
    FeedbackDraftInput,
    FeedbackDraftView,
    ParentCard,
)
from student_learning_system.agents.diagnosis import context as diagnosis_context
from student_learning_system.agents.diagnosis import service as diagnosis_agent
from student_learning_system.agents.exam_alignment import context as alignment_context
from student_learning_system.agents.exam_alignment import service as alignment_agent
from student_learning_system.agents.exam_alignment.schemas import (
    ExamAlignmentGenerateInput,
    ExamAlignmentReportView,
    TargetQuestionInput,
)
from student_learning_system.agents.exam_alignment.scoring import AlignmentScoreError
from student_learning_system.agents.lesson_summary import service as lesson_summary_agent
from student_learning_system.agents.lesson_summary.schemas import (
    LegacyLessonSummaryExtractOutput,
    LessonSummaryConfirmInput,
    LessonSummaryDraftInput,
    LessonSummaryDraftResponse,
    LessonSummaryRevisionInput,
    StructuredLessonSummary,
)
from student_learning_system.agents.lesson_summary.validator import validate_extract
from student_learning_system.agents.paper_analysis import extraction as paper_extractor
from student_learning_system.agents.paper_analysis import service as paper_agent
from student_learning_system.agents.paper_analysis.report import PaperReport
from student_learning_system.agents.paper_analysis.schemas import PaperExtraction
from student_learning_system.agents.paper_analysis.scoring import PaperError
from student_learning_system.agents.teaching_plan import parser as plan_parser
from student_learning_system.agents.teaching_plan import schemas as teaching
from student_learning_system.agents.teaching_plan import service as teaching_service
from student_learning_system.core.exceptions import BusinessError
from student_learning_system.integrations import llm_gateway
from student_learning_system.integrations.llm_gateway import LLMGatewayError
from student_learning_system.models.api import (
    AssessmentEvent,
    Attendance,
    Detail,
    DuplicateCheck,
    DuplicateMatch,
    Error,
    FollowupInput,
    FreeFeedback,
    Input,
    Lesson,
    Me,
    Package,
    PackageCreate,
    PackagePatch,
    Person,
    Receipt,
    Role,
    StageChange,
    StudentList,
    StudentPatch,
    StudentQuickFilter,
    Summary,
    Task,
    TaskList,
    Timeline,
    TimelineEvent,
)
from student_learning_system.models.entities import ExamAlignmentReport, ExamAlignmentUpload
from student_learning_system.models.student_stage import ACTIVE, STAGES
from student_learning_system.repositories import coach_store, parent_meeting_store
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import profile_phase_c_store as phase_c_store
from student_learning_system.repositories import teaching_plan_store as plans_store
from student_learning_system.repositories.feedback_store import (
    FeedbackConflictError,
    all_feedback,
    archive_feedback,
)
from student_learning_system.repositories.mysql_store import dispose_engines
from student_learning_system.schemas.assessment import (
    AdviceInput,
    AdviceResult,
    DiagnosticInput,
    DiagnosticReportView,
    LegacyAssessmentCatalog,
)
from student_learning_system.schemas.class_summary import PastedSummary
from student_learning_system.schemas.coach import (
    CoachCaseCreate,
    CoachCaseView,
    CoachChatStreamRequest,
    CoachRecordStreamRequest,
    CoachReviewStreamRequest,
    CoachSaveFollowupRequest,
    CoachSessionCreate,
    CoachSessionPatch,
    CoachSessionView,
    LearnTrack,
)
from student_learning_system.schemas.exam import (
    ExamCell,
    ExamScore,
    PaperAnalyses,
    PaperAnalysis,
    PaperAnalysisInput,
    StudentExamMatrix,
    SubjectRecordInput,
)
from student_learning_system.schemas.feedback import (
    InternalEvidence,
    ParseInput,
    ParseResponse,
)
from student_learning_system.schemas.renewal import (
    AISummary,
    RenewalRecordInput,
    RenewalRecordView,
    RenewalReportView,
    ScoreOverview,
)
from student_learning_system.services import catalog_exam_service as catalog_service
from student_learning_system.services import (
    coach_kb_service,
    coach_service,
    paper_renderer,
    parent_meeting_renderer,
    parent_meeting_service,
    pdf_processor,
    report_pdf_service,
    student_list_service,
)
from student_learning_system.services import diagnostic_service as diagnostic
from student_learning_system.services import exam_review_service as review
from student_learning_system.services import meeting_renewal_service as meeting_service
from student_learning_system.services import operations_service as ops
from student_learning_system.services import paper_analysis_service as paper_analysis
from student_learning_system.services import profile_phase_c_service as phase_c
from student_learning_system.services.assessment_service import (
    DIMENSIONS,
    ArchiveInput,
    ArchiveResult,
    Assessment,
    AssessmentData,
    Assessments,
    BaselineSnapshot,
    Enrollment,
    HabitsInput,
    HabitsUpdate,
    ReportDraft,
    StudentProfile,
    generate_reports,
    meaningful,
    normalize_reports,
)
from student_learning_system.services.feedback_parser import POINTS, SUBJECT, parse_feedback
from student_learning_system.services.generation_stream import event_stream
from student_learning_system.services.plan_service import (
    ConfirmPlanInput,
    ConsultationInput,
    ConsultationView,
    ExtractedPlan,
    GeneratedPlan,
    GenerateDraftInput,
    LearningPlan,
    PlanContent,
    PlanExtractionInput,
    PlanView,
    compute_plan_progress,
    consultation_view,
    extract_teacher_plan,
    generate_plan,
)

DATABASE_NAME = domain.database_name()
ACTORS = {
    "owner": "O1",
    "campus_manager": "CM1",
    "academic_lead": "AL1",
    "homeroom": "H1",
    "consultant": "C1",
}
ACTOR_NAMES = {
    "owner": "赵总",
    "campus_manager": "孙校长",
    "academic_lead": "李教务",
    "homeroom": "周班主任",
    "consultant": "王顾问",
}
BOSS_ROLES = ("owner", "campus_manager")
OPS_ROLES = (*BOSS_ROLES, "academic_lead")
DEMO_DAY = domain.DEMO_DAY
API_PREFIX = "/api/v1"
LLM_ERROR_RESPONSES = {502: {"model": Error}, 504: {"model": Error}}
DEMO_STUDENTS = {"S001": "小禾（演示）", "S002": "小川（演示）", "S003": "小林（演示）"}
ATTENDANCE: dict[str, Attendance] = {"S001": "present", "S002": "present", "S003": "absent"}
LESSON_OCCURRED_AT = f"{DEMO_DAY}T10:00:00+08:00"
LESSON_TOPIC = "一次函数图像与应用"
DEMO_CAMPUS = "演示校区"
Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
TEACHING_PATH = API_PREFIX + "/students/{student_id}/teaching-plans"
LESSON_SUMMARY_PATH = API_PREFIX + "/students/{student_id}/lesson-summaries"
LINK_PATH = API_PREFIX + "/students/{student_id}/lesson-summaries/{summary_id}/plan"
REVIEW_PATH = API_PREFIX + "/students/{student_id}/exams/{exam_id}"
PAPER_RESPONSES = {**LLM_ERROR_RESPONSES, 200: {"content": {"text/event-stream": {}}}}
PAPER_FILES = API_PREFIX + "/students/{student_id}/paper-analyses/{analysis_id}"
ALIGNMENT_PATH = API_PREFIX + "/students/{student_id}/exam-alignments"
ALIGNMENT_FILES = ALIGNMENT_PATH + "/{alignment_id}"
def campus_scope(role):
    return DEMO_CAMPUS if role == "campus_manager" else None


def require_student(connection, student_id, role=None):
    profile = domain.student(connection, student_id)
    if profile is None:
        raise BusinessError(404, "STUDENT_NOT_FOUND", "没有该学生")
    check_campus(role, profile["campus"])
    return profile


def check_campus(role, campus):
    scope = campus_scope(role)
    if scope is not None and campus != scope:
        raise BusinessError(403, "CAMPUS_FORBIDDEN", "无权访问其他校区学员")


def identity(request: Request, x_demo_role: Role = Header("homeroom")) -> Role:
    if campus_scope(x_demo_role) is not None:
        student_id = request.path_params.get("student_id")
        if student_id is not None:
            with domain.connect(DATABASE_NAME) as connection:
                require_student(connection, student_id, x_demo_role)
        else:
            for param, lookup in (
                ("package_id", domain.package),
                ("promise_id", domain.promise),
                ("remediation_id", domain.remediation),
            ):
                if param in request.path_params:
                    with domain.connect(DATABASE_NAME) as connection:
                        record = lookup(connection, request.path_params[param])
                        if record is not None:
                            require_student(connection, record["student_id"], x_demo_role)
    return x_demo_role

CurrentRole = Annotated[Role, Depends(identity)]

IdempotencyKey = Annotated[str, Header(min_length=8, max_length=128, pattern="^[a-zA-Z0-9._-]+$")]

OptionalIdempotencyKey = Annotated[
    str | None, Header(min_length=8, max_length=128, pattern="^[a-zA-Z0-9._-]+$")
]



class LessonSummaryEvent(TimelineEvent):
    lesson_extract: StructuredLessonSummary | LegacyLessonSummaryExtractOutput
    needs_review: bool
class ConfirmedLessonSummary(LessonSummaryEvent):
    completed_plan_items: int
class StudentTimeline(Timeline):
    items: list[AssessmentEvent | LessonSummaryEvent | TimelineEvent]
