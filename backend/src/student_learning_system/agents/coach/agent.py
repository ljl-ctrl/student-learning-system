"""Prompt assembly, emotion extraction, and conversation mechanics for Jonny coach."""

import hashlib
import re
from functools import lru_cache

from student_learning_system.core.prompt_loader import load_prompt_json, prompt_path

from . import kb_retriever as coach_kb_service
from .context_adapter import build_student_brief

PROMPTS_DIR = prompt_path("coach")
MAX_TURNS = 8
MAX_SUMMARY_CHARS = 900
MAX_COACH_VIEW_CHARS = 6000
MAX_REVIEW_CHARS = 12000
EMOTIONS = ("观望", "防备", "犹豫", "感兴趣", "信任", "反感")
_EMOTION_RE = re.compile(r"【情绪[：:]\s*(观望|防备|犹豫|感兴趣|信任|反感)\s*】\s*$")


@lru_cache(maxsize=1)
def prompt_bundle() -> dict:
    def _read(name: str) -> str:
        return PROMPTS_DIR.joinpath(name).read_text(encoding="utf-8")

    return {
        "base": _read("SYS_BASE.txt"),
        "consult": _read("SYS_CONSULT.txt"),
        "record": _read("SYS_RECORD.txt"),
        "review": _read("SYS_REVIEW.txt"),
        "condense": _read("CONDENSE_SYS.txt"),
        "coach_view_tpl": _read("COACH_VIEW_SYS.txt"),
        "train_tpl": _read("TRAIN_SYS_TEMPLATE.txt"),
        "style": load_prompt_json("coach/STYLE_TXT.json"),
        "hints": load_prompt_json("coach/HINTS.json"),
        "presets": load_prompt_json("coach/VIRTUAL_PRESETS.json"),
    }


def grade_age(grade: str | None) -> int:
    mapping = {
        "一年级": 7,
        "二年级": 8,
        "三年级": 9,
        "四年级": 10,
        "五年级": 11,
        "六年级": 12,
        "初一": 13,
        "初二": 14,
        "初三": 15,
        "高一": 16,
        "高二": 17,
        "高三": 18,
    }
    return mapping.get((grade or "").strip(), 15)


def build_train_sys(case_data: dict | None) -> str:
    cs = case_data or {}
    grade = str(cs.get("cs_grade") or cs.get("grade") or "").strip()
    stu_age = grade_age(grade)
    par_age = cs.get("parAge") or cs.get("cs_parAge") or (stu_age + 28)
    raw_role = str(cs.get("cs_role") or cs.get("role") or "").strip()
    parent_role = "妈妈" if raw_role == "妈妈" else "爸爸"
    stu_name = str(cs.get("cs_stuName") or cs.get("stuName") or "").strip()
    par_name = str(cs.get("cs_parName") or cs.get("parName") or "").strip()
    par_job = str(cs.get("cs_parJob") or cs.get("parJob") or "").strip()
    situation = str(cs.get("cs_situation") or cs.get("situation") or "").strip()
    concern = str(cs.get("cs_concern") or cs.get("concern") or "").strip()
    budget = str(cs.get("cs_budget") or cs.get("budget") or "").strip()
    extra = str(cs.get("cs_extra") or cs.get("extra") or "").strip()

    template = prompt_bundle()["train_tpl"]
    return template.format(
        par_name=par_name or "（家长姓名未填）",
        par_age=par_age,
        par_job=par_job or "（职业未填）",
        par_job_or_parent=par_job or "家长",
        stu_name=stu_name or "（学生姓名未填）",
        stu_name_or_child=stu_name or "孩子",
        stu_age=stu_age,
        grade=grade or "（年级未填）",
        grade_or_unfilled=grade or "（年级未填）",
        parent_role=parent_role,
        situation=situation or "（未填）",
        concern=concern or "（未填）",
        budget=budget or "（未填）",
        extra=f"\n- 其他情况：{extra}" if extra else "",
    )


def build_coach_view_sys(case_data: dict | None, recent_history_text: str = "") -> str:
    cs = case_data or {}
    stu_name = str(cs.get("cs_stuName") or cs.get("stuName") or "").strip()
    student_label = f"「{stu_name}」的家长" if stu_name else "家长"
    snippet = str(recent_history_text or "")[-MAX_COACH_VIEW_CHARS:]
    bundle = prompt_bundle()
    return bundle["coach_view_tpl"].format(
        student_label=student_label,
        recent_history_6000_chars=snippet,
        sys_base=bundle["base"],
    )


def format_dialogue(messages: list[dict] | None, *, limit_chars: int = MAX_REVIEW_CHARS) -> str:
    lines = [
        f"{'顾问' if row.get('role') == 'user' else '家长'}：{row.get('content', '')}"
        for row in (messages or [])
        if row.get("role") in ("user", "assistant")
    ]
    joined = "\n\n".join(lines)
    return joined[-limit_chars:] if len(joined) > limit_chars else joined


def _local_summary(messages: list[dict], limit: int = MAX_SUMMARY_CHARS) -> str:
    text = "\n".join(
        f"{'顾问' if row.get('role') == 'user' else '教练'}：{row.get('content', '')}"
        for row in messages
    )
    return text if len(text) <= limit else text[:limit] + "……"


def sliding_history(messages: list[dict] | None) -> list[dict]:
    items = [
        {"role": row["role"], "content": str(row.get("content", ""))}
        for row in (messages or [])
        if row.get("role") in ("user", "assistant")
    ]
    cutoff = MAX_TURNS * 2
    if len(items) <= cutoff:
        return items
    earlier = items[:-cutoff]
    recent = items[-cutoff:]
    summary = _local_summary(earlier)
    return [
        {"role": "system", "content": f"【前情摘要（更早的对话，供参考）】\n{summary}"},
        *recent,
    ]


def extract_emotion(content: str | None) -> dict | None:
    text = str(content or "").rstrip()
    match = _EMOTION_RE.search(text)
    if not match:
        return None
    return {"label": match.group(1), "raw": match.group(0).strip()}


def _kb_block(refs: list[dict]) -> str:
    if not refs:
        return ""
    body = "\n".join(
        f"[{item['id']}] {item['title']}\n{item.get('excerpt', '')}"
        for item in refs
    )
    return "\n\n【参考知识库切片（仅供引用，勿机械背诵）】\n" + body


def build_messages(
    mode: str,
    style: str = "guide",
    *,
    case_data: dict | None = None,
    view_state: str = "train",
    history: list[dict] | None = None,
    student_brief: str = "",
    transcript_kind: str | None = None,
    recent_6000_chars: str = "",
    kb_refs: list[dict] | None = None,
) -> list[dict]:
    bundle = prompt_bundle()
    style_text = bundle["style"].get(style, "")
    if mode == "consult":
        system = bundle["consult"] + style_text
    elif mode == "record":
        scene = (
            "【本次是「外呼」录音 —— 按「四、两种场景」里的【外呼】标准复盘】"
            if transcript_kind == "outbound"
            else "【本次是「谈单」录音 —— 按「四、两种场景」里的【谈单】标准复盘】"
        )
        system = bundle["record"] + "\n\n" + scene + style_text
    elif mode == "train" and view_state == "coach":
        # build_coach_view_sys already embeds SYS_BASE verbatim once.
        system = build_coach_view_sys(case_data, recent_6000_chars)
    elif mode == "train":
        system = build_train_sys(case_data)
    elif mode == "review":
        system = bundle["review"]
    else:
        raise ValueError(f"unsupported coach mode: {mode}")

    if student_brief:
        system += "\n\n【这个学员的档案（来自学情系统，已精简且只读）】\n" + student_brief
    if kb_refs:
        system += _kb_block(kb_refs)
    return [{"role": "system", "content": system}, *sliding_history(history)]


def kb_refs_for(query: str, use_kb: bool = True, top_k: int = 3) -> list[dict]:
    if not use_kb or not str(query or "").strip():
        return []
    return coach_kb_service.search_kb(query, top_k=top_k)


def prompt_meta() -> dict:
    bundle = prompt_bundle()
    versions = {
        key: {
            "chars": len(val),
            "sha256": hashlib.sha256(val.encode("utf-8")).hexdigest()[:16],
        }
        for key, val in bundle.items()
        if isinstance(val, str)
    }
    return {
        "prompt_versions": versions,
        "hints": bundle["hints"],
        "styles": [
            {"key": "guide", "label": "引导式"},
            {"key": "explain", "label": "讲解式"},
            {"key": "brief", "label": "简洁式"},
        ],
        "virtual_presets": bundle["presets"],
        "emotions": list(EMOTIONS),
    }


def student_context(connection, student_id: str) -> dict | None:
    return build_student_brief(connection, student_id)
