"""Read-only aggregation and deduplication for the student learning timeline."""

from student_learning_system.agents.lesson_summary import service as lesson_summary_agent
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import teaching_plan_store as plans_store
from student_learning_system.schemas.feedback import InternalEvidence
from student_learning_system.schemas.student import AssessmentEvent, Timeline, TimelineEvent


def _active_plan_context(connection, student_id, subject, cache, state):
    if subject in cache:
        return cache[subject]
    if state["versions"] is None:
        try:
            state["versions"] = [
                version
                for version in plans_store.plan_versions(connection, student_id, current_only=True)
                if version.get("plan_status") in (None, "active")
            ]
        except (AttributeError, ValueError):
            state["versions"] = []
    matched = next(
        (
            version
            for version in state["versions"]
            if not subject
            or ((version.get("plan") or {}).get("subject") or version.get("subject")) == subject
        ),
        None,
    )
    if matched is None:
        cache[subject] = None
        return None
    plan_data = matched.get("plan") or {}
    plan_title = plan_data.get("title") or matched.get("filename") or "教学计划"
    plan_id = matched.get("plan_id") or matched.get("id")
    context = {
        "plan_id": plan_id,
        "plan_title": plan_title,
        "version_label": f"{plan_title} · v{matched.get('version', 1)}",
        "items": [
            {
                "plan_item_id": str(item.get("id") or f"item-{item.get('seq') or idx}"),
                "plan_id": plan_id,
                "plan_title": plan_title,
                "lesson_no": item.get("seq") or idx,
                "topic": item.get("topic") or "",
                "normalized_chapters": [],
            }
            for idx, item in enumerate(plan_data.get("items") or [], 1)
            if isinstance(item, dict)
        ],
    }
    cache[subject] = context
    return context


def _enrich_lesson_linkage(connection, student_id, raw_events):
    cache: dict[str, dict | None] = {}
    state: dict[str, list | None] = {"versions": None}
    enriched = []
    for event in raw_events:
        extract = event.get("lesson_extract")
        if isinstance(extract, dict):
            linkage = extract.get("plan_linkage") or {}
            if not linkage.get("matched_items"):
                subject = str(event.get("subject") or "")
                context = _active_plan_context(connection, student_id, subject, cache, state)
                if context:
                    meta = extract.get("meta") or {}
                    focused_text = " ".join(
                        str(part)
                        for part in (
                            meta.get("topic_label") or "",
                            event.get("topic") or "",
                            extract.get("one_line_summary") or "",
                        )
                        if part
                    ).strip()
                    source_text = focused_text or str(
                        event.get("raw_note") or event.get("text") or ""
                    )
                    computed = lesson_summary_agent.match_plan_linkage(source_text, context)
                    if computed.matched_items:
                        event = {
                            **event,
                            "lesson_extract": {
                                **extract,
                                "plan_linkage": computed.model_dump(mode="json"),
                            },
                        }
        enriched.append(event)
    return enriched


def _to_event_model(event, lesson_event_cls):
    if "report_refs" in event:
        model_cls = AssessmentEvent
    elif "lesson_extract" in event:
        model_cls = lesson_event_cls
    else:
        model_cls = TimelineEvent
    return model_cls.model_validate(event)


def build_student_timeline(
    database_name: str,
    student_id: str,
    *,
    page: int,
    page_size: int,
    require_student,
    receipt,
    lesson_occurred_at,
    lesson_event_cls=TimelineEvent,
    timeline_cls=Timeline,
):
    with domain.connect(database_name) as connection:
        require_student(connection, student_id)
        raw_events = domain.events(connection, student_id)
        seen_sources = {event.get("source_id") for event in raw_events}
        items = [
            _to_event_model(event, lesson_event_cls)
            for event in _enrich_lesson_linkage(connection, student_id, raw_events)
        ]

        for plan in domain.plans(connection, student_id):
            if plan.get("status") != "confirmed" or plan.get("id") in seen_sources:
                continue
            items.append(
                TimelineEvent(
                    kind="teaching_plan",
                    occurred_at=plan["confirmed_at"],
                    source_id=plan["id"],
                    revision=plan.get("version", 1),
                    text=f"教学计划 v{plan.get('version', 1)} 已确认",
                    observations=[],
                    next_action="查看教学计划进度",
                    summary=plan.get("title") or "个性化教学计划",
                )
            )

        # Fetch student submissions once (O(E + S)) instead of rescanning all submissions per exam.
        student_exam_ids = {
            sub.get("exam_id")
            for sub in domain.submissions(connection, student_id)
            if sub.get("exam_id")
        }
        for exam in domain.exams(connection):
            if exam["id"] not in student_exam_ids:
                continue
            items.append(
                TimelineEvent(
                    kind="exam",
                    occurred_at=f"{exam['exam_date']}T00:00:00+08:00",
                    source_id=exam["id"],
                    revision=1,
                    text=f"已录入考试：{exam['title']}",
                    observations=[],
                    next_action="查看试卷复盘",
                    summary=exam["title"],
                )
            )

        for remediation in domain.student_remediations(connection, student_id):
            items.append(
                TimelineEvent(
                    kind="remediation",
                    occurred_at=remediation["created_at"],
                    source_id=remediation["id"],
                    revision=1,
                    text=f"已安排错题复测（第 {remediation.get('q_no', '')} 题）",
                    observations=[],
                    next_action="跟进复测",
                    summary=remediation.get("kp_label") or "错题复测",
                )
            )

        for record in domain.records(connection, student_id):
            items.append(
                TimelineEvent(
                    kind="renewal_record",
                    occurred_at=f"{record['record_date']}T00:00:00+08:00",
                    source_id=record["id"],
                    revision=1,
                    text="已记录续课跟进",
                    observations=[],
                    next_action="查看续课管理",
                    summary=record.get("decision") or record.get("outcome") or "续课跟进",
                )
            )

    if receipt and receipt.id not in seen_sources:
        evidence = receipt.internal_evidence
        overview = evidence.classroom_performance if evidence else ""
        overview = " ".join((overview or receipt.raw).split())
        items.append(
            TimelineEvent(
                kind="feedback",
                lesson_id=receipt.lesson_id,
                occurred_at=lesson_occurred_at,
                source_id=receipt.id,
                revision=receipt.revision,
                text=receipt.raw,
                observations=receipt.observations,
                next_action=receipt.next_action,
                summary=overview[:120] + ("…" if len(overview) > 120 else ""),
                raw_note=receipt.raw_note or receipt.raw,
                internal_evidence=InternalEvidence(
                    **evidence.model_dump(exclude={"knowledge_points"})
                )
                if evidence
                else None,
                parent_wechat_final=receipt.parent_wechat_final,
            )
        )

    # Deduplicate strictly by (kind, source_id) and keep the first/primary record
    # so distinct same-day assessments are never silently dropped and DB events win over receipt fallbacks.
    deduped = {}
    for item in items:
        key = (item.kind, item.source_id)
        deduped.setdefault(key, item)
    items = list(deduped.values())
    items.sort(key=lambda item: item.occurred_at, reverse=True)
    return timeline_cls(
        items=items[(page - 1) * page_size : page * page_size],
        total=len(items),
        page=page,
        page_size=page_size,
    )
