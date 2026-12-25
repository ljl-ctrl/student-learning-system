import logging
import re

from student_learning_system.agents.diagnosis import context
from student_learning_system.agents.diagnosis.prompt import SYSTEM_PROMPT
from student_learning_system.agents.diagnosis.schemas import (
    DiagnosisAgentOutput,
    EnrollmentDiagnosisOutput,
)
from student_learning_system.integrations import llm_gateway
from student_learning_system.services import diagnostic_service as diagnostic
from student_learning_system.services import report_renderer


def _text(value, default="依据现有学习档案"):
    text = str(value).strip() if value is not None else ""
    return text or default


def _habit_key(label):
    text = re.sub(r"[\s·:：_-]+", "", str(label or ""))
    synonyms = {
        "课前预习": "课前预习情况",
        "课前预习情况": "课前预习情况",
        "课后复习": "课后复习情况",
        "课后复习情况": "课后复习情况",
        "作业完成": "作业完成情况",
        "作业完成情况": "作业完成情况",
        "课堂专注": "课堂专注度",
        "课堂专注度": "课堂专注度",
        "错题整理": "错题整理习惯",
        "错题整理习惯": "错题整理习惯",
        "知识总结": "知识总结习惯",
        "知识总结习惯": "知识总结习惯",
    }
    return synonyms.get(text, text)


def _tone(status):
    text = str(status or "")
    if any(word in text for word in ("偶尔", "一般", "波动", "很少", "考前", "考试前", "应付")):
        return "amber"
    if any(word in text for word in ("从不", "不", "无", "缺失", "没有", "失控", "下滑")):
        return "red"
    return "green"


def _knowledge_lists(row):
    groups = {"good": [], "mid": [], "bad": [], "not_learned": []}
    source = row.get("knowledge_self_assessment") or row.get("mastery") or row.get("mastery_points") or {}
    if isinstance(source, list):
        source = {item.get("name") or item.get("id"): item.get("status") for item in source if isinstance(item, dict)}
    for name, status in source.items():
        if status in ("掌握较好", "较好", "已掌握"):
            groups["good"].append(name)
        elif status in ("掌握一般", "一般", "基本掌握"):
            groups["mid"].append(name)
        elif status in ("掌握不理想", "不理想", "薄弱"):
            groups["bad"].append(name)
        else:
            groups["not_learned"].append(name)
    return groups


def paper_summary(source):
    data = source.get("analysis_json") or {}
    meta = data.get("paper_meta") or {}
    archive = source.get("archived_data") or {}
    total = meta.get("total_score") or archive.get("total_score")
    difficulty = meta.get("difficulty") or archive.get("difficulty")
    ranges = ((2, "简单"), (3, "中等偏易"), (4, "中等"), (5, "中等偏难"), (6, "困难"))
    ratios = data.get("difficulty_ratio") or {}
    got = archive.get("got_score")
    return dict(
        paper_title=source.get("filename") or source.get("subject") or "入学试卷",
        parsed_note="已解析原卷" + (f" · 单次样本 {got:g}/{total:g}" if got is not None and total else ""),
        total_score_label=f"{total:g} 分" if total else "原卷未标注",
        duration_label=f"{meta['duration_minutes']} 分钟" if meta.get("duration_minutes") else "原卷未标注时长",
        question_count_label=f"共 {meta['question_count']} 题" if meta.get("question_count") else "原卷题量未记录",
        question_breakdown="、".join(meta.get("question_types") or []),
        difficulty_score=difficulty,
        difficulty_label=next(label for limit, label in ranges if difficulty < limit) if difficulty else "未记录",
        ratio_note=" / ".join(f"{label} {value:g}%" for label, value in ratios.items()),
        discrimination_label=meta.get("discrimination") or "未记录",
        discrimination_note=meta.get("discrimination_note") or "",
        question_types=[dict(type_name=row["type_name"], count_and_score=f"{row['count']} 题 / {row['score']:g} 分",
                             ratio_pct=row["ratio_pct"], modules_and_features=row["modules_and_features"])
                        for row in data.get("question_type_rows") or []],
    )


def align_with_inputs(structured, payload):
    """Keep report measurements and classifications tied to the submitted evidence."""
    papers = payload.get("baseline_papers") or []
    structured["module3_paper_summary"] = paper_summary(papers[0]) if papers else None
    scope = "长期基线采用问卷自报成绩，作为水平与目标规划依据。"
    scope += ("已解析原卷仅代表一次考试样本，单次得分与长期基线分别展示。" if papers
              else "未上传原卷，基于自报基线与卷面反馈诊断。")
    structured["module1_cover"]["data_scope_note"] = scope + structured["module1_cover"]["data_scope_note"]
    assessment = payload.get("assessment") or {}
    ability = assessment.get("subject_ability") or {}
    inputs = ability.get("subjects") or []
    if isinstance(inputs, dict):
        inputs = list(inputs.values())
    habits = payload.get("habits") or (assessment.get("habits_personality") or {}).get("habits") or {}
    habit_defs = diagnostic.CATALOG["habits"][:6]
    for subject in structured["module4_subject_diagnosis"]["subjects"]:
        row = next((r for r in inputs if r["label"] == subject["subject"]), inputs[0] if inputs else {})
        subject["knowledge_points"].update(_knowledge_lists(row))
        model_habits = subject["habits"]
        by_key = {_habit_key(h.get("habit")): h for h in model_habits if isinstance(h, dict)}
        status_rows = []
        for definition in habit_defs:
            status = habits.get(definition["key"])
            match = by_key.get(_habit_key(definition["label"]))
            impact = (
                match.get("impact")
                if status and match and match.get("impact")
                else "可通过日常行为观察评估此项习惯。"
            )
            status_rows.append(dict(habit=definition["label"], status=status or "未选择",
                                    tone=_tone(status) if status else "blue",
                                    impact=impact))
        subject["habits"] = status_rows
        kp = subject.get("knowledge_points") or {}
        if isinstance(kp.get("highlight_finding"), str):
            kp["highlight_finding"] = re.sub(r"^(?:💡\s*)?亮点发现[：:]\s*", "", kp["highlight_finding"]).strip()
    deep = structured["module5_deep_analysis"]
    if papers:
        model_cards = deep["weak_cards"]
        cards = []
        for paper in papers:
            analysis = paper.get("analysis_json") or {}
            questions = {question["q_no"]: question for question in analysis.get("questions") or []}
            assessment_row = next((row for row in inputs if diagnostic.normalize_subject_name(row.get("subject_key")) ==
                                   diagnostic.normalize_subject_name(paper.get("subject"))), {})
            self_assessment = assessment_row.get("knowledge_self_assessment") or {}
            for focus in analysis.get("focus_items") or []:
                number = focus["q_no"]
                card = next((c for c in model_cards if c.get("question_no") == number), None)
                wrong = focus["is_wrong_marked"]
                question = questions.get(number, {})
                concepts = [focus["kp_name"], question.get("module"), question.get("sub_topic")]
                rating = next((status for name, status in self_assessment.items()
                               if any(concept and (name in concept or concept in name) for concept in concepts)), None)
                bias_tag = (f"自评{rating} · 本卷已标错" if rating and wrong else
                            f"自评{rating}" if rating else card["bias_tag"] if card else "")
                bias_tone = "amber" if wrong and rating == "掌握较好" else card["bias_tone"] if card else "blue"
                cards.append(dict(
                    question_no=number, index_label=f"第 {number} 题", title=focus["kp_name"],
                    freq_tag="本卷已标错" if wrong else "关键分水岭题", freq_tone="red" if wrong else "blue",
                    bias_tag=bias_tag, bias_tone=bias_tone,
                    tested_content=focus.get("tested_content") or focus["kp_name"],
                    student_issue=(card["student_issue"] if card else focus["loss_reason"]) if wrong else "可用于检验该考点的应用能力与解题策略。",
                    core_attribution=card["core_attribution"] if card else (focus.get("core_attribution") or focus["missing_prereq"]),
                ))
        deep["weak_cards"] = cards
    return DiagnosisAgentOutput.model_validate(structured).model_dump(mode="json")


def _habit_risk_tags(habits, habit_defs):
    tags = []
    label_map = {
        "preview": "课前预习不足",
        "review": "复习巩固节奏不稳",
        "homework": "作业完成质量待稳固",
        "errorbook": "错题复盘未闭环",
        "summary": "归纳总结习惯薄弱",
        "class": "课堂专注与记录待加强",
    }
    for item in habit_defs:
        key = item["key"]
        status = _text(habits.get(key), "")
        if _tone(status) in ("red", "amber"):
            tags.append(label_map.get(key, f"{item['label']}待稳固"))
        if len(tags) >= 3:
            break
    if not tags:
        tags.append("考场审题与限时复核需持续巩固")
    return tags[:3]


def _communication_style(dominant_color):
    return {
        "red": "目标感与行动意愿较强，沟通宜先给关键结论与短期可量化小目标。",
        "yellow": "表达活跃重视认可，沟通宜先肯定具体亮点再以互动式引导拆解问题。",
        "blue": "逻辑清晰注重细节依据，沟通宜用数据与条理化步骤清单呈现改进路径。",
        "green": "温和稳重重视节奏安全感，沟通宜保持耐心鼓励并明确每周可执行小步。",
    }.get(
        dominant_color,
        "偏好条理清晰的反馈方式，沟通宜先肯定已有基础，再给出具体可落地的学习建议。",
    )


def _build_profile_snapshot(payload, subjects, weak_names, habits, habit_defs):
    metrics = payload.get("metrics") or {}
    dominant_color = metrics.get("personality_color")
    subject_names = "、".join(dict.fromkeys(item["subject"] for item in subjects)) or "综合学科"
    rate_parts = []
    for item in metrics.get("score_rates") or []:
        current = item.get("current_rate")
        target = item.get("target_rate")
        if isinstance(current, (int, float)) and isinstance(target, (int, float)):
            rate_parts.append(f"{item['subject']}当前约{current:.0f}%、目标约{target:.0f}%")
        elif isinstance(current, (int, float)):
            rate_parts.append(f"{item['subject']}当前约{current:.0f}%")
    baseline_phrase = "；".join(rate_parts) or f"{subject_names}已建立基础学习档案"
    weak_modules = list(dict.fromkeys(name for name in weak_names if str(name).strip()))[:5]
    weak_phrase = "、".join(weak_modules[:3]) if weak_modules else "高权重综合应用专题"
    risk_tags = _habit_risk_tags(habits, habit_defs)
    risk_phrase = "、".join(risk_tags[:2])
    summary = (
        f"学员{subject_names}基线清晰（{baseline_phrase}），常规基础板块具备支撑力。"
        f"当前主要薄弱集中在{weak_phrase}，叠加{risk_phrase}等执行细节风险，导致综合题得分稳定性仍有提升空间。"
        "后续建议先以限时训练和错题重做止住常规漏分，再围绕核心薄弱专题建立模板化拆解流程，并配合定期变式复测稳步推进目标。"
    )
    if len(summary) > 150:
        summary = summary[:149] + "。"
    return dict(
        overview_summary=summary,
        habit_risk_tags=risk_tags[:3],
        baseline_weak_modules=weak_modules,
        communication_style=_communication_style(dominant_color),
    )


def fallback(payload):
    rows = payload["metrics"]["score_rates"]
    subject_rows = payload["assessment"].get("subject_ability", {}).get("subjects", [])
    habits = payload["assessment"].get("habits_personality", {}).get("habits", {})
    habit_defs = diagnostic.catalog(None)["habits"][:6]
    answers = [
        item for item in payload.get("personality_answers", []) if item.get("selected")
    ]
    evidence_items = [
        f"第 {item['question_no']} 题选 {item['selected']}" for item in answers[:4]
    ]

    overview = []
    subjects = []
    weak_names = []
    for index, row in enumerate(subject_rows or [{"label": "综合学科"}]):
        subject = row.get("label") or row.get("subject_name") or "综合学科"
        rate = rows[index] if index < len(rows) else {}
        recent_rate = (
            f"{rate['recent']:.1f}%" if isinstance(rate.get("recent"), (int, float)) else "按自报分数计算"
        )
        target_rate = (
            f"{rate['target']:.1f}%" if isinstance(rate.get("target"), (int, float)) else "按目标分数规划"
        )
        gap = (
            f"距目标 {row['target_score'] - row['recent_score']:g} 分"
            if isinstance(row.get("target_score"), (int, float))
            and isinstance(row.get("recent_score"), (int, float))
            else "目标差距按分数动态跟踪"
        )
        knowledge = _knowledge_lists(row)
        weak_names.extend(knowledge["bad"][:3])
        habit_rows = []
        for item in habit_defs:
            status = _text(habits.get(item["key"]), "常规执行")
            habit_rows.append(
                dict(
                    habit=item["label"],
                    status=status,
                    tone=_tone(status),
                    impact=f"{item['label']}当前处于“{status}”状态，直接影响课堂吸收稳定性与综合题得分上限。",
                )
            )
        subjects.append(
            dict(
                subject=subject,
                habits=habit_rows,
                knowledge_points=knowledge
                | {
                    "good_note": "基本盘相对稳固",
                    "mid_note": "提分性价比最高",
                    "bad_note": "优先攻坚突破",
                },
                highlight_finding="基础与常规模块具备支撑力，核心提分空间集中在方法框架化与考场限时执行。",
                personality_cross_analysis=[
                    dict(
                        trait="学习偏好特征",
                        evidence_items=evidence_items or ["综合问卷行为记录"],
                        learning_behavior="倾向先理清框架再推进任务，注重学习节奏与环境稳定性。",
                        strength_or_issue="优势在于态度扎实；需重点植入错题重做触发器与考场舍得规则。",
                    )
                ],
                overall_link="稳定习惯托住成绩下限，方法模板与限时训练决定能否突破分数平台期。",
            )
        )
        overview.append(
            dict(
                subject=subject,
                headline=f"得分率 {recent_rate}，目标 {target_rate}",
                detail=f"{gap}，长期基线与单次试卷表现分开评估，聚焦高频薄弱模块与执行习惯闭环。",
            )
        )

    papers = payload.get("baseline_papers") or []
    summary_paper = paper_summary(papers[0]) if papers else None

    focus_topic = "、".join(dict.fromkeys(weak_names)) or "核心综合专题"
    profile_snapshot = _build_profile_snapshot(payload, subjects, weak_names, habits, habit_defs)
    return DiagnosisAgentOutput.model_validate(
        dict(
            module1_cover=dict(
                persona_tag="潜力待发型",
                report_title=f"{subjects[0]['subject']}个性化学习诊断报告",
                tag_interpretation="当前已具备一定常规基础与执行意愿，提分突破口主要在于方法模板固化、错题复盘闭环与限时策略优化。",
                data_scope_note="本报告严格区分自报长期基线与单次试卷发挥样本，采用本地预览模式生成（请配置真实模型 Key 后重跑深度分析）。",
                display_subtitle="学情分析系统 · 完整 7 模块结构化诊断（预览模式）",
            ),
            module2_overview=dict(
                subject_diagnoses=overview,
                core_problem_title="核心问题总结",
                core_problem_summary=f"基本盘能够稳住下限，但高权重专题（{focus_topic}）缺少套路化拆解框架，叠加错题复盘不闭环，导致提分停留在平台期。",
            ),
            module3_paper_summary=summary_paper,
            module4_subject_diagnosis=dict(subjects=subjects),
            module5_deep_analysis=dict(
                section_subtitle="关键薄弱点与自评核验",
                weak_cards=[
                    dict(
                        index_label="薄弱点 ①",
                        title=focus_topic,
                        freq_tag="重点关注",
                        freq_tone="amber",
                        bias_tag="✅ 基本一致",
                        bias_tone="green",
                        tested_content="综合应用与高频失分核心知识板块",
                        student_issue="常规基础尚可，但在限时条件下对综合题第一步切入与计算稳定性控制不足。",
                        core_attribution="方法问题 > 习惯问题 > 认知问题",
                    )
                ],
                bias_summary="自评已能指出主要薄弱板块，认知方向整体清醒；后续重点是把平时能算出的题转化为考场限时能稳拿分的题。",
            ),
            module6_cross_validation=dict(
                cross_checks=[
                    dict(
                        dimension="习惯 ⇄ 知识点",
                        finding="日常复习习惯与基础板块表现一致，薄弱专题集中在综合度较高的章节。",
                        status_tag="✅ 高度一致",
                        tone="green",
                    ),
                    dict(
                        dimension="知识点 ⇄ 错题",
                        finding="自评薄弱模块与高频失分方向基本重合，具备明确攻坚抓手。",
                        status_tag="✅ 一致",
                        tone="green",
                    ),
                    dict(
                        dimension="习惯 ⇄ 错题",
                        finding="具有反思意识但错题重刷频次偏低，存在轻度知行落差。",
                        status_tag="⚠️ 行为偏差",
                        tone="amber",
                    ),
                ],
                bias_note="关键矛盾并非态度不端正，而是缺乏高频错题闭环与固定解题步骤检查。",
                core_attribution_formula="方法问题 > 习惯问题 > 认知问题",
                core_attribution_analysis="基础盘稳定但高分段缺少模板化拆解，导致耗时偏长与同类失分重复出现。",
                correction_path="前 3 周先固化高频专题模板与限时规则，再滚动建立每周错题变式复测闭环。",
            ),
            module7_improvement_plan=dict(
                route_subtitle="三阶段提分落地路线",
                strategies=[
                    dict(
                        plan_type="短期突破型",
                        tone="green",
                        timeline="1–3 周",
                        focus_area="中档止漏与高频常规模板",
                        current_rate="按基线得分率",
                        target_rate="稳定抬升",
                        gap_and_difficulty="难度：低",
                        strategy="每日限时练堵住审题与计算漏分，快速建立涨分正反馈。",
                    ),
                    dict(
                        plan_type="中期攻坚型",
                        tone="amber",
                        timeline="4–8 周",
                        focus_area=focus_topic,
                        current_rate="薄弱板块",
                        target_rate="稳拿基础与中档问",
                        gap_and_difficulty="难度：中高",
                        strategy="按母题模型拆解切入步骤，配合同源变式题滚动验收。",
                    ),
                ],
                quadrants=[
                    dict(
                        key="gap",
                        title="补短板",
                        subtitle="一对一优先",
                        hit=True,
                        description="针对明确薄弱专题建立模板化拆解流程。",
                    ),
                    dict(
                        key="efficiency",
                        title="提效率",
                        subtitle="专题串讲",
                        hit=True,
                        description="压缩常规题耗时，优化考场时间分配。",
                    ),
                    dict(
                        key="sprint",
                        title="做冲刺",
                        subtitle="模考复盘",
                        hit=False,
                        description="阶段节点接入全真套卷节奏与舍得演练。",
                    ),
                    dict(
                        key="management",
                        title="抓管理",
                        subtitle="周度验收",
                        hit=False,
                        description="每周固定抽查一次错题重做闭环即可。",
                    ),
                ],
                course_combo_title="补短板 + 专题强化（建议配置）",
                course_combo_detail="以一对一拆解核心薄弱专题为主，配合定期限时套卷与错题复测验收。",
                behavior_corrections=[
                    dict(
                        item="错题整理闭环",
                        action="只收中档失分题与压轴前两问，遮住答案周末独立重算。",
                        frequency="每周 1 次",
                        expected_effect="显著降低同类错误重复率。",
                        three_party_split="学生重做；家长提醒时间；机构老师变式复测。",
                    ),
                    dict(
                        item="选填限时训练",
                        action="卡表完成常规题组，遇卡壳题标记先跳过。",
                        frequency="每周 3 次",
                        expected_effect="为综合大题预留充足时间。",
                        three_party_split="学生执行；家长协助计时；机构提供梯度题包。",
                    ),
                ],
                parent_actions=[
                    "保障晚间安静有序的学习环境。",
                    "协助监督每周固定错题重刷节点。",
                    "复盘时多肯定过程提效，不施压单次波动。",
                ],
                student_actions=[
                    "坚持按周整理并遮答案重做错题。",
                    "课上卡点当场标记提问，不拖延到考前。",
                    "严格执行考场限时跳过与末段复查规则。",
                ],
                org_actions=[
                    "提供结构化专题方法讲义与步骤清单。",
                    "每周抽查同源变式题验证真实掌握。",
                    "按阶段输出分项得分率与时间分配追踪。",
                ],
                expected_outcomes=[
                    dict(
                        subject=subjects[0]["subject"],
                        score_shift="稳步突破当前平台期",
                        path="第 1 月止漏提速，第 2 月专题攻坚，第 3 月套卷节奏成型。",
                    )
                ],
                confidence_note="成绩突破平台期 → 解题确定感增强 → 形成方法提效与主动复盘的良性循环。",
            ),
            profile_snapshot=profile_snapshot,
            generation_mode="mock_fallback",
        )
    )


def valid_output(output):
    raw = output.model_dump_json()
    if output.profile_snapshot is not None and len(output.profile_snapshot.habit_risk_tags) > 3:
        return False
    return "teacher_brief" not in raw and not re.search(
        r"<[^>]+>|保过|保证提分|一定能上", raw
    )


def generate(profile, assessment, created_at, papers=None, *, strict=False):
    payload = context.build(profile, assessment, papers or [])
    def call(prompt):
        return llm_gateway.call_json(
            "diagnosis", prompt, payload, EnrollmentDiagnosisOutput,
            tier="reasoning", strict=strict, validate_output=valid_output,
        )

    try:
        try:
            output, mode = call(SYSTEM_PROMPT)
        except llm_gateway.LLMGatewayError as exc:
            if exc.error_type not in ("ValidationError", "JSONDecodeError", "invalid_output", "truncated", "empty_content"):
                raise
            output, mode = call(SYSTEM_PROMPT + "\n请重新生成完整的 JSON 对象。所有必填字段必须存在，"
                                "各模块保留核心证据及行动，单条文字精炼。严格遵守数组条数、摘要字数、"
                                "枚举与数值类型限制，确保最终闭合 JSON。")
    except llm_gateway.LLMGatewayError:
        raise
    except Exception as exc:
        if strict:
            raise
        logging.getLogger(__name__).warning(
            "Diagnosis gateway failed (%s)", type(exc).__name__
        )
        output, mode = None, "mock_fallback"
    if output is None or not valid_output(output):
        output, mode = fallback(payload), "mock_fallback"
    if output.profile_snapshot is None:
        fallback_snapshot = fallback(payload).profile_snapshot
        output = output.model_copy(update={"profile_snapshot": fallback_snapshot})
    output.generation_mode = mode
    structured = align_with_inputs(output.model_dump(mode="json"), payload)
    result, personality = diagnostic.report(
        profile, assessment, created_at, structured=structured, baseline_papers=papers or []
    )
    html = report_renderer.render_report_v3(
        profile, assessment, created_at, structured, papers or []
    )
    result.update(
        mode=mode,
        status="draft",
        is_baseline=True,
        report_json=structured,
        report_html=html,
        template_version="v3",
    )
    return result, personality
