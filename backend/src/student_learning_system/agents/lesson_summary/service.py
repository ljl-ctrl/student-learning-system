import re
from datetime import date

from student_learning_system.agents.lesson_summary import context
from student_learning_system.agents.lesson_summary.prompt import SYSTEM_PROMPT
from student_learning_system.agents.lesson_summary.schemas import (
    KnowledgeMastery,
    LearningSignals,
    LessonMeta,
    LessonSummaryDraftInput,
    LessonSummaryDraftResponse,
    LoopTracking,
    MasteryEvidence,
    PlanLinkage,
    PlanLinkageItem,
    StructuredLessonSummary,
    TaughtUnverified,
    WeakMastery,
)
from student_learning_system.integrations import llm_gateway
from student_learning_system.services.diagnostic_service import normalize_subject_name


def _clauses(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"[。；;\r\n]+", str(text or "")) if part.strip()]


def _first_match(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.I)
    return match.group(1).strip() if match else None


def original_metadata(raw: str) -> tuple[date | None, str | None]:
    extracted_date = None
    date_pattern = r"(20\d{2})\s*[年/.-]\s*(\d{1,2})\s*[月/.-]\s*(\d{1,2})"
    match = re.search(r"(?m)^[^\w\r\n]*(?:上课|授课|课堂)(?:日期|时间)[：:]\s*" + date_pattern, raw)
    if not match:
        heading = "\n".join([line for line in raw.splitlines() if line.strip()][:3])
        match = re.search(r"(?m)^[^\w\r\n]*(?:日期[：:]\s*)?" + date_pattern, heading)
    if match:
        try:
            extracted_date = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            extracted_date = None
    subject = _first_match(r"(?m)^[^\w\r\n]*(?:上课科目|授课科目|授课学科|科目|学科)[：:]\s*([^\s，。,；;、]+)", raw)
    return extracted_date, subject


def _extract_meta(body: LessonSummaryDraftInput, catalog: list[str]) -> LessonMeta:
    raw = body.raw_text
    extracted_date, extracted_subject = original_metadata(raw)
    time_range = _first_match(
        r"(?:上课时间|时间)[：:]?\s*([0-2]?\d[:：]\d{2}\s*[-至到]\s*[0-2]?\d[:：]\d{2})", raw
    )
    duration = None
    if time_range:
        parts = re.split(r"\s*[-至到]\s*", time_range.replace("：", ":"))
        if len(parts) == 2:
            try:
                start_h, start_m = map(int, parts[0].split(":"))
                end_h, end_m = map(int, parts[1].split(":"))
                if max(start_h, end_h) < 24 and max(start_m, end_m) < 60:
                    minutes = (end_h * 60 + end_m) - (start_h * 60 + start_m)
                    duration = round(minutes / 60, 2) if minutes >= 0 else None
            except (TypeError, ValueError):
                duration = None
    topics = [item for item in catalog if item and item in raw]
    topic_label = " & ".join(topics[:3])
    if not topic_label:
        topic_label = "、".join(_clauses(raw)[:2])[:200]
    lesson_type = []
    if re.search(r"批改|讲评|复习|巩固|回顾", raw):
        lesson_type.append("review_homework")
    if re.search(r"新课|开始学习|首次|讲解|授课", raw):
        lesson_type.append("new_content")
    if re.search(r"考试|试卷|考情|错题复盘", raw):
        lesson_type.append("exam_review")
    if re.search(r"练习|刷题|训练|演练", raw):
        lesson_type.append("practice")
    return LessonMeta(
        extracted_date=extracted_date,
        time_range=time_range,
        duration_hours=duration,
        extracted_subject=extracted_subject,
        topic_label=topic_label,
        lesson_type=lesson_type[:4],
    )


def match_plan_linkage(raw: str, plan_context: dict | None) -> PlanLinkage:
    """Public entry point for deterministic teaching-plan linkage matching."""
    return _plan_linkage(raw, plan_context)


def _plan_linkage(raw: str, plan_context: dict | None) -> PlanLinkage:
    if not plan_context:
        return PlanLinkage()
    items = []
    for item in plan_context.get("items", []):
        topic = str(item.get("topic") or "")
        if not topic:
            continue
        if topic not in raw and not any(part in raw for part in item.get("normalized_chapters", [])):
            continue
        clause = next((part for part in _clauses(raw) if topic in part), raw)
        if re.search(r"批改|讲评|验收|订正", clause):
            relation = "review_verify"
            note = "上节作业讲评验收"
        else:
            relation = "new_taught"
            note = "本节新授，待作业验收"
        items.append(
            PlanLinkageItem(
                plan_item_id=item.get("plan_item_id"),
                plan_id=item.get("plan_id") or plan_context.get("plan_id"),
                plan_title=item.get("plan_title") or plan_context.get("plan_title"),
                lesson_no=item.get("lesson_no") or item.get("seq"),
                topic=topic,
                relation=relation,
                note=note,
            )
        )
    return PlanLinkage(
        matched_plan_version=plan_context.get("version_label"),
        matched_items=items[:30],
    )


def fallback(
    body: LessonSummaryDraftInput,
    catalog: list[str],
    plan_context: dict | None = None,
) -> StructuredLessonSummary:
    raw = body.raw_text
    clauses = _clauses(raw)
    meta = _extract_meta(body, catalog)
    mastered: list[MasteryEvidence] = []
    basic: list[MasteryEvidence] = []
    weak: list[WeakMastery] = []
    taught: list[TaughtUnverified] = []
    for clause in clauses:
        points = [item for item in catalog if item in clause]
        point = points[0] if points else clause[:80]
        if re.search(r"扎实|有进步|清晰了不少|落实得不错", clause):
            mastered.append(MasteryEvidence(point=point, evidence=clause[:500]))
        elif re.search(r"不够熟练|熟练度还不够|漏看|易错|卡住|不熟|容易绕晕|薄弱", clause):
            weak.append(
                WeakMastery(point=point, gap=clause[:300], trigger=clause[:180])
            )
        elif re.search(r"理解得(?:比较|较)?快|能跟上|理解较快", clause):
            basic.append(MasteryEvidence(point=point, evidence=clause[:500]))
        elif re.search(r"讲解了|学习了|开始学习|介绍了|梳理了", clause):
            taught.append(TaughtUnverified(point=point, note="已讲，待独立练习验收"))
    previous_status = "not_mentioned"
    previous = [clause for clause in clauses if re.search(r"(?:上[节次].*|上次)作业|上节课布置", clause)]
    previous_note = "；".join(previous)[:800]
    if re.search(r"未交|缺交|没做|没完成|未订正", previous_note):
        previous_status = "not_done"
    elif re.search(r"部分完成|只完成", previous_note):
        previous_status = "partial"
    elif re.search(r"完成得(?:很好|不错)|全部完成|已完成", previous_note):
        previous_status = "completed_well"
    homework_section = re.split(r"(?:^|\n)[^\n]{0,12}课后作业[^\n]*\n", raw, maxsplit=1)
    assigned = _clauses(homework_section[-1]) if len(homework_section) > 1 else [
        clause for clause in clauses if re.search(r"布置(?:了)?(?:本节)?作业|独立完成|复习.*概念", clause)
        and clause not in previous
    ]
    checkpoints = []
    checkpoint_match = re.search(r"(?:重点(?:巩固|检查|过关|复习)|下节课(?:检查|必查|讲评))[：:]?\s*([^。；;\n]+)", raw)
    if checkpoint_match:
        named_points = re.split(r"[,，](?:下|再)", checkpoint_match.group(1), maxsplit=1)[0]
        checkpoints = [p.strip() for p in re.split(r"[、,，]|和(?=探究)", named_points) if p.strip()]
    risks = [item.gap for item in weak[:10]]
    prerequisites = [clause[:300] for clause in clauses if re.search(r"前置|起步|影响后续|打基础", clause)]
    summary = (mastered[0].evidence if mastered else clauses[0] if clauses else raw[:200])[:500]
    return StructuredLessonSummary(
        meta=meta,
        one_line_summary=summary,
        plan_linkage=_plan_linkage(raw, plan_context),
        knowledge_mastery=KnowledgeMastery(
            mastered_or_improved=mastered[:50],
            understood_basic=basic[:50],
            weak_or_unstable=weak[:50],
            taught_unverified=taught[:50],
        ),
        learning_signals=LearningSignals(
            focus="high" if re.search(r"(?:听得|整节课|课堂上).{0,10}专注|专注度高", raw) else "unknown",
            comprehension_pace="fast" if any("快" in item.evidence for item in basic) else
            "good" if basic or re.search(r"接受能力不错", raw) else "unknown",
            homework_execution="high" if re.search(r"复习有落到实处|作业.{0,12}完成得好", raw) else "unknown",
            habit_risks=risks,
            prerequisite_notes=prerequisites,
        ),
        loop_tracking=LoopTracking(
            previous_homework_status=previous_status,
            previous_homework_note=previous_note,
            assigned_homework=[clause[:300] for clause in assigned[:30]],
            next_lesson_checkpoints=checkpoints[:30],
        ),
    )


def metadata_conflicts(meta: LessonMeta, lesson_date: date, subject: str) -> list[str]:
    conflicts = []
    if meta.extracted_date and meta.extracted_date != lesson_date:
        conflicts.append(f"原文日期为 {meta.extracted_date}，当前录入日期为 {lesson_date}")
    if meta.extracted_subject and normalize_subject_name(meta.extracted_subject) != normalize_subject_name(subject):
        conflicts.append(f"原文科目为「{meta.extracted_subject}」，当前录入科目为「{subject}」")
    return conflicts


def generate(
    body: LessonSummaryDraftInput,
    *,
    strict: bool = False,
    plan_context: dict | None = None,
) -> LessonSummaryDraftResponse:
    raw_date, raw_subject = original_metadata(body.raw_text)
    payload = context.build(body, plan_context=plan_context)
    if raw_subject and body.chapter_catalog is None:
        payload["chapter_catalog"] = context.load_chapter_catalog(raw_subject, body.grade)
    try:
        output, mode = llm_gateway.call_json(
            "lesson_summary",
            SYSTEM_PROMPT,
            payload,
            StructuredLessonSummary,
            tier="fast_text",
            strict=strict,
        )
    except llm_gateway.LLMGatewayError:
        raise
    except Exception:
        if strict:
            raise
        output, mode = None, "mock_fallback"
    if output is None:
        output = fallback(body, payload["chapter_catalog"], plan_context)
        mode = "mock_fallback"
    plan = plan_context or {}
    by_id = {item["plan_item_id"]: item for item in plan.get("items", []) if item.get("plan_item_id")}
    matched = []
    for item in output.plan_linkage.matched_items:
        if source := by_id.get(item.plan_item_id):
            matched.append(item.model_copy(update={
                "lesson_no": source["lesson_no"], "topic": source["topic"][:200],
                "plan_id": plan.get("plan_id"), "plan_title": plan.get("plan_title"),
            }))
    output.plan_linkage = PlanLinkage(
        matched_plan_version=plan.get("version_label") if matched else None,
        matched_items=matched,
    )
    output.meta.extracted_date = raw_date or output.meta.extracted_date
    output.meta.extracted_subject = raw_subject or output.meta.extracted_subject
    conflicts = metadata_conflicts(output.meta, body.lesson_date, body.subject)
    output.meta.meta_conflicts = conflicts
    return LessonSummaryDraftResponse(
        extract=output,
        needs_review=bool(conflicts),
        review_reasons=conflicts,
        quote_checks=[],
        mode=mode,
        subject=body.subject,
        grade=body.grade,
        lesson_date=body.lesson_date,
        chapter_catalog_used=payload["chapter_catalog"],
        input_conflicts=conflicts,
        status="draft",
    )
