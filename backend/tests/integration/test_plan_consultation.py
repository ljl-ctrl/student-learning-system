import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from student_learning_system import main
from student_learning_system.services.assessment_service import TITLES
from student_learning_system.services.plan_service import compute_plan_progress
from tests.support.mysql_database import isolated_database

STUDENTS = "/api/v1/students"
PLAN = STUDENTS + "/S001/plan"
CONSULTATION = STUDENTS + "/S001/consultation"
HOMEROOM = {"X-Demo-Role": "homeroom"}
CONSULTANT = {"X-Demo-Role": "consultant"}
RECORD = dict(
    course_recommendations=["每周两课"], open_questions=["确认上课时间"], notes="待家长确认"
)
PRIVATE_NOTE = "仅供内部：课堂原文不得出现在谈单中"
DATA = dict(
    questionnaire={"经历": "已学习一次函数"},
    subject_ability={"数学": {"初始水平": "会作图"}},
    habits_personality={"观察": "尝试独立作答"},
    parent_goals={"核心诉求": "巩固一次函数", "阶段目标": "独立完成基础应用题"},
)


class TestPlanConsultation(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def unpack(self, response, status=200):
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def submit(self):
        return self.unpack(
            self.client.post(
                "/api/v1/lessons/L001/students/S001/feedback",
                headers={"Idempotency-Key": "plan-feedback-01"},
                json=dict(raw="一次函数图像、一次函数增减性。" + PRIVATE_NOTE, lesson_version=1),
            )
        )

    def archive(self):
        return self.unpack(
            self.client.post(
                STUDENTS + "/S001/assessments/archive",
                json=DATA,
                headers={**HOMEROOM, "Idempotency-Key": "plan-baseline-01"},
            )
        )

    def test_consultation_aggregates_baseline_and_draft_without_feedback(self):
        draft = self.unpack(self.client.get(STUDENTS + "/S004/consultation", headers=CONSULTANT))
        self.assertEqual(draft["student"]["id"], "S004")
        self.assertEqual(draft["assessment_source"], "draft")
        self.assertEqual(draft["parent_goals"]["核心诉求"], "先巩固有理数运算")
        self.assertEqual(set(draft["diagnostic_summaries"]), set(TITLES))
        self.assertTrue(draft["open_questions"])
        snapshot = self.archive()["baseline_snapshot"]
        self.submit()
        for headers in ({}, HOMEROOM, CONSULTANT):
            with self.subTest(headers=headers):
                response = self.client.get(CONSULTATION, headers=headers)
                view = self.unpack(response)
                self.assertEqual(view["assessment_source"], "baseline")
                self.assertEqual(view["parent_goals"], DATA["parent_goals"])
                self.assertEqual(view["student"]["id"], "S001")
                self.assertEqual(
                    view["diagnostic_summaries"],
                    {
                        key: {field: report[field] for field in ("title", "summary")}
                        for key, report in snapshot["reports"].items()
                    },
                )
                self.assertTrue(view["isolation_notice"])
                for forbidden in (
                    "S004",
                    draft["parent_goals"]["核心诉求"],
                    "raw_note",
                    "internal_evidence",
                    "teacher_view",
                    PRIVATE_NOTE,
                ):
                    self.assertNotIn(forbidden, response.text)
        self.assertEqual(self.unpack(self.client.get(PLAN), 200)["progress"]["total_actual"], 2)

    def test_role_permissions(self):
        me = self.unpack(self.client.get("/api/v1/me", headers=CONSULTANT))
        self.assertEqual((me["id"], me["name"], me["campus"]), ("C1", "王顾问", "演示校区"))
        self.assertEqual(me["actions"], self.unpack(self.client.get("/api/v1/me"))["actions"])
        self.assertEqual(
            self.unpack(self.client.get("/api/v1/tasks", headers=CONSULTANT)),
            self.unpack(self.client.get("/api/v1/tasks")),
        )
        draft = {
            "title": "测试计划",
            "stages": self.unpack(self.client.get(PLAN))["current"]["stages"],
        }
        allowed = (
            self.client.put(CONSULTATION, json=RECORD),
            self.client.post(PLAN + "/generate-draft", headers=CONSULTANT),
            self.client.put(PLAN + "/draft", headers=CONSULTANT, json=draft),
            self.client.post(
                PLAN + "/confirm", headers={**CONSULTANT, "Idempotency-Key": "denied-01"}
            ),
            self.client.get(STUDENTS + "/S001/timeline", headers=CONSULTANT),
            self.client.get("/api/v1/lessons/L001", headers=CONSULTANT),
        )
        for response in allowed:
            self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(self.unpack(self.client.get(PLAN))["draft"])

    def test_seed_progress_changes_after_real_feedback(self):
        before = self.unpack(self.client.get(PLAN))
        self.assertEqual(before["current"]["version"], 1)
        self.assertEqual(before["current"]["status"], "confirmed")
        self.assertEqual(before["progress"]["total_planned"], 7)
        self.assertEqual(before["progress"]["overall_deviation"], -7)
        self.assertEqual(
            [stage["status"] for stage in before["progress"]["stages"]], ["not_started"] * 3
        )
        self.submit()
        progress = self.unpack(self.client.get(PLAN, headers=CONSULTANT))["progress"]
        self.assertEqual([stage["actual_lessons"] for stage in progress["stages"]], [1, 1, 0])
        self.assertEqual(
            [stage["status"] for stage in progress["stages"]],
            ["consolidating", "consolidating", "not_started"],
        )
        self.assertEqual((progress["total_actual"], progress["overall_deviation"]), (2, -5))
        self.assertNotIn(PRIVATE_NOTE, str(progress))
        self.archive()
        self.assertEqual(self.unpack(self.client.get(PLAN))["progress"]["total_actual"], 0)

    def test_teacher_plan_extraction_is_preview_only(self):
        self.unpack(self.client.post(PLAN + "/generate-draft"))
        before = self.unpack(self.client.get(PLAN))
        body = {"subject": "英语", "text": "第一阶段阅读，先练定位主旨。"}
        path = PLAN + "/extract"
        self.unpack(self.client.post(path, json={**body, "text": "  "}), 422)
        self.unpack(self.client.post(path, json=body), 503)
        stage = dict(name="阅读", goal="定位主旨", planned_lessons=None, acceptance_method="")
        with patch.object(main, "extract_teacher_plan", return_value=main.ExtractedPlan(stages=[])):
            self.unpack(self.client.post(path, json=body), 422)
        with patch("student_learning_system.services.plan_service.llm_client.generate_json") as ai:
            ai.return_value = (main.ExtractedPlan(stages=[stage]), "llm")
            result = self.unpack(self.client.post(path, json=body))
            self.assertEqual(ai.call_args.args[1], body)
            self.assertEqual(result["stages"], [{**stage, "note": ""}])
        self.assertEqual(self.unpack(self.client.get(PLAN)), before)

    def test_generate_edit_confirm_and_replay(self):
        generated = self.unpack(self.client.post(PLAN + "/generate-draft"))
        self.assertEqual(generated["mode"], "mock_fallback")
        self.assertIs(generated["needs_human_confirm"], True)
        plan = generated["plan"]
        self.assertEqual({stage["id"] for stage in plan["stages"]}, {"K1", "K2", "K3"})
        view = self.unpack(self.client.get(PLAN))
        self.assertEqual(view["current"]["version"], 1)
        self.assertEqual(view["draft"], plan)
        draft = dict(
            subject=plan["subject"],
            title="调整后的计划",
            stages=plan["stages"],
            adjustment_reason="增加复习",
        )
        draft["stages"][0]["planned_lessons"] = 4
        saved = self.unpack(self.client.put(PLAN + "/draft", json=draft, headers=HOMEROOM))
        self.assertEqual(saved["id"], plan["id"])
        self.assertEqual(saved["created_from"], "ai_draft")
        self.assertEqual(
            self.unpack(self.client.post(PLAN + "/confirm"), 422)["code"], "INVALID_INPUT"
        )
        headers = {**HOMEROOM, "Idempotency-Key": "confirm-plan-02"}
        confirmed = self.unpack(self.client.post(PLAN + "/confirm", headers=headers))
        self.assertEqual(
            (confirmed["version"], confirmed["status"], confirmed["confirmed_by"]),
            (2, "confirmed", "H1"),
        )
        self.assertEqual(confirmed["adjustment_reason"], "增加复习")
        self.assertEqual(confirmed["stages"][0]["planned_lessons"], 4)
        self.assertTrue(confirmed["confirmed_at"])
        self.assertEqual(
            self.unpack(self.client.post(PLAN + "/confirm", headers=headers)), confirmed
        )
        changed = self.client.post(
            PLAN + "/confirm", headers=headers, json={"adjustment_reason": "不同的原因"}
        )
        self.assertEqual(self.unpack(changed, 409)["code"], "KEY_REUSED")
        view = self.unpack(self.client.get(PLAN))
        self.assertIsNone(view["draft"])
        self.assertEqual(view["current"], confirmed)
        self.assertEqual(
            [(item["version"], item["status"]) for item in view["versions"]],
            [(2, "confirmed"), (1, "superseded")],
        )
        timeline = self.unpack(self.client.get(STUDENTS + "/S001/timeline"))
        self.assertEqual(
            sum(event["source_id"] == confirmed["id"] for event in timeline["items"]), 1
        )

    def test_records_survive_new_client(self):
        consultation = self.unpack(self.client.put(CONSULTATION, json=RECORD, headers=CONSULTANT))
        draft = dict(
            title="手动计划", stages=self.unpack(self.client.get(PLAN))["current"]["stages"]
        )
        self.unpack(self.client.put(PLAN + "/draft", json=draft))
        headers = {"Idempotency-Key": "persistent-confirm"}
        confirmed = self.unpack(self.client.post(PLAN + "/confirm", headers=headers))
        self.client.close()
        with TestClient(main.app) as client:
            self.assertEqual(
                self.unpack(client.get(CONSULTATION, headers=CONSULTANT)), consultation
            )
            view = self.unpack(client.get(PLAN, headers=CONSULTANT))
            self.assertEqual(view["current"], confirmed)
            self.assertEqual([item["version"] for item in view["versions"]], [2, 1])
            self.assertEqual(
                self.unpack(client.post(PLAN + "/confirm", headers=headers)), confirmed
            )

    def test_progress_deduplicates_lessons_and_uses_latest_evidence(self):
        plan = {
            "student_id": "S001",
            "stages": [{"id": "stage-1", "planned_lessons": 1, "kp_codes": ["K1", "K2"]}],
        }
        receipts = [
            dict(
                lesson_id="L1",
                student_id="S001",
                revision=1,
                observations=[
                    dict(point_id="K1", teacher_view="independent"),
                    dict(point_id="K2", teacher_view="independent"),
                ],
            )
        ]
        duplicate = dict(receipts[0], revision=2)
        self.assertEqual(
            compute_plan_progress(plan, [duplicate, *receipts])["stages"][0]["status"], "passed"
        )
        self.assertEqual(compute_plan_progress(plan, [duplicate, *receipts])["total_actual"], 1)
        overdue = dict(
            lesson_id="L2",
            student_id="S001",
            revision=3,
            observations=[dict(point_id="K2", independent_check=dict(correct=2, total=5))],
        )
        progress = compute_plan_progress(plan, [overdue, *receipts])
        self.assertEqual(progress["stages"][0]["status"], "behind")
        self.assertEqual(progress["overall_deviation"], 1)
        retest = dict(receipts[0], next_action="K2 待补考")
        self.assertEqual(compute_plan_progress(plan, [retest])["stages"][0]["status"], "behind")


if __name__ == "__main__":
    unittest.main()
