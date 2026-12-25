# ruff: noqa: F403, F405
"""Teaching plan version and lifecycle persistence."""

import json
from collections import defaultdict

from sqlalchemy import delete, select, update

from student_learning_system.agents.teaching_plan import linker
from student_learning_system.agents.teaching_plan.schemas import (
    SyncItem,
    TeachingPlanContent,
)
from student_learning_system.agents.teaching_plan.validator import validate_plan
from student_learning_system.models.entities import ExamAlignmentReport, StudentEvent
from student_learning_system.models.entities import TeachingPlan as Plan
from student_learning_system.models.entities import TeachingPlanAdjustment as Adjustment
from student_learning_system.models.entities import TeachingPlanGroup as Group
from student_learning_system.models.entities import TeachingPlanItem as Item
from student_learning_system.models.entities import TeachingPlanSource as Source
from student_learning_system.models.entities import TeachingPlanSummaryLink as Link
from student_learning_system.repositories.base_repo import add
from student_learning_system.services.diagnostic_service import normalize_subject_name

from ._repo_registry import register as _register
from .study_plan_repo import (
    PlanConflictError,
    _check_base,
    _content,
    _published,
    _save_progress,
    _target,
    _token,
    current,
    lock_student,
    publish,
    record,
    timestamp,
    uid,
)


def _revisions(session, row):
    return list(session.scalars(
        select(Plan).where(Plan.plan_group_id == row.plan_group_id).order_by(Plan.version)
    ))

def _item_ids(revisions):
    return {key for row in revisions for key in row.snapshot["item_ids"]}

def _unlink_summaries(session, sid, keys):
    if not keys:
        return
    linked_events = select(Link.lesson_summary_id).where(Link.plan_item_id.in_(keys))
    events = session.scalars(
        select(StudentEvent).where(StudentEvent.student_id == sid, StudentEvent.source_id.in_(linked_events))
    )
    for event in events:
        payload = json.loads(event.event)
        extract = payload.get("lesson_extract") or {}
        linkage = extract.get("plan_linkage")
        if not linkage:
            continue
        items = linkage.get("matched_items") or []
        retained = [item for item in items if item.get("plan_item_id") not in keys]
        if len(retained) == len(items):
            continue
        linkage["matched_items"] = retained
        if not retained:
            linkage["matched_plan_version"] = None
        event.event = json.dumps(payload, ensure_ascii=False)
    session.execute(delete(Link).where(Link.plan_item_id.in_(keys)))

def terminate(session, sid, plan_id, body, actor):
    lock_student(session, sid)
    row = _target(session, sid, plan_id)
    group = session.get(Group, row.plan_group_id)
    if group.plan_status == "terminated":
        return _published(row)
    _check_base(row, token=body.change_token)
    plan = _content(row)
    counts = defaultdict(int)
    keep_items, keep_keys, removed = [], [], set()
    for key, item in zip(row.snapshot["item_ids"], plan.items, strict=True):
        counts[item.status] += item.planned_sessions
        if item.status == "pending" or (body.remove_skipped and item.status == "skipped"):
            removed.add(key)
        else:
            keep_keys.append(key)
            keep_items.append(item)
    plan.items = keep_items
    plan.stages = None
    plan.declared_total_sessions = sum(item.planned_sessions for item in keep_items) or None
    plan.declared_total_hours = sum(item.planned_hours or 0 for item in keep_items) or None
    plan.actionable_warnings = [warning for warning in plan.actionable_warnings if warning.code != "TOTAL_MISMATCH"]
    row.snapshot = dict(
        item_ids=keep_keys,
        plan=validate_plan(plan, allow_empty=True, preserve_sequence=True).model_dump(),
    )
    row.change_token = uid()
    group.plan_status = "terminated"
    group.terminated_at = timestamp()
    group.terminated_reason = body.reason.strip() or None
    _unlink_summaries(session, sid, removed)
    if removed:
        for report, materials in _report_references(session, sid, set(), removed):
            if _selected_refs(materials, "teachingPlanNodeIds", removed):
                report.materials_snapshot = json.dumps(
                    detach_exam_selections(materials, set(), removed), ensure_ascii=False,
                )
    unused = removed - _item_ids(_revisions(session, row))
    if unused:
        session.execute(delete(Item).where(Item.id.in_(unused)))
    summary = f"保留 {counts['completed']} 节已完成，移除 {counts['pending']} 节待授课"
    if counts["skipped"]:
        summary += f"，{'移除' if body.remove_skipped else '保留'} {counts['skipped']} 节已跳过"
    if group.terminated_reason:
        summary += f"；原因：{group.terminated_reason}"
    record(session, row, actor, "中止计划并清理未授课", summary, row.version)
    return _published(row)

def _selected_refs(materials, field, ids):
    return [ref for ref in materials.get(field) or [] if ref in ids]

def detach_exam_selections(materials, plan_ids, item_ids):
    """Keep the captured evidence and remove selections that no longer resolve."""
    removed = {}
    for field, ids in (("teachingPlanIds", plan_ids), ("teachingPlanNodeIds", item_ids)):
        if refs := _selected_refs(materials, field, ids):
            materials[field] = [ref for ref in materials[field] if ref not in ids]
            removed[field] = refs
    if removed:
        archived = materials.setdefault("detached_teaching_plan_selections", {})
        for field, refs in removed.items():
            archived[field] = list(dict.fromkeys([*archived.get(field, []), *refs]))
    return materials

def _report_references(session, sid, plan_ids, item_ids):
    for report in session.scalars(select(ExamAlignmentReport).where(ExamAlignmentReport.student_id == sid)):
        materials = json.loads(report.materials_snapshot or "{}")
        if (
            _selected_refs(materials, "teachingPlanIds", plan_ids)
            or _selected_refs(materials, "teachingPlanNodeIds", item_ids)
            or any(
                ({item.get("id"), item.get("revision_id"), item.get("plan_id")} & plan_ids)
                or (set(item.get("item_ids") or []) & item_ids)
                for item in materials.get("teaching_plans") or []
            )
        ):
            yield report, materials

def _deletion_details(session, sid, row):
    revisions = _revisions(session, row)
    ids = {row.plan_group_id, *(revision.id for revision in revisions)}
    keys = _item_ids(revisions) | set(session.scalars(
        select(Item.id).where(Item.first_plan_id.in_([revision.id for revision in revisions]))
    ))
    completed = {
        key for revision in revisions
        for key, item in zip(revision.snapshot["item_ids"], _content(revision).items, strict=True)
        if item.status == "completed"
    }
    lessons = set(session.scalars(select(Link.lesson_summary_id).where(Link.plan_item_id.in_(keys))))
    reports = list(_report_references(session, sid, ids, keys))
    counts = (len(completed), len(lessons), len(reports), len(revisions))
    impact = dict(zip(("completed_items", "lesson_summaries", "exam_alignments", "revisions"), counts, strict=True))
    impact["change_token"] = ":".join([_token(row), *(str(count) for count in counts)])
    return impact, revisions, keys, reports

def deletion_impact(session, sid, plan_id):
    return _deletion_details(session, sid, _target(session, sid, plan_id))[0]

def _delete_unused_sources(session, source_ids):
    for source_id in source_ids - {None}:
        if not session.scalar(select(Plan.id).where(Plan.source_id == source_id).limit(1)):
            session.execute(delete(Source).where(Source.id == source_id))

def delete_plan(session, sid, plan_id, token, acknowledged):
    lock_student(session, sid)
    row = _target(session, sid, plan_id)
    impact, revisions, keys, reports = _deletion_details(session, sid, row)
    if token != impact["change_token"]:
        raise PlanConflictError("删除影响已变化，请重新确认")
    if not acknowledged and any(impact[field] for field in ("completed_items", "lesson_summaries", "exam_alignments")):
        raise PlanConflictError("该计划包含历史记录或材料引用，请确认删除影响")
    revision_ids = {revision.id for revision in revisions}
    for report, materials in reports:
        report.materials_snapshot = json.dumps(
            detach_exam_selections(materials, revision_ids | {row.plan_group_id}, keys),
            ensure_ascii=False,
        )
    _unlink_summaries(session, sid, keys)
    session.execute(delete(Link).where(Link.plan_id.in_(revision_ids)))
    session.execute(delete(Item).where(Item.first_plan_id.in_(revision_ids)))
    session.execute(delete(Adjustment).where(Adjustment.plan_id.in_(revision_ids)))
    session.execute(delete(Plan).where(Plan.id.in_(revision_ids)))
    session.execute(delete(Group).where(Group.id == row.plan_group_id))
    _delete_unused_sources(session, {revision.source_id for revision in revisions})

def delete_revision(session, sid, plan_id, revision_id):
    lock_student(session, sid)
    current_row = _target(session, sid, plan_id)
    row = session.get(Plan, revision_id)
    if not row or row.plan_group_id != current_row.plan_group_id:
        raise ValueError("找不到该历史修订")
    if row.is_active:
        raise PlanConflictError("当前修订只能通过删除整份计划移除")
    session.execute(update(Item).where(Item.first_plan_id == row.id).values(first_plan_id=current_row.id))
    session.execute(update(Link).where(Link.plan_id == row.id).values(plan_id=current_row.id))
    session.execute(update(Adjustment).where(Adjustment.plan_id == row.id).values(plan_id=current_row.id))
    for report, materials in _report_references(session, sid, {row.id}, set()):
        report.materials_snapshot = json.dumps(
            detach_exam_selections(materials, {row.id}, set()), ensure_ascii=False,
        )
    source_id = row.source_id
    session.delete(row)
    session.flush()
    _delete_unused_sources(session, {source_id})

def summary_event(session, sid, event_id):
    event = session.get(StudentEvent, event_id)
    if not event or event.student_id != sid:
        raise ValueError("找不到对应课堂总结")
    data = json.loads(event.event)
    if data["kind"] != "feedback" or data.get("status") != "confirmed":
        raise ValueError("仅可同步已确认的课堂总结")
    return data

def _linked(session, keys):
    totals = defaultdict(float)
    seen = set()
    for link in session.scalars(select(Link).where(Link.plan_item_id.in_(keys))):
        totals[link.plan_item_id] += link.actual_hours or 0
        seen.add((link.plan_item_id, link.lesson_summary_id))
    return totals, seen

def suggestions(session, sid, event):
    subject = normalize_subject_name(event["subject"])
    row = current(session, sid, subject, event)
    candidates = []
    manual = []
    if row:
        plan = _content(row)
        keys = row.snapshot["item_ids"]
        totals, seen = _linked(session, keys)
        hits = {hit["seq"]: hit for hit in linker.match(plan, event)}
        for key, item in zip(keys, plan.items, strict=True):
            if (key, event["source_id"]) in seen:
                continue
            entry = dict(
                plan_id=row.plan_group_id,
                plan_title=plan.title,
                plan_item_id=key,
                seq=item.seq,
                topic=item.topic,
                current_status=item.status,
                planned_hours=item.planned_hours,
                actual_total=totals[key],
                warning=linker.overrun(totals[key], item.planned_hours),
            )
            if item.seq in hits:
                candidates.append({**entry, **hits[item.seq]})
            else:
                manual.append(entry)
    return dict(
        subject=subject,
        lesson_summary_id=event["source_id"],
        base_version=row.version if row else 0,
        plan_id=row.plan_group_id if row else None,
        change_token=_token(row) if row else None,
        candidates=candidates,
        manual=manual,
        message="" if candidates else "计划外加课 / 专题讲评",
    )

def auto_link_lesson_summary(session, sid, event, actor, row):
    """Link the confirmed summary and complete lessons supported by the original note."""
    extract = event.get("lesson_extract") or {}
    structured = "knowledge_mastery" in extract or "meta" in extract
    linkage = extract.get("plan_linkage") or {}
    if not row or (extract.get("meta") or {}).get("meta_conflicts"):
        if structured:
            linkage["matched_plan_version"] = None
            linkage["matched_items"] = []
            extract["plan_linkage"] = linkage
            event["lesson_extract"] = extract
        return event, 0

    plan = _content(row)
    active = session.get(Group, row.plan_group_id).plan_status == "active"
    keys = list(row.snapshot["item_ids"])
    by_id = {key: (index, item) for index, (key, item) in enumerate(zip(keys, plan.items, strict=True))}
    by_seq = {item.seq: (index, item) for index, item in enumerate(plan.items)}
    requested = linkage.get("matched_items") or []
    clean = {}
    for item in requested:
        plan_item_id = item.get("plan_item_id")
        target = by_id.get(plan_item_id)
        if not plan_item_id and item.get("plan_id") in (None, row.plan_group_id):
            candidate = by_seq.get(item.get("lesson_no"))
            if candidate and linker.canonical(candidate[1].topic) == linker.canonical(item.get("topic") or ""):
                target = candidate
        if not target:
            continue
        index, plan_item = target
        clean[keys[index]] = {
            **item,
            "plan_item_id": keys[index],
            "plan_id": row.plan_group_id,
            "plan_title": plan.title[:200],
            "lesson_no": plan_item.seq,
            "topic": plan_item.topic[:200],
        }
    confirmed = {
        hit["seq"]: hit for hit in linker.match(plan, event, confirmed_only=True, include_score=True)
        if hit["score"] >= linker.EXPLICIT_MATCH_SCORE
    }
    fallback = {} if clean else {
        hit["seq"]: hit for hit in linker.match(plan, event, include_score=True)
        if hit["score"] >= linker.EXPLICIT_MATCH_SCORE and hit["relation_type"] != "manual_link"
    }
    for seq, hit in {**fallback, **confirmed}.items():
        index, plan_item = by_seq[seq]
        clean[keys[index]] = {
            "plan_item_id": keys[index],
            "plan_id": row.plan_group_id,
            "plan_title": plan.title[:200],
            "lesson_no": seq,
            "topic": plan_item.topic[:200],
            "relation": "new_taught" if hit["relation_type"] == "new_lesson" else "review_verify",
            "note": "根据课堂原文匹配",
        }
    seen_items = set()
    for link in session.scalars(select(Link).where(Link.lesson_summary_id == event["source_id"])):
        match = clean.get(link.plan_item_id)
        if link.confirmed_by == "ai_lesson_summary" and match is None:
            session.delete(link)
            continue
        if link.confirmed_by == "ai_lesson_summary":
            link.relation_type = "review_consolidate" if match["relation"] == "review_verify" else "new_lesson"
        seen_items.add(link.plan_item_id)
    new_items = [item for key, item in clean.items() if key not in seen_items]
    completed = 0
    for item in new_items:
        _, plan_item = by_id[item["plan_item_id"]]
        if (
            active
            and plan_item.seq in confirmed
            and plan_item.status == "pending"
            and plan_item.planned_sessions == 1
        ):
            plan_item.status = "completed"
            completed += 1
    if completed:
        _save_progress(session, row, plan, actor, "课堂总结自动同步课次状态")
    for item in new_items:
        relation_type = (
            "review_consolidate" if item.get("relation") == "review_verify" else "new_lesson"
        )
        add(
            session,
            Link,
            id=uid(),
            plan_id=row.id,
            plan_item_id=item["plan_item_id"],
            lesson_summary_id=event["source_id"],
            relation_type=relation_type,
            actual_hours=None,
            confirmed_by="ai_lesson_summary",
            created_at=timestamp(),
        )
    if structured:
        linkage["matched_plan_version"] = f"{plan.subject} · v{row.version}" if clean else None
        linkage["matched_items"] = list(clean.values())[:30]
        extract["plan_linkage"] = linkage
        event["lesson_extract"] = extract
    return event, completed

def remove_other_subject_links(session, student_id, event):
    other_plans = select(Plan.id).where(
        Plan.student_id == student_id,
        Plan.subject != normalize_subject_name(event["subject"]),
    )
    session.execute(delete(Link).where(
        Link.lesson_summary_id == event["source_id"], Link.plan_id.in_(other_plans),
    ))

def sync(session, sid, event_id, body, actor):
    lock_student(session, sid)
    event = summary_event(session, sid, event_id)
    subject = normalize_subject_name(event["subject"])
    row = _target(session, sid, body.plan_id) if body.plan_id else current(session, sid, subject, event)
    _check_base(row, body.base_version, body.change_token)
    if row and row.subject != subject:
        raise ValueError("课堂总结与教学计划科目不一致")
    if row and session.get(Group, row.plan_group_id).plan_status != "active" and (
        body.insert_item or any(choice.status for choice in body.links)
    ):
        raise PlanConflictError("只能调整进行中计划的课次")
    if not body.links and not body.insert_item:
        raise ValueError("请勾选关联项或插入新课次")
    keys = list(row.snapshot["item_ids"]) if row else []
    plan = _content(row) if row else None
    totals, seen = _linked(session, keys)
    selections = list(body.links)
    if len({i.plan_item_id for i in selections}) != len(selections):
        raise ValueError("同一课次不可重复关联")
    changed = False
    for choice in selections:
        key = choice.plan_item_id
        if key not in keys or (key, event_id) in seen:
            raise PlanConflictError("课次已关联或不属于当前计划，请刷新")
        item = plan.items[keys.index(key)]
        if choice.status and choice.status != item.status:
            item.status = choice.status
            changed = True
    if body.insert_item:
        if plan:
            plan.items.append(body.insert_item)
            keys.append(None)
            if plan.declared_total_hours:
                plan.declared_total_hours += body.insert_item.planned_hours or 0
            if plan.declared_total_sessions:
                plan.declared_total_sessions += body.insert_item.planned_sessions
        else:
            plan = TeachingPlanContent(
                title=subject + "教学计划", subject=subject, items=[body.insert_item]
            )
            keys = [None]
        changed = True
    if body.insert_item:
        updated = validate_plan(plan)
        if len(updated.items) != len(keys):
            raise ValueError("不能插入合计或说明行")
        row = publish(
            session, sid, row, updated, actor, body.reason, keys, row.source_id if row else None
        )
        keys = row.snapshot["item_ids"]
        if body.insert_item:
            selections.append(
                SyncItem(
                    plan_item_id=keys[-1],
                    relation_type="manual_link",
                    actual_hours=body.insert_actual_hours,
                )
            )
    elif changed:
        _save_progress(session, row, plan, actor, body.reason)
    warnings = []
    for choice in selections:
        key = choice.plan_item_id
        item = plan.items[keys.index(key)]
        add(
            session,
            Link,
            id=uid(),
            plan_id=row.id,
            plan_item_id=key,
            lesson_summary_id=event_id,
            relation_type=choice.relation_type,
            actual_hours=choice.actual_hours,
            confirmed_by=actor,
            created_at=timestamp(),
        )
        hint = linker.overrun(totals[key] + (choice.actual_hours or 0), item.planned_hours)
        if hint:
            warnings.append(f"#{keys.index(key) + 1} {hint}")
    if body.record_adjustment and warnings:
        record(
            session,
            row,
            actor,
            body.reason,
            "；".join(w.split("，")[0] for w in warnings),
            row.version,
        )
    return dict(version=row.version, warnings=warnings)

__repo_exports__ = ['_revisions', '_item_ids', '_unlink_summaries', 'terminate', '_selected_refs', 'detach_exam_selections', '_report_references', '_deletion_details', 'deletion_impact', '_delete_unused_sources', 'delete_plan', 'delete_revision', 'summary_event', '_linked', 'suggestions', 'auto_link_lesson_summary', 'remove_other_subject_links', 'sync']
_register(globals(), __repo_exports__)
