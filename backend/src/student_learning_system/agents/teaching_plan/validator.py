import math
import re

from student_learning_system.agents.lesson_summary.context import load_chapter_catalog
from student_learning_system.services.diagnostic_service import normalize_subject_name

from .schemas import PlanStage, PlanWarning, TeachingPlanContent

SUMMARY = re.compile(r"^(?:合计|总计|汇总|小计|完整辅导计划|(?:说明|备注)(?:$|[：:\s（(0-9]))")
TOTAL_PREFIX = ("课次数不一致", "课时总数不一致", "缺少课时")
LEGACY_STATUS = {"in_progress": "pending", "adjusted": "pending"}
STATE_STAGE_NAMES = {"已完成", "待推进", "待授课", "进行中", "已调整", "已跳过"}


def canonical(value):
    return re.sub(r"[\s《》、，,与和及·]", "", value)


def _warning(code, level, title, message, meta=None):
    return PlanWarning(code=code, level=level, title=title, message=message, meta=meta or {})


def _add_warning(plan, warning):
    if not any(w.code == warning.code and w.message == warning.message for w in plan.actionable_warnings):
        plan.actionable_warnings.append(warning)
    if len(plan.actionable_warnings) > 4:
        plan.actionable_warnings = plan.actionable_warnings[:4]


def _normalise_status(item):
    legacy = item.status
    if legacy in LEGACY_STATUS:
        item.status = LEGACY_STATUS[legacy]
        return legacy
    return None


def _clean_remark(item):
    if not item.remark:
        return
    value = item.remark.strip()
    if re.fullmatch(r"(?:第\s*[0-9一二三四五六七八九十]+\s*[次节课]|第[Nn]\s*[次节课]|第\s*[0-9一二三四五六七八九十]+次)", value):
        item.remark = None


def _topic_kind(topic):
    if re.search(r"冲刺|综合|模拟|考前", topic):
        return "综合冲刺"
    if re.search(r"专题|模块|复习|巩固|刷题", topic):
        return "专题复习"
    if re.search(r"新课|同步|学习|电学|力学|函数|几何|语法", topic):
        return "新课学习"
    return "课程推进"


def _stage_name(value):
    value = (value or "").strip()
    if not value or value in STATE_STAGE_NAMES or value == "主阶段":
        return "课程推进"
    return value


def _build_stages(plan):
    groups = []
    by_name = {}
    for item in plan.items:
        name = _stage_name(item.phase_name)
        item.phase_name = name
        if name not in by_name:
            by_name[name] = []
            groups.append((name, by_name[name]))
        by_name[name].append(item)
    if len(groups) == 1 and len(plan.items) > 3 and groups[0][0] == "课程推进":
        kinds = [_topic_kind(item.topic) for item in plan.items]
        if len(set(kinds)) > 1:
            split = []
            for item, kind in zip(plan.items, kinds, strict=True):
                item.phase_name = kind
                if not split or split[-1][0] != kind:
                    split.append((kind, []))
                split[-1][1].append(item)
            groups = split
            _add_warning(
                plan,
                _warning(
                    "STAGE_AUTO_SPLIT",
                    "info",
                    "已按教学性质拆分阶段",
                    "原计划阶段内容跨度较大，已拆分为更清晰的教学阶段，请确认分界。",
                    {"stage_count": len(groups)},
                ),
            )
    plan.stages = [
        PlanStage(stage_id=f"stage-{index}", stage_order=index, name=name, items=list(items))
        for index, (name, items) in enumerate(groups, 1)
    ]


def _phases(plan, body):
    completed = re.search(r"已完成\s*(\d+)\s*(?:次|节)", body)
    done = int(completed[1]) if completed else 0
    if done > len(plan.items) or any(i.planned_sessions != 1 for i in plan.items):
        plan.parse_audit_logs.append("正文次数与明细不能逐一对应，未自动回填完成状态")
        _add_warning(
            plan,
            _warning(
                "COMPLETED_INFERRED",
                "warning",
                "完成状态需要确认",
                "原文中的已完成次数无法与课次明细逐一对应，请手动核对。",
            ),
        )
        return
    if done:
        for item in plan.items[:done]:
            if item.status == "pending":
                item.status = "completed"
        plan.parse_audit_logs.append(f"根据正文推断第 1–{done} 次已完成")
        _add_warning(
            plan,
            _warning(
                "COMPLETED_INFERRED",
                "warning",
                "已识别已完成课次",
                f"根据原文推断前 {done} 次已讲授，请确认完成范围。",
                {"count": done},
            ),
        )
    phases = re.findall(r"((?:寒假|暑假|期中|期末)[前后])\s*(?:共)?安排\s*(\d+)\s*次", body)
    if phases and done + sum(int(n) for _, n in phases) == len(plan.items):
        for name, count in phases:
            end = done + int(count)
            for item in plan.items[done:end]:
                if _stage_name(item.phase_name) == "课程推进":
                    item.phase_name = name
            done = end
        plan.parse_audit_logs.append(
            "根据正文推断阶段划分：" + "、".join(f"{k} {n} 次" for k, n in phases)
        )
    elif phases:
        plan.parse_audit_logs.append("正文阶段次数与明细不符，未自动覆盖阶段")
        _add_warning(
            plan,
            _warning(
                "OTHER",
                "warning",
                "阶段划分需要确认",
                "原文阶段次数与课次明细不一致，请手动核对阶段分界。",
            ),
        )


def _legacy_warning_strings(plan):
    for message in plan.extraction_warnings:
        if message.startswith("根据正文推断"):
            _add_warning(plan, _warning("COMPLETED_INFERRED", "warning", "已识别已完成课次", message))
        elif message.startswith("课次数不一致"):
            _add_warning(plan, _warning("TOTAL_MISMATCH", "warning", "课次数不一致", message))
        elif message.startswith("课时总数不一致"):
            _add_warning(plan, _warning("TOTAL_MISMATCH", "warning", "课时总数不一致", message))
        else:
            plan.parse_audit_logs.append(message)


def _key_points_from_topic(topic):
    title = topic[:120]
    if re.search(r"冲刺|模拟|模考|综合练习", topic):
        return [f"训练「{title}」的典型题型与答题步骤", "复盘易失分环节，归纳检查方法"]
    if re.search(r"复习|专题|巩固|讲评|练习", topic):
        return [f"梳理「{title}」涉及的核心知识", "归纳常见错因并巩固典型解法"]
    return [f"掌握「{title}」的核心概念及适用条件", "用基础例题练习并检验理解"]


def validate_plan(
    data: TeachingPlanContent, body="", grade_hint="", *, fill_missing_key_points=False,
    allow_empty=False, preserve_sequence=False,
):
    plan = data.model_copy(deep=True)
    plan.subject = normalize_subject_name(plan.subject)
    if not plan.subject:
        raise ValueError("请补充科目")
    if grade_hint and plan.grade and canonical(plan.grade) != canonical(grade_hint):
        _add_warning(
            plan,
            _warning(
                "GRADE_MISMATCH",
                "error",
                "年级信息不一致",
                f"计划原文为「{plan.grade}」，与学生档案「{grade_hint}」不一致，请确认以哪个为准。",
                {"plan_grade": plan.grade, "profile_grade": grade_hint},
            ),
        )
    plan.items = [i for i in plan.items if not SUMMARY.match(i.topic.strip())]
    if not plan.items and not allow_empty:
        raise ValueError("过滤合计和说明后没有有效课次")
    for item in plan.items:
        legacy = _normalise_status(item)
        if legacy:
            plan.parse_audit_logs.append(f"旧状态 {legacy} 已兼容映射为 pending")
        _clean_remark(item)
    _legacy_warning_strings(plan)
    plan.extraction_warnings = [w for w in plan.extraction_warnings if not w.startswith(TOTAL_PREFIX)]
    warnings = plan.extraction_warnings
    if body:
        _phases(plan, body)
    catalog = load_chapter_catalog(plan.subject, plan.grade or "")
    standard = {canonical(c): c for c in catalog}
    for seq, item in enumerate(plan.items, 1):
        if not preserve_sequence:
            item.seq = seq
        if fill_missing_key_points and not item.key_points:
            item.key_points = _key_points_from_topic(item.topic)
        name = canonical(item.topic)
        matched = (
            [standard[name]]
            if name in standard
            else [standard[canonical(t)] for t in item.normalized_chapters if canonical(t) in standard]
        )
        if not matched:
            matched = [c for c in catalog if len(canonical(c)) > 1 and canonical(c) in name]
            matched = [c for c in matched if not any(c != d and canonical(c) in canonical(d) for d in matched)]
        item.normalized_chapters = list(dict.fromkeys(matched)) or [
            re.sub(r"\s+", "", item.topic).strip("《》") or item.topic
        ]
        if item.planned_hours is None:
            warnings.append(f"缺少课时：第 {seq} 次，请补充")
    sessions = sum(i.planned_sessions for i in plan.items)
    hours = math.fsum(i.planned_hours or 0 for i in plan.items)
    if plan.declared_total_sessions and plan.declared_total_sessions != sessions:
        message = f"课次数不一致：明细 {sessions} 次，声明 {plan.declared_total_sessions} 次"
        warnings.append(message)
        _add_warning(plan, _warning("TOTAL_MISMATCH", "warning", "课次数不一致", message))
    if plan.declared_total_hours and not math.isclose(hours, plan.declared_total_hours):
        message = f"课时总数不一致：明细 {hours:g}，声明 {plan.declared_total_hours:g}"
        warnings.append(message)
        _add_warning(plan, _warning("TOTAL_MISMATCH", "warning", "课时总数不一致", message))
    _build_stages(plan)
    plan.extraction_warnings = list(dict.fromkeys(warnings))
    for warning in plan.actionable_warnings:
        if warning.message not in plan.extraction_warnings:
            plan.extraction_warnings.append(warning.message)
    plan.parse_audit_logs = list(dict.fromkeys(plan.parse_audit_logs))[:100]
    return plan
