import logging
import re

from pydantic import ValidationError

from student_learning_system.agents.class_feedback import context
from student_learning_system.agents.class_feedback.prompt import SYSTEM_PROMPT
from student_learning_system.agents.class_feedback.schemas import (
    DATE_PATTERN,
    HEADINGS,
    PRIVATE,
    ClassFeedbackAgentOutput,
    FeedbackDraftView,
    ParentCard,
)
from student_learning_system.integrations import llm_gateway

INVALID_RESPONSE_ERRORS = {
    "ValidationError",
    "JSONDecodeError",
    "invalid_output",
    "truncated",
    "empty_content",
}
NOTE_HEADING = re.compile(
    r"^\s*(?:[一二三四五六七八九十\d]+[、.．)）]\s*)?"
    r"(?P<heading>授课内容|上课内容|课堂内容|教学内容|课堂表现|学生表现|学习表现|课后作业|作业布置|作业)"
    r"\s*(?:[:：]\s*|[^\w\s]*\s*$)"
)


def render(card, lesson_date):
    header = " ".join(filter(None, (str(lesson_date)[:10], card.subject, card.teacher, card.topic)))
    lines = [header, *(f"{section.h}：{section.t}" for section in card.sections), card.encourage]
    return card.model_copy(update={"plain_text": "\n".join(lines)})


def fallback(body):
    content, performance, assignments = [], [], []
    target = content
    has_content_heading = False
    for line in body.raw_note.splitlines():
        if heading := NOTE_HEADING.match(line):
            label = heading["heading"]
            if "作业" in label:
                target = assignments
            elif "表现" in label:
                target = performance
            else:
                target = content
                has_content_heading = True
            line = line[heading.end():]
        line = re.sub(r"^\s*\d+[、.．)）]\s*", "", line)
        target.extend(part.strip() for part in re.split(r"[。；;]+", line) if part.strip())

    def matching(parts, pattern):
        return [part for part in parts if re.search(pattern, part)]

    homework_cues = r"课后作业|布置作业|下节课.*讲评|^(?:请|回家后)?(?:认真复习|独立完成)"
    classroom = [part for part in content if not re.search(homework_cues, part)]
    covered = (
        classroom if has_content_heading else matching(classroom, r"讲|复习|学习|授课|知识点|课堂内容")
    )
    observations = performance or classroom
    highlights = [
        clause
        for clause in matching(observations, r"主动|能独立|完成了|提问")
        if not re.search(r"未完成|没有完成|不能|无法|不会|卡住|提示|不熟|易错|偶尔|漏看", clause)
    ]
    stuck = matching(observations, r"不熟|薄弱|不会|易错|卡住|未完成|吃力|提示|漏看")
    homework = "；".join(
        assignments or matching(content + performance, r"作业|订正|课后|" + homework_cues)
    )
    next_focus = "；".join(matching(content + performance + assignments, r"下次|下节"))

    def safe(value, default="", limit=18):
        if PRIVATE.search(value) or DATE_PATTERN.search(value):
            return default
        return value[:limit] or default

    texts = (
        safe(body.topic or "；".join(covered), "待补录"),
        safe("；".join(highlights), "待补录"),
        safe("；".join(stuck), "待复核"),
        safe(
            next_focus, "建议结合课堂记录复测"
        ),
    )
    encourage = (
        safe(f"今天{highlights[0][:9]}，值得肯定。", "建议独立复做一道课堂同类题。")
        if highlights
        else "建议独立复做一道课堂同类题。"
    )
    return ClassFeedbackAgentOutput.model_validate(
        dict(
            parent_card=dict(
                subject=safe(body.subject, "待补录"),
                teacher=safe(body.teacher),
                topic=safe(body.topic),
                sections=[dict(h=h, t=t) for h, t in zip(HEADINGS, texts, strict=True)],
                encourage=encourage,
            ),
            structured_tags=dict(
                covered_kps=[body.topic] if body.topic else covered,
                mastery_level="unrated",
                highlights=highlights,
                stuck_points=stuck,
                homework_and_status=homework,
                next_lesson_focus=next_focus,
            ),
        )
    )


def generate(body, *, strict=False, fallback_on_invalid_response=False):
    def valid_output(output):
        if re.search(r"<[^>]+>", output.structured_tags.model_dump_json()):
            return False
        try:
            card = output.parent_card.model_dump()
            card.update(
                subject=body.subject,
                teacher=body.teacher or card["teacher"],
                topic=body.topic or card["topic"],
                plain_text="",
            )
            output.parent_card = ParentCard.model_validate(card)
            return len(render(output.parent_card, body.lesson_date).plain_text) <= 200
        except ValidationError:
            return False

    try:
        output, mode = llm_gateway.call_json(
            "class_feedback",
            SYSTEM_PROMPT,
            context.build(body),
            ClassFeedbackAgentOutput,
            tier="fast_text",
            strict=strict,
            validate_output=valid_output,
        )
    except llm_gateway.LLMGatewayError as exc:
        if not fallback_on_invalid_response or exc.error_type not in INVALID_RESPONSE_ERRORS:
            raise
        output, mode = None, "mock_fallback"
    except Exception as exc:
        if strict:
            raise
        logging.getLogger(__name__).warning("Feedback gateway failed (%s)", type(exc).__name__)
        output, mode = None, "mock_fallback"
    if output is not None and not valid_output(output):
        output = None
    if output is None:
        output, mode = fallback(body), "mock_fallback"
    output.parent_card = render(output.parent_card, body.lesson_date)
    return FeedbackDraftView(
        **output.model_dump(), mode=mode, lesson_type=body.lesson_type, lesson_date=body.lesson_date
    )
