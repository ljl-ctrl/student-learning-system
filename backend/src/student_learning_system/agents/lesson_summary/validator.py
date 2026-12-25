import re
import unicodedata

from student_learning_system.agents.lesson_summary.schemas import (
    LessonSummaryExtractOutput,
    QuoteCheckItem,
    StructuredLessonSummary,
)

RAW_HW_INCOMPLETE_RE = re.compile(
    r"未交|缺交|没交|没有交|没做|没有做|未做|没完成|未完成|漏做|未订正|没订正|没有订正|拖欠"
)
OUTPUT_HW_NEGATIVE_RE = re.compile(
    r"未交|缺交|没交|没有交|未完成作业|没完成作业|作业未完成|作业没完成|没做作业|未做作业|作业未做|作业没做|未订正|没订正|没有订正|敷衍作业|作业拖拉"
)
HTML_TAG_RE = re.compile(r"<[^>]+>")


def normalize_for_match(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[\s\W_]+", "", normalized)


def is_quote_in_raw(quote: str, raw_text: str) -> bool:
    norm_quote = normalize_for_match(quote)
    if not norm_quote:
        return False
    norm_raw = normalize_for_match(raw_text)
    return norm_quote in norm_raw


def has_raw_homework_incomplete_evidence(raw_text: str) -> bool:
    return bool(RAW_HW_INCOMPLETE_RE.search(str(raw_text or "")))


def _scan_output_texts(extract: LessonSummaryExtractOutput) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = [
        ("parent_card.headline", extract.parent_card.headline),
    ]
    for idx, point in enumerate(extract.parent_card.covered_points):
        items.append((f"parent_card.covered_points[{idx}]", point))
    for idx, highlight in enumerate(extract.parent_card.student_highlights):
        items.append((f"parent_card.student_highlights[{idx}]", highlight))
    if extract.parent_card.homework_note:
        items.append(("parent_card.homework_note", extract.parent_card.homework_note))
    for idx, tag in enumerate(extract.internal_tags):
        items.append((f"internal_tags[{idx}]", tag))
    for idx, sig in enumerate(extract.student_risk_signals):
        items.append((f"student_risk_signals[{idx}].signal_type", sig.signal_type))
        items.append((f"student_risk_signals[{idx}].summary", sig.summary))
    return items


def _scan_structured_texts(extract: StructuredLessonSummary) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = [("one_line_summary", extract.one_line_summary)]
    result.append(("meta.topic_label", extract.meta.topic_label))
    if extract.meta.extracted_subject:
        result.append(("meta.extracted_subject", extract.meta.extracted_subject))
    for name, rows in (
        ("knowledge_mastery.mastered_or_improved", extract.knowledge_mastery.mastered_or_improved),
        ("knowledge_mastery.understood_basic", extract.knowledge_mastery.understood_basic),
    ):
        for index, row in enumerate(rows):
            result.extend(
                [(f"{name}[{index}].point", row.point), (f"{name}[{index}].evidence", row.evidence)]
            )
    for index, row in enumerate(extract.knowledge_mastery.weak_or_unstable):
        result.extend(
            [
                (f"knowledge_mastery.weak_or_unstable[{index}].point", row.point),
                (f"knowledge_mastery.weak_or_unstable[{index}].gap", row.gap),
                (f"knowledge_mastery.weak_or_unstable[{index}].trigger", row.trigger or ""),
            ]
        )
    for index, row in enumerate(extract.knowledge_mastery.taught_unverified):
        result.append((f"knowledge_mastery.taught_unverified[{index}].point", row.point))
    result.extend((f"learning_signals.habit_risks[{i}]", value) for i, value in enumerate(extract.learning_signals.habit_risks))
    result.extend((f"learning_signals.prerequisite_notes[{i}]", value) for i, value in enumerate(extract.learning_signals.prerequisite_notes))
    result.append(("loop_tracking.previous_homework_note", extract.loop_tracking.previous_homework_note))
    result.extend((f"loop_tracking.assigned_homework[{i}]", value) for i, value in enumerate(extract.loop_tracking.assigned_homework))
    return result


def validate_extract(
    extract: LessonSummaryExtractOutput | StructuredLessonSummary,
    raw_text: str,
) -> tuple[bool, list[str], list[QuoteCheckItem]]:
    """Hard deterministic checks for evidence_quote substring and homework fabrication."""
    review_reasons: list[str] = []
    quote_checks: list[QuoteCheckItem] = []
    allow_hw_negative = has_raw_homework_incomplete_evidence(raw_text)

    if isinstance(extract, StructuredLessonSummary):
        for field_path, text in _scan_structured_texts(extract):
            if HTML_TAG_RE.search(text):
                review_reasons.append(f"{field_path} 包含非法 HTML 标签")
            if not allow_hw_negative and OUTPUT_HW_NEGATIVE_RE.search(text):
                review_reasons.append(
                    f"{field_path} 疑似编造作业未交/未订正负面推断（原文无对应证据）：{text[:40]}"
                )
        return bool(review_reasons), review_reasons, quote_checks

    for idx, event in enumerate(extract.teaching_events):
        field_path = f"teaching_events[{idx}].evidence_quote"
        matched = is_quote_in_raw(event.evidence_quote, raw_text)
        reason = "" if matched else "去除标点空白后并非课堂原文的连续子串"
        quote_checks.append(
            QuoteCheckItem(
                field_path=field_path,
                quote=event.evidence_quote,
                matched=matched,
                reason=reason,
            )
        )
        if not matched:
            review_reasons.append(f"{field_path} 未通过原文子串校验：{event.evidence_quote[:40]}")

    for idx, signal in enumerate(extract.student_risk_signals):
        field_path = f"student_risk_signals[{idx}].evidence_quote"
        matched = is_quote_in_raw(signal.evidence_quote, raw_text)
        reason = "" if matched else "去除标点空白后并非课堂原文的连续子串"
        quote_checks.append(
            QuoteCheckItem(
                field_path=field_path,
                quote=signal.evidence_quote,
                matched=matched,
                reason=reason,
            )
        )
        if not matched:
            review_reasons.append(f"{field_path} 未通过原文子串校验：{signal.evidence_quote[:40]}")

    for field_path, text in _scan_output_texts(extract):
        if HTML_TAG_RE.search(text):
            review_reasons.append(f"{field_path} 包含非法 HTML 标签")
        if not allow_hw_negative and OUTPUT_HW_NEGATIVE_RE.search(text):
            review_reasons.append(
                f"{field_path} 疑似编造作业未交/未订正负面推断（原文无对应证据）：{text[:40]}"
            )

    if extract.homework_status == "not_mentioned" and extract.homework_related_chapters:
        review_reasons.append("homework_status 为 not_mentioned 但 homework_related_chapters 非空")

    needs_review = bool(review_reasons)
    return needs_review, review_reasons, quote_checks
