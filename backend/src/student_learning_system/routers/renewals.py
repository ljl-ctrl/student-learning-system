# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import Mutation, require_roles, scoped_students
from .helpers_exams import f4_classroom
from .helpers_renewals import package_view
from .students import students

router = APIRouter()
@router.post(API_PREFIX + "/students/{student_id}/packages")
def create_package(
    student_id: str,
    body: PackageCreate,
    role: CurrentRole,
    idempotency_key: OptionalIdempotencyKey = None,
) -> Package:
    require_roles(role, OPS_ROLES)
    mutation = Mutation(idempotency_key, "create-package", role, student_id, body=body)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        if previous := mutation.replay(connection, Package):
            return previous
        row = domain.add_package(connection, student_id, body.model_dump(mode="json"))
        return mutation.finish(connection, package_view(row))
@router.patch(API_PREFIX + "/packages/{package_id}")
def edit_package(package_id: str, body: PackagePatch, role: CurrentRole) -> Package:
    require_roles(role, OPS_ROLES)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        package = domain.package(connection, package_id)
        if not package:
            raise BusinessError(404, "PACKAGE_NOT_FOUND", "没有该课包")
        require_student(connection, package["student_id"], role)
        return package_view(
            domain.update_package(
                connection, package_id, body.model_dump(mode="json", exclude_unset=True)
            )
        )
@router.get(
    API_PREFIX + "/renewals",
    description="所有角色可读；校长仅可查看本校区。每个课包一条，按剩余周数升序。",
)
def list_renewals(role: CurrentRole) -> meeting_service.RenewalList:
    with domain.connect(DATABASE_NAME) as connection:
        students = {
            profile["id"]: profile["name"]
            for profile in scoped_students(connection, role)
            if profile["stage"] in ACTIVE
        }
        packages = [
            item for item in domain.student_packages(connection) if item["student_id"] in students
        ]
        return meeting_service.RenewalList(
            today=date.fromisoformat(DEMO_DAY),
            items=meeting_service.renewal_items(packages, students),
        )
@router.get(
    API_PREFIX + "/renewals/{student_id}/materials",
    description="所有角色按档案证据查看待确认材料；校长仅可查看本校区。",
)
def get_renewal_materials(student_id: str, role: CurrentRole) -> meeting_service.RenewalMaterials:
    today = date.fromisoformat(DEMO_DAY)
    receipt, lesson_record = f4_classroom(student_id)
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id)
        packages = meeting_service.renewal_items(
            domain.student_packages(connection, student_id), {student_id: profile["name"]}
        )
        data = meeting_service.StudentEvidence(connection, profile, receipt, lesson_record, today)
    return meeting_service.renewal_materials(data, packages, today)
@router.post(
    API_PREFIX + "/renewals/{student_id}/report", description="手动生成并存档一份七部分报告。"
)
def generate_renewal_report(student_id: str, role: CurrentRole) -> RenewalReportView:
    with domain.connect(DATABASE_NAME) as connection:
        profile = require_student(connection, student_id, role)
        data = phase_c.evidence(connection, profile, full_history=True)
    report = phase_c.generate_report(data)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        return RenewalReportView.model_validate(
            phase_c_store.save_report(connection, student_id, ACTORS[role], **report)
        )
@router.get(
    API_PREFIX + "/renewals/{student_id}/reports", description="只读历史报告，最新生成的排在前面。"
)
def list_renewal_reports(student_id: str, role: CurrentRole) -> list[RenewalReportView]:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        return [
            RenewalReportView.model_validate(row)
            for row in phase_c_store.reports(connection, student_id)
        ]
@router.get(
    API_PREFIX + "/renewals/{student_id}/records", description="只读续课跟进，按沟通日期倒序。"
)
def list_renewal_records(student_id: str, role: CurrentRole) -> list[RenewalRecordView]:
    with domain.connect(DATABASE_NAME) as connection:
        require_student(connection, student_id, role)
        return [
            RenewalRecordView.model_validate(row)
            for row in phase_c_store.records(connection, student_id)
        ]
@router.post(API_PREFIX + "/renewals/{student_id}/records", description="新增人工续课沟通与跟进记录。")
def add_renewal_record(
    student_id: str, body: RenewalRecordInput, role: CurrentRole
) -> RenewalRecordView:
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        return RenewalRecordView.model_validate(
            phase_c_store.save_record(
                connection, student_id, ACTORS[role], body.model_dump(mode="json")
            )
        )
