from student_learning_system.agents.lesson_summary.context import load_chapter_catalog
from student_learning_system.core.prompt_loader import load_prompt_text
from student_learning_system.integrations import llm_gateway

from .parser import Source
from .schemas import TeachingPlanExtractOutput
from .validator import validate_plan

PROMPT = load_prompt_text("study_plan/teaching_plan_extract_system.txt")


def extract(source: Source, subject="", grade=""):
    tier = "vision" if source.images else "fast_text"
    expected_rows = source.numbered_lesson_count()
    payload = {
        "subject_hint": subject,
        "grade_hint": grade,
        "chapter_catalog": load_chapter_catalog(subject, grade),
        "source": source.markdown,
    }
    if expected_rows:
        payload["numbered_lesson_rows"] = expected_rows

    def read_plan(prompt):
        plan, _ = llm_gateway.call_json(
            "teaching_plan", prompt, payload, TeachingPlanExtractOutput,
            tier=tier, images=source.images or None, strict=True, max_tokens=16000,
        )
        if not plan:
            raise ValueError(f"未获得提取结果，请检查 {tier} 网关配置或原件内容")
        return validate_plan(plan, grade_hint=grade, fill_missing_key_points=True)

    plan = read_plan(PROMPT)
    sessions = sum(item.planned_sessions for item in plan.items)
    if len(plan.items) < expected_rows or sessions < (plan.declared_total_sessions or 0):
        try:
            retried = read_plan(
                PROMPT + "\n上一轮提取数量偏少。请重新从原件开头读到结尾，检查跨页、跨阶段的每一条实际课次，"
                "把所有课次放入 items。只根据原件补齐，不凭空凑数。"
            )
        except llm_gateway.LLMGatewayError:
            retried = None
        if retried and len(retried.items) > len(plan.items):
            plan = retried
    if len(plan.items) < expected_rows:
        raise ValueError(f"原文表格有 {expected_rows} 条编号课次，目前只提取到 {len(plan.items)} 条。请重试提取完整计划。")
    return plan, tier
