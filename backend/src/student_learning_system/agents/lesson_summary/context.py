from student_learning_system.core.prompt_loader import load_prompt_json
from student_learning_system.services.diagnostic_service import normalize_subject_name

_KP_NAMES: dict[str, list[str]] = load_prompt_json("shared_kb/reference_banks/legacy_kp_names.json")


def _stage_label(grade: str) -> str:
    text = str(grade or "")
    if any(token in text for token in ("高一", "高二", "高三", "高中")):
        return "高中"
    if any(token in text for token in ("初一", "初二", "初三", "七年级", "八年级", "九年级", "初中")):
        return "初中"
    if any(token in text for token in ("小学", "三年级", "四年级", "五年级", "六年级")):
        return "小学"
    return ""


def load_chapter_catalog(subject: str, grade: str = "") -> list[str]:
    plain_subject = normalize_subject_name(subject)
    stage = _stage_label(grade)
    candidates = []
    exact_key = f"{stage}{plain_subject}" if stage else ""
    if exact_key and exact_key in _KP_NAMES:
        candidates.extend(_KP_NAMES[exact_key])
    elif subject in _KP_NAMES:
        candidates.extend(_KP_NAMES[subject])
    else:
        for key, items in _KP_NAMES.items():
            if plain_subject and plain_subject in key and (not stage or key.startswith(stage)):
                candidates.extend(items)
    # Extract concise chapter names while keeping original order.
    chapters = []
    for entry in candidates:
        parts = [part.strip() for part in str(entry).split("·") if part.strip()]
        chapter = parts[1] if len(parts) >= 2 else parts[0] if parts else ""
        if chapter and chapter not in chapters:
            chapters.append(chapter)
    return chapters


def build(body, plan_context: dict | None = None) -> dict:
    catalog = body.chapter_catalog if body.chapter_catalog is not None else load_chapter_catalog(
        body.subject, body.grade
    )
    return {
        "subject": body.subject,
        "grade": body.grade,
        "lesson_date": body.lesson_date.isoformat(),
        "chapter_catalog": catalog,
        "raw_text": body.raw_text,
        "active_teaching_plan": plan_context or {"version_label": None, "items": []},
    }
