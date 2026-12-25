import json
import logging
import re

from student_learning_system.agents.paper_compare_attribution.prompt import SYSTEM_PROMPT
from student_learning_system.agents.paper_compare_attribution.schemas import PaperCompareAgentOutput
from student_learning_system.integrations import llm_gateway

FORBIDDEN = re.compile(
    r"<[^>]+>|机构无责|机构没有责任|机构不承担责任|学生不努力|学生太懒|都是学生|学生不认真|学生不配合|学生的问题|家长不配合|老师没责任|与老师无关|保过|保证提分|一定能上"
)


def delta(exams, key):
    first, last = exams[0][key], exams[-1][key]
    return last - first if first is not None and last is not None else None


def fallback(payload):
    exams = payload["compared_exams"]
    evidence = payload["evidence_refs"]
    latest = next(
        (
            ref
            for ref in evidence
            if ref["source_id"] == exams[-1]["analysis_id"]
            and ref["source_kind"] == "paper_analysis"
        ),
        None,
    )
    issues, focus = [], []
    if latest:
        archive = json.loads(latest["quote"])
        archive = archive.get("archived_data", archive)
        for point in archive.get("weak_points", []):
            taught = []
            for ref in evidence:
                if ref["source_kind"] not in ("feedback", "trial"):
                    continue
                try:
                    tags = json.loads(ref["quote"])
                except ValueError:
                    continue
                if (
                    isinstance(tags, dict)
                    and tags.get("review_status") != "draft"
                    and point in tags.get("covered_kps", [])
                ):
                    taught.append(ref["source_id"])
            refs = [latest["source_id"], *taught]
            if taught:
                issues.append(
                    dict(
                        kp_name=point,
                        issue_type="练习稳定性待核验",
                        evidence_refs=refs,
                        summary="期间授课涉及此考点，近期卷面提示需巩固；具体失分原因待复测。",
                    )
                )
            else:
                focus.append(
                    dict(
                        kp_name=point,
                        reason="近期卷面提示薄弱，期间档案未匹配授课证据，需确认覆盖。",
                        evidence_refs=refs,
                        suggested_action="核对已授内容与原卷，安排独立变式复测。",
                    )
                )
    return PaperCompareAgentOutput.model_validate(
        dict(
            subject=payload["subject"],
            compared_exams=exams,
            difficulty_calibration=dict(
                delta_difficulty=delta(exams, "difficulty"),
                raw_score_delta=delta(exams, "score"),
                calibrated_assessment="需结合题目覆盖与同类题独立表现复核。",
                comparability_warning="满分、难度及覆盖可能不同，分数差不能直接解释学习变化。",
            ),
            attribution_buckets=dict(
                stabilized_achievements=[], execution_issues=issues, next_stage_focus=focus
            ),
            neutral_summary="现有试卷与期间教学记录需逐项核验，暂不能确定归因。",
            evidence_refs=payload["evidence_refs"],
            reusable_brief_block=dict(
                headline="阶段试卷对比待复核",
                wins=[],
                gaps=[item["kp_name"] for item in issues + focus] or ["需核对同类考点及练习证据"],
                next_steps=["核对卷面、授课记录及同类题复测结果"],
            ),
        )
    )


def generate(payload, *, strict=False):
    allowed = {item["source_id"] for item in payload["evidence_refs"]}

    def valid_output(output):
        buckets = output.attribution_buckets.model_dump()
        return not FORBIDDEN.search(output.model_dump_json(exclude={"evidence_refs"})) and all(
            item["evidence_refs"] and set(item["evidence_refs"]) <= allowed
            for items in buckets.values()
            for item in items
        )

    try:
        output, mode = llm_gateway.call_json(
            "paper_compare_attribution",
            SYSTEM_PROMPT,
            payload,
            PaperCompareAgentOutput,
            tier="reasoning",
            images=None,
            strict=strict,
            validate_output=valid_output,
        )
    except llm_gateway.LLMGatewayError:
        raise
    except Exception as exc:
        if strict:
            raise
        logging.getLogger(__name__).warning("Comparison gateway failed (%s)", type(exc).__name__)
        output, mode = None, "mock_fallback"
    if output is not None and not valid_output(output):
        output = None
    if output is None:
        output, mode = fallback(payload), "mock_fallback"
    result = output.model_dump(mode="json")
    exams = payload["compared_exams"]
    result.update(
        subject=payload["subject"], compared_exams=exams, evidence_refs=payload["evidence_refs"]
    )
    result["difficulty_calibration"].update(
        delta_difficulty=delta(exams, "difficulty"), raw_score_delta=delta(exams, "score")
    )
    if any(not exam["exam_date"] for exam in exams):
        result["difficulty_calibration"]["comparability_warning"] += (
            " 部分试卷缺少考试日期，无法核实先后顺序及完整期间教学记录。"
        )
    return PaperCompareAgentOutput.model_validate(result), mode
