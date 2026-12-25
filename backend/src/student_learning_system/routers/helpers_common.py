# Shared router helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403


class Mutation:
    def __init__(self, key, operation, role, *target, body=None):
        self.key = key
        payload = body.model_dump(mode="json") if key and body else None
        if isinstance(body, PackageCreate) and payload is not None:
            for field in ("external_system", "external_id", "last_synced_at"):
                if payload[field] is None:
                    del payload[field]
        self.digest = domain.digest([operation, ACTORS[role], target, payload]) if key else None

    def replay(self, connection, model):
        previous = replay_or_conflict(connection, self.key, self.digest) if self.key else None
        return model.model_validate(previous) if previous is not None else None

    def finish(self, connection, response):
        if self.key:
            domain.remember(connection, self.key, self.digest, response.model_dump(mode="json"))
        return response






def lesson(lesson_id):
    if lesson_id != "L001":
        raise BusinessError(404, "LESSON_NOT_FOUND", "没有该课次")


def replay_or_conflict(connection, key, digest):
    try:
        return domain.replay(connection, key, digest)
    except domain.IdempotencyKeyReusedError as exc:
        raise BusinessError(409, "KEY_REUSED", "同一幂等键对应不同请求") from exc


def require_roles(role, allowed):
    if role not in allowed:
        raise BusinessError(403, "FORBIDDEN", "当前角色无权访问该功能")




def require_unfrozen(profile):
    if profile["has_baseline"]:
        raise BusinessError(409, "BASELINE_ALREADY_FROZEN", "该生的入学学情快照已冻结")


def roster_names(role):
    with domain.connect(DATABASE_NAME) as connection:
        return domain.roster_names(connection, ATTENDANCE, campus_scope(role))


def saved():
    return {
        student_id: Receipt.model_validate_json(content)
        for student_id, content in all_feedback(DATABASE_NAME).items()
    }


def scoped_students(connection, role):
    scope = campus_scope(role)
    return [
        profile
        for profile in domain.students(connection)
        if scope is None or profile["campus"] == scope
    ]


def summary(profile, task_items):
    return dict(
        {key: profile.get(key) for key in Summary.model_fields if key != "task_count"},
        task_count=sum(item.student_id == profile["id"] for item in task_items),
    )


def todos(role, *, done=None):
    if done is None:
        done = saved()
    items = [
        Task(
            id="F-" + student_id,
            kind="feedback",
            student_id=student_id,
            name=DEMO_STUDENTS[student_id],
            subject=SUBJECT,
            reason="已到课，待个人反馈",
            due_on=DEMO_DAY,
            object_id="L001",
            action="写反馈",
        )
        for student_id, attendance in ATTENDANCE.items()
        if attendance == "present" and student_id not in done
    ]
    items += [
        Task(
            id="C-1",
            kind="collect_paper",
            student_id="S001",
            name=DEMO_STUDENTS["S001"],
            subject="数学",
            reason="期中试卷尚未收齐",
            due_on="2026-11-15",
            object_id="EX1",
            action="查看档案",
        ),
        Task(
            id="R-1",
            kind="renewal",
            student_id="S001",
            name=DEMO_STUDENTS["S001"],
            subject="数学",
            reason="剩余 12 课时，准备阶段成果",
            due_on="2026-11-17",
            object_id="P1",
            action="查看课包",
        ),
    ]
    with domain.connect(DATABASE_NAME) as connection:
        names = domain.roster_names(connection, ATTENDANCE, campus_scope(role), enrolled_only=True)
        remediation_names = {
            profile["id"]: profile["name"]
            for profile in scoped_students(connection, role)
            if profile.get("stage") in ("enrolled", "studying")
        }
        remediation_names.update(names)
        for row in domain.remediations(connection):
            if row.get("student_id") not in remediation_names or row.get("status") == "mastered":
                continue
            due_items = [
                todo for todo in row.get("retest_todos", [])
                if not todo.get("done")
                and DEMO_DAY <= todo.get("due_on", DEMO_DAY) <= (date.fromisoformat(DEMO_DAY) + timedelta(days=30)).isoformat()
            ]
            if due_items:
                items.append(Task(
                    id=f"RM-{row['id']}",
                    kind="remediation",
                    student_id=row["student_id"],
                    name=remediation_names[row["student_id"]],
                    subject=row.get("subject") or SUBJECT,
                    reason=f"第 {row.get('q_no', '')} 题待复测",
                    due_on=date.fromisoformat(min(item["due_on"] for item in due_items)),
                    object_id=row["id"],
                    action="查看错题复测",
                ))
    return [
        item.model_copy(update={"name": names.get(item.student_id, item.name)})
        for item in items
        if item.student_id in names or item.kind == "remediation"
    ]


def write_event(student_id, body, role, key, operation, writer):
    mutation = Mutation(key, operation, role, student_id, body=body)
    with domain.connect(DATABASE_NAME, write=True) as connection:
        require_student(connection, student_id, role)
        if previous := mutation.replay(connection, TimelineEvent):
            return previous
        event = writer(connection, student_id, body.model_dump(mode="json"))
        if isinstance(body, FollowupInput) and body.kind == "trial":
            profile = require_student(connection, student_id, role)
            if profile["stage"] in ("consulting", "assessed"):
                domain.move_student(connection, profile, "trial", ACTORS[role])
        if event.get("kind") == "feedback" and event.get("status") == "confirmed":
            event["plan_suggestion"] = plans_store.suggestions(connection, student_id, event)
        return mutation.finish(connection, TimelineEvent.model_validate(event))
