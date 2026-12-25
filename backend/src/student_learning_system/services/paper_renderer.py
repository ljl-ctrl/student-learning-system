import json
import re

from jinja2 import Environment, StrictUndefined
from markupsafe import Markup

from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.services.math_renderer import format_rich_text


def math_text(value):
    return Markup(format_rich_text(value))


_ENV = Environment(
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_ENV.filters["num"] = lambda value: f"{value:g}"
_ENV.filters["math"] = math_text
_TEMPLATE = _ENV.from_string(load_prompt_text("exam_analyzer/paper_report.html"))
_LEGACY_TEMPLATE = _ENV.from_string(load_prompt_text("exam_analyzer/legacy_paper_report.html"))


def render(report, student, created_at):
    dist = report.knowledge_distribution
    title = re.sub(r"[ ·｜|—-]*试卷分析报告$", "", report.paper_kpi.title).strip()
    kpi = report.paper_kpi.model_copy(update={"title": title or report.paper_kpi.subject})
    return _TEMPLATE.render(
        k=kpi,
        d=dist,
        student=student,
        created=created_at[:10],
        evaluations=report.paper_evaluation,
        focus=report.error_focus,
        teaching=report.teaching_suggestions,
        marked=any(q.status for q in dist.items),
    )


def render_legacy(row, student):
    return _LEGACY_TEMPLATE.render(
        title=row.source_name.strip() or f"{row.subject}试卷",
        student=student,
        created=row.created_at[:10],
        score=row.got_score if row.got_score is not None else row.score,
        total=row.total_score if row.total_score is not None else row.full_score,
        analysis=json.loads(row.analysis_json or "null"),
        archive=json.loads(row.archived_data),
        text=re.split(r"\n(?=#{1,3}\s*(?:第\s*)?[6六7七][、.．\s章节])", row.report_markdown, maxsplit=1)[0],
    )
