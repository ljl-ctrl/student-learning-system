import logging
import re
import uuid

from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.integrations import llm_gateway
from student_learning_system.schemas.feedback import (
    FeedbackDraft,
    InternalEvidence,
    ParseResponse,
)

# Compatibility alias for existing integration tests and downstream callers that
# patch the historical transport seam. The actual request remains centralized
# in the shared LLM gateway.
httpx = llm_gateway.httpx

SUBJECT = "数学"
POINTS = {"K1": "一次函数图像", "K2": "一次函数增减性", "K3": "一次函数实际应用"}
SYSTEM_PROMPT = load_prompt_text("class_summary/feedback_parser_system.txt")

PERFORMANCE = re.compile(
    r"课堂表现\s*[:：]\s*([^。；;\n]+)|([^。；;\n]*(?:主动提问|积极参与)[^。；;\n]*)"
)
HOMEWORK = re.compile(
    r"(?:布置(?:了)?作业|作业)\s*[:：]\s*([^。；;\n]+)|((?:课后完成|布置了)[^。；;\n]+)"
)
NEXT_LESSON = re.compile(r"(?:下次课|下节课|下次)\s*[:：]?\s*([^。；;\n]+)")
PARENT_PRIVATE = re.compile(
    r"自称听懂|未检测|正确率低|风险标记|风险标签|内部沟通|课包余额|续费策略|谈单|教师判断"
)


def first_match(pattern, note):
    match = pattern.search(note)
    if match:
        return next(group for group in match.groups() if group is not None).strip()[:500]
    return ""


def fallback(body):
    evidence = InternalEvidence(
        classroom_performance=first_match(PERFORMANCE, body.raw_note),
        homework_assigned=first_match(HOMEWORK, body.raw_note),
        next_lesson_todo=first_match(NEXT_LESSON, body.raw_note),
        risk_flags=[],
    )
    message = (
        "家长您好！建议课后结合课堂笔记回顾本节内容，并记录练习中遇到的问题，方便下次课集中解答。"
    )
    return FeedbackDraft(internal_evidence=evidence, parent_wechat_draft=message)


def llm_draft(body):
    materials = {
        "subject": body.subject,
        "raw_note": body.raw_note,
        "public_content": body.public_content,
    }
    draft, mode = llm_gateway.call_json(
        "feedback_parser",
        SYSTEM_PROMPT,
        materials,
        FeedbackDraft,
        tier="fast_text",
    )
    if draft is None and mode == "mock_fallback" and llm_gateway.get_llm_status()["configured"]:
        logging.getLogger(__name__).warning("Feedback LLM failed; using local rules")
    if draft is not None and PARENT_PRIVATE.search(draft.parent_wechat_draft):
        logging.getLogger(__name__).warning(
            "Feedback LLM returned internal wording; using local rules"
        )
        return None
    return draft


def parse_feedback(body):
    draft = llm_draft(body)
    mode = "llm" if draft is not None else "mock_fallback"
    if draft is None:
        draft = fallback(body)
    return ParseResponse(
        parse_id="PARSE-" + uuid.uuid4().hex,
        mode=mode,
        needs_teacher_confirm=True,
        internal_evidence=draft.internal_evidence,
        parent_wechat_draft=draft.parent_wechat_draft,
    )
