# Router endpoints moved without changing their declarations or handler bodies.
# ruff: noqa: F401,F403,F405
from fastapi import APIRouter

from .deps import *  # noqa: F403
from .helpers_common import require_roles, saved

router = APIRouter()
@router.get(
    API_PREFIX + "/management/overview",
    description="机构负责人、校长、教务可读；校长仅返回本校区数据。",
)
def management_overview(role: CurrentRole) -> ops.ManagementOverview:
    require_roles(role, OPS_ROLES)
    receipts = saved()
    with domain.connect(DATABASE_NAME) as connection:
        return ops.build_management_overview(
            role,
            campus_scope(role),
            connection=connection,
            today=date.fromisoformat(DEMO_DAY),
            receipts=receipts,
        )
@router.get(
    API_PREFIX + "/integrations/status",
    description="机构负责人、校长、教务可查看配置状态；不返回凭据。",
)
def integrations_status(role: CurrentRole) -> ops.IntegrationStatus:
    require_roles(role, OPS_ROLES)
    return ops.integration_status(DATABASE_NAME)
