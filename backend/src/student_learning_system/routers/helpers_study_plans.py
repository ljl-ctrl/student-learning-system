# Domain-specific route helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403


def mutate_plan(student_id, role, operation, *args):
    try:
        with domain.connect(DATABASE_NAME, write=True) as connection:
            require_student(connection, student_id, role)
            return operation(connection, student_id, *args)
    except plans_store.PlanConflictError as exc:
        raise BusinessError(409, "STALE_PLAN", str(exc)) from exc
    except ValueError as exc:
        raise BusinessError(404, "PLAN_NOT_FOUND", str(exc)) from exc
