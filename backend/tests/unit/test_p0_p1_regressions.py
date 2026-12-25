import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from student_learning_system.agents.coach.context_adapter import _package_summary
from student_learning_system.agents.diagnosis import service as diagnosis_service
from student_learning_system.agents.meeting_report import agent as meeting_agent
from student_learning_system.agents.student_summary import agent as summary_agent
from student_learning_system.main import app
from student_learning_system.services.meeting_renewal_service import _describe_habits


class P0P1RegressionTests(unittest.TestCase):
    def test_coach_package_uses_remaining_lessons_when_balance_missing(self):
        text = _package_summary([{"subjects": ["物理"], "remaining_lessons": 16, "unit": "课时"}])
        self.assertIn("剩 16 课时", text)

    def test_wechat_validation_accepts_one_to_one_parent_greeting(self):
        text = (
            "林女士家长您好，今天和您一起回顾了林小宇近期的物理学习情况。"
            "最近两周他上课专注度明显提升，内能相关作业完成质量扎实，公式概念梳理也能跟上老师节奏。"
            "接下来我们重点巩固串并联电路识别、电表测量对象判断以及计算题规范写单位，逐步减少大题留白。"
            "会后我们约定每次课后花二十分钟完成对应变式题并做好错题归因，老师也会在每次课前抽查公式与单位，期待两周后一起看阶段进步。"
        )
        result = meeting_agent._wechat_validation_reason(meeting_agent.WechatDraft(text=text))
        self.assertEqual("", result)

    def test_student_summary_strips_json_fence_and_retries(self):
        valid = json.dumps({
            "headline": "基础概念较稳，热电计算待强化",
            "stage_tag": "基础重建期",
            "strengths": ["听课配合"],
            "weak_points": ["电表识别弱"],
            "teaching_advice": "先稳电路识别与计算规范。",
        }, ensure_ascii=False)
        with patch.object(
            summary_agent.llm_client,
            "generate_text",
            side_effect=[("bad", "llm"), (f"```json\n{valid}\n```", "llm")],
        ) as mocked:
            text, mode = summary_agent.generate_summary({}, grade="初三")
        self.assertEqual("llm", mode)
        self.assertEqual("基础概念较稳，热电计算待强化", json.loads(text)["headline"])
        self.assertEqual(2, mocked.call_count)
        self.assertEqual(1100, mocked.call_args_list[0].kwargs["max_tokens"])

    def test_student_summary_fallback_keeps_rich_report_excerpt(self):
        result = summary_agent.fallback_summary(
            {"最新入学测评报告": {"核心问题": "基础电学与热学计算存在硬缺口"}},
            "初三",
        )
        self.assertIn("基础电学与热学计算", result.headline)

    def test_diagnosis_tones_and_habit_matching_are_deterministic(self):
        for value in ("考试前复习", "应付完成", "偶尔", "一般", "考前"):
            self.assertEqual("amber", diagnosis_service._tone(value))
        self.assertEqual("red", diagnosis_service._tone("从不预习"))
        self.assertEqual(
            diagnosis_service._habit_key("课堂专注度"),
            diagnosis_service._habit_key("课堂专注"),
        )

    def test_habit_changes_are_natural_chinese(self):
        text = _describe_habits({
            "preview": "从不预习",
            "review": "考试前复习",
            "class": "一般专注",
        })
        self.assertIn("课前预习：从不预习", text)
        self.assertIn("课后复习：考试前复习", text)
        self.assertNotIn("answers: answers", text)

    def test_wrong_ids_partial_paper_is_allowed_and_marked(self):
        from student_learning_system.agents.exam_alignment import scoring
        from student_learning_system.agents.exam_alignment.schemas import TargetQuestionInput

        score, _, _ = scoring.reconcile(
            [TargetQuestionInput(q_no="1", chapter="内能", kp_name="热量", max_score=10, is_wrong=True)],
            score_mode="wrong_ids_only",
            chapter_states={},
            total_score=100,
            got_score=70,
            wrong_q_nos=["1"],
        )
        self.assertEqual(100, score.total_score)
        self.assertIn("部分试题", score.audit_note)

    def test_validation_error_contains_field_details(self):
        client = TestClient(app)
        response = client.get("/api/v1/students?page=0", headers={"X-Demo-Role": "homeroom"})
        self.assertEqual(422, response.status_code)
        body = response.json()
        self.assertEqual("INVALID_INPUT", body["code"])
        self.assertTrue(body["details"])
        self.assertIn("page", body["details"][0]["loc"])

    def test_parent_meeting_allows_score_loss_phrase_but_blocks_churn_terms(self):
        self.assertNotIn("流失", meeting_agent.PARENT_PUBLIC_FORBIDDEN_TERMS)
        self.assertIn("学员流失", meeting_agent.PARENT_PUBLIC_FORBIDDEN_TERMS)
        self.assertIn("流失风险", meeting_agent.PARENT_PUBLIC_FORBIDDEN_TERMS)
        parsed = summary_agent.parse_summary(
            '好的，结果如下：{"headline":"基础稳健","stage_tag":"电学入门期","strengths":["配合"],"weak_points":["电表"],"teaching_advice":"巩固"}'
        )
        self.assertIsNotNone(parsed)
        self.assertEqual("基础稳健", parsed.headline)


    def test_score_overview_hides_subjects_without_assessment_or_exam(self):
        overview = summary_agent.aggregate_scores(
            {"id": "S-TEST", "subjects": ["物理", "数学"]},
            [{"subject_ability": {"subjects": [{"subject": "物理", "recent_score": 52, "full_score": 90, "target_score": 76}]}}],
            [],
        )
        self.assertEqual(["物理"], [item.subject for item in overview.items])


if __name__ == "__main__":
    unittest.main()
