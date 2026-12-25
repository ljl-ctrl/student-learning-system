# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import todos

router = APIRouter()
@router.get(API_PREFIX + "/me")
def me(role: CurrentRole) -> Me:
    actions = [
        "student.read",
        "student.create",
        "student.write",
        "timeline.read",
        "followup.write",
        "trial.write",
        "feedback.create",
        "feedback.parse",
        "assessment.read",
        "assessment.write",
        "consultation.read",
        "consultation.write",
        "plan.read",
        "plan.write",
        "exam.read",
        "exam.write",
        "meeting.read",
        "meeting.write",
        "promise.write",
        "package.read",
        "renewal.read",
        "task.read",
    ]
    if role in OPS_ROLES:
        actions += ["management.read", "integration.read", "package.write"]
    if role in BOSS_ROLES:
        actions.append("exam.reminder_rules.write")
    if role == "owner":
        actions.append("campus.all")
    return Me(
        id=ACTORS[role],
        role=role,
        name=ACTOR_NAMES[role],
        campus="全部校区" if role == "owner" else DEMO_CAMPUS,
        today=DEMO_DAY,
        demo=True,
        actions=actions,
    )
@router.get(API_PREFIX + "/tasks")
def tasks(role: CurrentRole) -> TaskList:
    return TaskList(items=todos(role))
def error_response(status, code, message, details=None):
    content = dict(code=code, message=message, request_id=uuid.uuid4().hex)
    if details:
        content["details"] = details
    return JSONResponse(status_code=status, content=content)
async def lifespan(application):
    yield
    dispose_engines()
async def business_error(request, exc):
    return error_response(exc.status, exc.code, exc.message)
async def report_asset_error(request, exc):
    return error_response(502, "REPORT_ASSET_ERROR", str(exc))
async def llm_error(request, exc):
    status = 504 if "Timeout" in exc.error_type else 502
    return await business_error(request, BusinessError(status, "LLM_GATEWAY_ERROR", exc.message))
async def validation_error(request, exc):
    return error_response(422, "INVALID_INPUT", "请检查请求字段、检测题数、身份和幂等键")
