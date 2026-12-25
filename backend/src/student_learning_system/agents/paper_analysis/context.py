from student_learning_system.core.prompt_loader import load_prompt_json
from student_learning_system.resources.report_config import SCORE_RULES

KP_NAMES = load_prompt_json("shared_kb/reference_banks/legacy_kp_names.json")


def build(body, exam, grade):
    level = (
        "初中"
        if grade.startswith(("初", "七", "八", "九"))
        else "高中"
        if grade.startswith("高")
        else ""
    )
    matches = [key for key in KP_NAMES if body.subject in key]
    scoped = [key for key in matches if level and key.startswith(level)]
    names = [name for key in scoped or matches for name in KP_NAMES[key]]
    return dict(
        regional_score_rules=SCORE_RULES,
        paper=body.model_dump(mode="json", exclude={"images", "pdf_base64"}),
        grade=grade,
        exam_type=exam["exam_type"],
        canonical_kp_names=names,
    )
