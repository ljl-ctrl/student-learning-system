"""Verify classroom citations and parent-facing narrative deterministically."""

import re
from copy import deepcopy

from student_learning_system.agents.lesson_summary.validator import is_quote_in_raw

STAFF_FIELDS = {"staff_wechat_copy", "staff_verify_checklist"}
BLAME = re.compile(
    r"甩锅|不怪我们|机构无责|机构没责任|机构没有责任|家长没盯|家长不配合|"
    r"孩子没学好|学生太懒|学生不努力|都是学生|老师没责任|与老师无关"
)
DATE = re.compile(r"202\d-\d{2}-\d{2}")
SESSION = re.compile(r"第\s*[0-9０-９一二三四五六七八九十百]+\s*讲")
HTML = re.compile(r"<[^>]+>")


def _dict(output):
    return output.model_dump(mode="json") if hasattr(output, "model_dump") else deepcopy(output)


def strip_staff_fields(output_or_dict):
    def strip(value):
        if isinstance(value, dict):
            return {key: strip(item) for key, item in value.items() if key not in STAFF_FIELDS}
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    return strip(_dict(output_or_dict))


def _evidence(node):
    if isinstance(node, dict):
        if isinstance(node.get("evidence_quote"), str):
            yield node["evidence_quote"]
        for value in node.values():
            yield from _evidence(value)
    elif isinstance(node, list):
        for value in node:
            yield from _evidence(value)


def verify_output(output, lesson_summaries, allowed_dates=None) -> tuple[bool, list[str]]:
    data = _dict(output)
    lessons = {lesson["lesson_id"]: lesson for lesson in lesson_summaries}
    dates = {str(lesson["lesson_date"])[:10] for lesson in lesson_summaries}
    dates.update(str(day)[:10] for day in (allowed_dates or []))
    if data.get("exam_date"):
        dates.add(str(data["exam_date"])[:10])
    issues = []

    def check_ref(lid, path):
        if not isinstance(lid, str) or lid not in lessons:
            issues.append(f"{path} 引用了不存在的课堂编号")

    def check_quote(quote, lid, path):
        lesson = lessons.get(lid) if isinstance(lid, str) else None
        if lesson is None:
            issues.append(f"{path} 缺少有效课堂编号")
            return
        sources = [lesson.get("raw_text", ""), *_evidence(lesson.get("extract", {}))]
        if not any(is_quote_in_raw(quote, source) for source in sources):
            issues.append(f"{path} 未通过课堂原话子串校验")

    def walk(value, path="", inherited_lid=None, parent_visible=True):
        if isinstance(value, dict):
            lid = value.get("lesson_id", inherited_lid)
            for key, item in value.items():
                field = f"{path}.{key}" if path else key
                if key in {"lesson_id", "highlighted_lesson_id"} and item is not None:
                    check_ref(item, field)
                elif key in {"lesson_refs", "lesson_ids"}:
                    if isinstance(item, list):
                        for ref in item:
                            check_ref(ref, field)
                    else:
                        issues.append(f"{field} 课堂编号列表格式无效")
                elif key in {"quote", "quote_text", "evidence_quote"} and item:
                    check_quote(item, lid, field)
                walk(item, field, lid, parent_visible and key not in STAFF_FIELDS)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]", inherited_lid, parent_visible)
        elif isinstance(value, str) and parent_visible:
            if BLAME.search(value):
                issues.append(f"{path} 包含对抗或推责用语")
            if HTML.search(value):
                issues.append(f"{path} 包含 HTML 标签")
            if SESSION.search(value) or set(DATE.findall(value)) - dates:
                issues.append(f"{path} 包含未核验的排课日期或讲次")

    walk(data)
    highlighted = data.get("highlighted_lesson_id")
    if (
        data.get("highlighted_lesson")
        and data["highlighted_lesson"].get("lesson_id") != highlighted
    ):
        issues.append("高亮课堂与高亮编号不一致")
    return not issues, list(dict.fromkeys(issues))
