# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

import json
import re
from collections import defaultdict, deque
from copy import deepcopy

from student_learning_system.agents.teaching_plan import linker
from student_learning_system.agents.teaching_plan.schemas import TeachingPlanContent
from student_learning_system.agents.teaching_plan.validator import validate_plan
from student_learning_system.models.entities import Student, StudentEvent
from student_learning_system.models.entities import TeachingPlan as Plan
from student_learning_system.models.entities import TeachingPlanAdjustment as Adjustment
from student_learning_system.models.entities import TeachingPlanGroup as Group
from student_learning_system.models.entities import TeachingPlanItem as Item
from student_learning_system.models.entities import TeachingPlanSource as Source
from student_learning_system.models.entities import TeachingPlanSummaryLink as Link
from student_learning_system.services.diagnostic_service import normalize_subject_name

from ._repo_registry import register as _register
from .common_repo import *


def _plan(row):
    data = as_dict(row)
    if data is not None:
        data["stages"] = json.loads(data.pop("stages_json"))
    return data

def plans(session, student_id):
    return [
        _plan(row)
        for row in session.scalars(
            select(db.LearningPlan)
            .where(db.LearningPlan.student_id == student_id)
            .order_by(db.LearningPlan.version.desc())
        )
    ]

def put_plan_draft(session, student_id, data, actor, source=None):
    _student_row(session, student_id, lock=True)
    row = select_one(
        session,
        db.LearningPlan,
        db.LearningPlan.student_id == student_id,
        db.LearningPlan.status == "draft",
    )
    values = dict(
        subject=data["subject"],
        title=data["title"],
        stages_json=encode(data["stages"]),
        adjustment_reason=data["adjustment_reason"],
    )
    if row is None:
        # Version is per student, so this uses the (student_id, version) index
        # under the student's row lock rather than a global number allocator.
        last = session.scalar(
            select(db.LearningPlan.version)
            .where(db.LearningPlan.student_id == student_id)
            .order_by(db.LearningPlan.version.desc())
            .limit(1)
        )
        row = add(
            session,
            db.LearningPlan,
            id=uuid4().hex,
            student_id=student_id,
            version=(last or 0) + 1,
            status="draft",
            created_from=source or "manual",
            created_by=actor,
            created_at=now(),
            **values,
        )
    else:
        for field, value in values.items():
            setattr(row, field, value)
        row.created_from = source or row.created_from
    return _plan(row)

def confirm_plan(session, student_id, actor, reason):
    _student_row(session, student_id, lock=True)
    draft = select_one(
        session,
        db.LearningPlan,
        db.LearningPlan.student_id == student_id,
        db.LearningPlan.status == "draft",
    )
    if draft is None:
        return None
    current = select_one(
        session,
        db.LearningPlan,
        db.LearningPlan.student_id == student_id,
        db.LearningPlan.status == "confirmed",
    )
    if current is not None:
        current.status = "superseded"
        session.flush()  # Release the unique current-plan slot before confirming.
    stamp = now()
    draft.status, draft.confirmed_at, draft.confirmed_by = "confirmed", stamp, actor
    if reason is not None:
        draft.adjustment_reason = reason
    event = dict(
        kind="assessment",
        occurred_at=stamp,
        source_id=draft.id,
        revision=draft.version,
        text=f"教学计划 v{draft.version} 已确认",
        observations=[],
        next_action="查看当前教学计划",
        report_refs=[],
    )
    add(
        session,
        db.StudentEvent,
        source_id=draft.id,
        student_id=student_id,
        occurred_at=stamp,
        event=encode(event),
    )
    return _plan(draft)

class PlanConflictError(ValueError):
    pass

def uid():
    return uuid4().hex

def timestamp():
    return datetime.now().astimezone().isoformat()

def lock_student(session, sid):
    select_one(session, Student, Student.id == sid, lock=True)

def _current_group(session, sid, group_id):
    return select_one(session, Plan, Plan.student_id == sid, Plan.current_group == group_id)

def _target(session, sid, plan_id):
    row = _current_group(session, sid, plan_id)
    if row:
        return row
    # Older callers used the current revision ID for status and source requests.
    row = session.get(Plan, plan_id)
    if not row or row.student_id != sid:
        raise ValueError("找不到该教学计划")
    if not row.is_active:
        raise PlanConflictError("计划已有新版本，请刷新后重试")
    return row

def _token(row):
    return row.change_token or row.id

def _check_base(row, version=None, token=None):
    if (version is not None and version != (row.version if row else 0)) or (
        token is not None and (not row or token != _token(row))
    ):
        raise PlanConflictError("计划已更新，请刷新后重新复核")

def _published(row):
    return dict(id=row.id, plan_id=row.plan_group_id, version=row.version, change_token=_token(row))

def _content(row):
    return TeachingPlanContent.model_validate(row.snapshot["plan"])

def current(session, sid, subject, event=None):
    """Select one current plan for a lesson, preferring active plans and the same teacher."""
    rows = session.execute(
        select(Plan, Group.plan_status).join(Group)
        .where(Plan.student_id == sid, Plan.subject == normalize_subject_name(subject), Plan.is_active.is_(True))
        .order_by(Group.created_at.desc(), Group.id.desc())
    ).all()
    if not rows:
        return None
    event = event or {}
    linkage = (event.get("lesson_extract") or {}).get("plan_linkage") or {}
    item_ids = {item.get("plan_item_id") for item in linkage.get("matched_items") or []}
    teacher = event.get("teacher_name") or event.get("teacher") or ""
    if not teacher:
        label = re.search(
            r"(?:授课老师|授课教师|任课老师|任课教师|教师|老师)[：:]\s*([^\s，。；,;]+)",
            event.get("raw_note") or event.get("text") or "",
        )
        teacher = label.group(1) if label else ""
    teacher = linker.canonical(teacher.removesuffix("老师"))

    def rank(entry):
        row, status = entry
        plan = _content(row)
        name = linker.canonical((plan.teacher_name or "").strip().removesuffix("老师"))
        explicit = len(item_ids.intersection(row.snapshot["item_ids"]))
        hits = linker.match(plan, event, include_score=True)
        return (status == "active", bool(teacher and teacher == name), explicit,
                max((hit["score"] for hit in hits), default=0), len(hits))

    row, status = max(rows, key=rank)
    if status != "active" and not any(rank((row, status))[2:]):
        return None
    return row

def original(session, sid, plan_id):
    row = _current_group(session, sid, plan_id)
    return session.scalar(
        select(Source)
        .join(Plan, Plan.source_id == Source.id)
        .where(Plan.id == (row.id if row else plan_id), Plan.student_id == sid)
    )

def _normalised_snapshot(snapshot):
    """Read old flat snapshots through the current compatible schema."""
    plan = validate_plan(
        TeachingPlanContent.model_validate(snapshot["plan"]), allow_empty=True, preserve_sequence=True,
    )
    return {"item_ids": list(snapshot.get("item_ids", [])), "plan": plan.model_dump()}

def plan_versions(session, sid, *, current_only=False):
    versions = []
    query = (
        select(Plan, Group, Source.filename)
        .join(Group).outerjoin(Source)
        .where(Plan.student_id == sid)
        .order_by(Group.created_at.desc(), Group.id.desc(), Plan.version.desc())
    )
    if current_only:
        query = query.where(Plan.is_active.is_(True))
    for plan, group, name in session.execute(query):
        versions.append(
            dict(
                **_published(plan),
                is_active=plan.is_active,
                filename=name,
                plan_status=group.plan_status,
                terminated_reason=group.terminated_reason,
                terminated_at=group.terminated_at,
                created_at=group.created_at,
                **_normalised_snapshot(plan.snapshot),
            )
        )
    return versions

def list_plans(session, sid):
    adjustments = [
        dict(**as_dict(row), plan_group_id=group_id)
        for row, group_id in session.execute(
            select(Adjustment, Plan.plan_group_id)
            .join(Plan)
            .where(Plan.student_id == sid)
            .order_by(Adjustment.adjusted_at.desc())
        )
    ]
    links = [
        dict(**as_dict(row), lesson_date=date[:10])
        for row, date in session.execute(
            select(Link, StudentEvent.occurred_at)
            .join(Plan)
            .join(StudentEvent, StudentEvent.source_id == Link.lesson_summary_id)
            .where(Plan.student_id == sid)
            .order_by(StudentEvent.occurred_at.desc())
        )
    ]
    return dict(versions=plan_versions(session, sid), adjustments=adjustments, links=links)

def exam_plan_materials(session, sid):
    materials = []
    for row in plan_versions(session, sid, current_only=True):
        plan = row["plan"]
        pairs = [
            (key, item) for key, item in zip(row["item_ids"], plan["items"], strict=True)
            if row["plan_status"] != "terminated" or item["status"] == "completed"
        ]
        items = [item for _, item in pairs]
        materials.append(dict(
            id=row["plan_id"], revision_id=row["id"], version=row["version"],
            title=plan["title"], subject=plan["subject"], grade=plan["grade"],
            teacher_name=plan["teacher_name"], term=plan["term"], plan_status=row["plan_status"],
            completed_sessions=sum(item["planned_sessions"] for item in items if item["status"] == "completed"),
            total_sessions=sum(item["planned_sessions"] for item in plan["items"]),
            items=items, item_ids=[key for key, _ in pairs],
        ))
    return materials

def _identity(old, plan, ids):
    prior = old.snapshot if old else {"item_ids": [], "plan": {"items": []}}
    if ids is not None:
        used = [k for k in ids if k is not None]
        if (
            len(ids) != len(plan.items)
            or len(set(used)) != len(used)
            or not set(used) <= set(prior["item_ids"])
        ):
            raise ValueError("课次编号与当前版本不匹配")
        return [k or uid() for k in ids]
    by_topic = defaultdict(deque)
    for key, item in zip(prior["item_ids"], prior["plan"]["items"], strict=True):
        by_topic[item["topic"]].append(key)
    return [by_topic[i.topic].popleft() if by_topic[i.topic] else uid() for i in plan.items]

def diff_summary(old, snapshot):
    before = _normalised_snapshot(old.snapshot) if old else {"item_ids": [], "plan": {"items": []}}

    def indexed(data):
        return dict(zip(data["item_ids"], data["plan"]["items"], strict=True))

    def totals(data):
        sessions = sum(i["planned_sessions"] for i in data.values())
        hours = sum(i.get("planned_hours") or 0 for i in data.values())
        return f"{sessions} 次 / {hours:g} 课时"

    a, b = indexed(before), indexed(snapshot)
    changes = [
        f"新增 {len(b.keys() - a.keys())} 项，删除 {len(a.keys() - b.keys())} 项",
        f"{totals(a)} → {totals(b)}",
    ]
    changes.extend(f"删除 #{item['seq']} {item['topic']}" for key, item in a.items() if key not in b)
    for key, item in b.items():
        if key not in a or a[key] == item:
            continue
        labels = {
            "status": "状态",
            "topic": "主题",
            "planned_hours": "课时",
            "phase_name": "阶段",
            "planned_sessions": "次数",
            "seq": "序号",
        }
        details = [
            f"{label} {a[key][k]} → {item[k]}"
            for k, label in labels.items()
            if a[key][k] != item[k]
        ]
        changes.append(f"#{item['seq']} " + ("，".join(details) or "重点或备注更新"))
    if old and any(
        v != before["plan"].get(k)
        for k, v in snapshot["plan"].items()
        if k not in ("items", "stages", "extraction_warnings")
    ):
        changes.append("计划信息或规划文字更新")
    return "；".join(changes)

def record(session, plan, actor, reason, summary, previous):
    add(
        session,
        Adjustment,
        id=uid(),
        plan_id=plan.id,
        from_version=previous,
        to_version=plan.version,
        operator=actor,
        adjusted_at=timestamp(),
        reason=reason,
        diff_summary=summary,
    )

def publish(session, sid, old, plan, actor, reason, ids=None, source_id=None, group_id=None):
    if any(i.planned_hours is None for i in plan.items):
        raise ValueError("请补全每次计划课时")
    keys = _identity(old, plan, ids)
    snapshot = dict(item_ids=keys, plan=plan.model_dump())
    if old:
        old.is_active = False
        session.flush()
        group_id = old.plan_group_id
    else:
        group_id = group_id or uid()
        add(session, Group, id=group_id, student_id=sid, created_at=timestamp())
    previous = old.version if old else 0
    row = add(
        session,
        Plan,
        id=uid(),
        student_id=sid,
        plan_group_id=group_id,
        subject=plan.subject,
        version=previous + 1,
        is_active=True,
        snapshot=snapshot,
        source_id=source_id,
    )
    existing = set(old.snapshot["item_ids"]) if old else set()
    session.add_all(Item(id=k, first_plan_id=row.id) for k in keys if k not in existing)
    record(session, row, actor, reason, diff_summary(old, snapshot), previous)
    return row

def confirm(session, sid, body, actor, filename=None, content=None):
    lock_student(session, sid)
    old = _target(session, sid, body.plan_id) if body.plan_id else None
    _check_base(old, body.base_version, body.change_token)
    if not old and body.creation_id:
        existing = session.get(Group, body.creation_id)
        if existing:
            if existing.student_id != sid:
                raise PlanConflictError("新增请求已失效，请重新打开导入窗口")
            return _published(_current_group(session, sid, existing.id))
    if old and session.get(Group, old.plan_group_id).plan_status == "terminated":
        raise PlanConflictError("请先将计划恢复为进行中")
    previous_plan = _content(old) if old else None
    incoming = body.plan.model_copy(update={"stages": None}) if not body.plan.items else body.plan
    if previous_plan and body.previous_item_ids is not None:
        # For a manual edit, totals reflect the remaining editable rows.
        incoming = incoming.model_copy(update={
            "declared_total_sessions": sum(item.planned_sessions for item in incoming.items) or None,
            "declared_total_hours": sum(item.planned_hours or 0 for item in incoming.items) or None,
            "actionable_warnings": [
                warning for warning in incoming.actionable_warnings if warning.code != "TOTAL_MISMATCH"
            ],
        })
    plan = validate_plan(incoming, allow_empty=bool(old and not incoming.items))
    if not plan.title.strip():
        raise ValueError("请填写计划名称")
    if old and old.subject != plan.subject:
        raise ValueError("重传或调整必须与当前计划科目一致")
    if plan.actionable_warnings and not body.warnings_acknowledged:
        raise ValueError("请确认复核提示：" + "；".join(w.message for w in plan.actionable_warnings))
    ids = _identity(old, plan, body.previous_item_ids) if old else None
    if previous_plan:
        before = dict(zip(old.snapshot["item_ids"], previous_plan.items, strict=True))
        removed_completed = any(item.status == "completed" and key not in ids for key, item in before.items())
        if removed_completed and not body.completed_removals_acknowledged:
            raise ValueError("本次调整会删除已完成课次，请确认后再保存")
        if body.previous_item_ids is None:
            for key, item in zip(ids, plan.items, strict=True):
                if key in before and before[key].status == "completed":
                    item.status = "completed"
            plan = validate_plan(plan, allow_empty=True)
        # Only IDs already in this plan may be supplied to publish().
        ids = [key if key in before else None for key in ids]
    elif body.previous_item_ids is not None:
        raise ValueError("新增计划不能沿用其他计划的课次")
    source_id = old.source_id if old and body.previous_item_ids is not None else None
    if filename:
        source_id = add(session, Source, id=uid(), filename=filename, content=content).id
    reason = body.reason.strip() or ("调整教学计划" if old else "新增教学计划")
    row = publish(session, sid, old, plan, actor, reason, ids, source_id, body.creation_id)
    return _published(row)

def _save_progress(session, row, plan, actor, reason):
    before = _content(row)
    snapshot = deepcopy(row.snapshot)
    stored_items = snapshot["plan"].get("items")
    if not stored_items:
        stored_items = [item.model_dump() for item in before.items]
        snapshot["plan"]["items"] = stored_items
    changes = []
    changed_statuses = {}
    for stored, old, item in zip(stored_items, before.items, plan.items, strict=True):
        if old.status != item.status:
            stored["status"] = item.status
            changed_statuses[item.seq] = item.status
            changes.append(f"#{item.seq} {item.topic} 状态 {old.status} → {item.status}")
    for stage in snapshot["plan"].get("stages") or []:
        for item in stage.get("items") or []:
            if item.get("seq") in changed_statuses:
                item["status"] = changed_statuses[item["seq"]]
    row.snapshot = snapshot
    row.change_token = uid()
    record(session, row, actor, reason, "；".join(changes), row.version)
    return row

def update_statuses(session, sid, plan_id, body, actor):
    lock_student(session, sid)
    row = _target(session, sid, plan_id)
    _check_base(row, token=body.change_token)
    if session.get(Group, row.plan_group_id).plan_status == "terminated":
        raise PlanConflictError("请先将计划恢复为进行中")
    plan = _content(row)
    items = dict(zip(row.snapshot["item_ids"], plan.items, strict=True))
    changes = {change.plan_item_id: change.status for change in body.changes}
    if len(changes) != len(body.changes) or not changes.keys() <= items.keys():
        raise ValueError("课次编号重复或不属于当前计划")
    changed = False
    for key, status in changes.items():
        if items[key].status != status:
            items[key].status = status
            changed = True
    if changed:
        _save_progress(session, row, plan, actor, "手动调整课次状态")
    return _published(row)

def change_lifecycle(session, sid, plan_id, body, actor):
    lock_student(session, sid)
    row = _target(session, sid, plan_id)
    group = session.get(Group, row.plan_group_id)
    _check_base(row, token=body.change_token)
    if group.plan_status != body.plan_status:
        labels = {"active": "进行中", "completed": "已结课", "terminated": "已中止"}
        summary = f"计划状态 {labels[group.plan_status]} → {labels[body.plan_status]}"
        group.plan_status = body.plan_status
        group.terminated_at = group.terminated_reason = None
        row.change_token = uid()
        record(session, row, actor, "调整计划状态", summary, row.version)
    return _published(row)



def catalog(session, *, subject=None, grade=None):
    statement = select(db.KnowledgePoint)
    if subject is not None:
        statement = statement.where(db.KnowledgePoint.subject == subject)
    if grade is not None:
        statement = statement.where(db.KnowledgePoint.grade == grade)
    return [
        as_dict(row)
        for row in session.scalars(
            statement.order_by(db.KnowledgePoint.sort_order, db.KnowledgePoint.code)
        )
    ]

def catalog_point(session, code):
    return as_dict(session.get(db.KnowledgePoint, code))

def kp_history(session, student_id, kp_code=None):
    statement = select(db.KnowledgeHistory).where(db.KnowledgeHistory.student_id == student_id)
    if kp_code is not None:
        statement = statement.where(db.KnowledgeHistory.kp_code == kp_code)
    return [as_dict(row) for row in session.scalars(statement)]

def plan_history(session, student_id, *, since="", through="9999-12-31"):
    statement = select(db.KnowledgeHistory).where(
        db.KnowledgeHistory.student_id == student_id,
        ~db.KnowledgeHistory.source_id.startswith("DEMO-KH-"),
        db.KnowledgeHistory.occurred_at >= since,
        db.KnowledgeHistory.occurred_at < through + "\uffff",
    )
    return [as_dict(row) for row in session.scalars(statement)]

__repo_exports__ = ['_plan', 'plans', 'put_plan_draft', 'confirm_plan', 'PlanConflictError', 'uid', 'timestamp', 'lock_student', '_current_group', '_target', '_token', '_check_base', '_published', '_content', 'current', 'original', '_normalised_snapshot', 'plan_versions', 'list_plans', 'exam_plan_materials', '_identity', 'diff_summary', 'record', 'publish', 'confirm', '_save_progress', 'update_statuses', 'change_lifecycle', 'catalog', 'catalog_point', 'kp_history', 'plan_history']
_register(globals(), __repo_exports__)
