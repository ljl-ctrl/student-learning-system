import json
import unittest

from fastapi.testclient import TestClient

from student_learning_system import main
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories.feedback_store import archive_feedback
from student_learning_system.services import exam_review_service as review
from tests.support.mysql_database import isolated_database

EXAM_ID = "EX-2026-T1-MID"
REASONS = [
    "尚未纳入教学范围",
    "已计划但尚未讲授",
    "学生缺勤导致遗漏",
    "已讲但掌握不足",
    "当时掌握但后续遗忘",
    "基础掌握但综合应用不足",
    "审题或计算过程错误",
    "证据不足暂无法判断",
]


class TestExamReview(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def url(self, student="S001", exam=EXAM_ID):
        return f"/api/v1/students/{student}/exams/{exam}"

    def test_seeded_review_and_evidence(self):
        response = self.client.get(self.url(), params={"subject": "数学"})
        self.assertEqual(200, response.status_code, response.text)
        data = response.json()
        self.assertEqual((74, 100), (data["score"], data["full_score"]))
        self.assertEqual(REASONS, data["available_reasons"])
        items = {item["kp_code"]: item for item in data["questions"]}
        self.assertEqual(
            [REASONS[index] for index in (7, 3, 5, 6)],
            [item["error_reason"] for item in items.values()],
        )
        first = items["K1"]
        self.assertEqual("本人表示听懂，尚无独立检测", first["self_report_only_warning"])
        self.assertTrue(all(item["check_total"] is None for item in first["evidence_chain"]))
        self.assertEqual(
            {"feedback", "teaching_plan"}, {item["source_kind"] for item in first["evidence_chain"]}
        )
        evidence = next(
            item for item in first["evidence_chain"] if item["source_kind"] == "feedback"
        )
        self.assertEqual(
            ("DEMO-KH-1", "我听懂了", "understood"),
            (evidence["source_id"], evidence["quote"], evidence["self_report"]),
        )
        self.assertLess(evidence["occurred_at"][:10], data["exam"]["exam_date"])
        weak = next(
            item for item in items["K2"]["evidence_chain"] if item["check_total"] is not None
        )
        self.assertEqual((0, 2), (weak["check_correct"], weak["check_total"]))
        self.assertEqual("REM-SEED-1", data["remediations"][0]["id"])
        absent = self.client.get(self.url("S003")).json()["questions"][0]
        self.assertEqual(REASONS[2], absent["error_reason"])
        self.assertTrue(
            any(
                e["attendance"] == "absent" and e["source_id"] == "L001" and "请假" in e["note"]
                for e in absent["evidence_chain"]
            )
        )

    def test_feedback_cutoff_and_audience_isolation(self):
        internal = dict(
            knowledge_points=[
                dict(
                    kp_code="K1",
                    kp_name="一次函数",
                    taught_in_class=True,
                    student_self_report="understood",
                    teacher_judgment="weak",
                    check_correct=0,
                    check_total=2,
                    evidence_quote="陈老师原话：第二步还需重新检查。",
                    weakness_note="内部员工评价：仅供教务查看。",
                ),
                dict(
                    kp_code="K2",
                    kp_name="增减性",
                    taught_in_class=False,
                    student_self_report="unexpressed",
                    teacher_judgment="unrated",
                    check_correct=None,
                    check_total=None,
                    evidence_quote="机构没有责任，老师无责，家长全责。",
                    weakness_note="",
                ),
            ],
            classroom_performance="",
            homework_assigned="",
            next_lesson_todo="",
            risk_flags=["内部风险标签"],
        )
        archived = main.Receipt(
            id="FB-F3B",
            lesson_id="L001",
            student_id="S001",
            lesson_version=1,
            raw="演示存档",
            observations=[],
            next_action="",
            internal_evidence=internal,
            revision=1,
            created_at="2026-11-01T10:00:00+08:00",
        )
        archive_feedback(
            main.DATABASE_NAME, "S001", "F3B-example", "sample", archived.model_dump_json()
        )
        original = self.client.get(self.url()).json()
        self.assertNotIn("FB-F3B", json.dumps(original))

        url = self.url(exam="EX-2027-T1-FIN")
        questions = [
            dict(
                q_no=1,
                score=0,
                full_score=5,
                approved_for_parent=True,
                stem="内部风险标签；其他学生：小川；内部员工评价",
            ),
            dict(q_no=9, score=0, full_score=5, observation_note="老师无责"),
        ]
        with domain.connect(main.DATABASE_NAME, write=True) as connection:
            domain.save_exam_paper(
                connection,
                ("EX-2027-T1-FIN", "S001", "数学"),
                None,
                100,
                "manual",
                "旧试卷",
                [
                    review.StoredQuestion(q_no=n, kp_code=k).model_dump()
                    for n, k in [("1", "K1"), ("9", "K2")]
                ],
            )
        response = self.client.put(url + "/questions", json={"questions": questions})
        self.assertEqual(200, response.status_code, response.text)
        data = response.json()
        items = data["questions"]
        archived_in_chain = next(
            e for e in items[0]["evidence_chain"] if e["source_id"] == "FB-F3B"
        )
        self.assertEqual(
            ("present", "2026-11-16", 0, 2),
            (
                archived_in_chain["attendance"],
                archived_in_chain["occurred_at"][:10],
                archived_in_chain["check_correct"],
                archived_in_chain["check_total"],
            ),
        )
        self.assertIsNone(items[0]["self_report_only_warning"])
        self.assertEqual(REASONS[3], items[1]["error_reason"])
        reports = data["reports"]
        self.assertEqual({"quality_review", "parent_analysis", "teacher_adjustment"}, set(reports))
        all_text = json.dumps(reports, ensure_ascii=False)
        self.assertIn("陈老师原话", all_text)
        for phrase in ("机构没有责任", "老师无责", "家长全责"):
            self.assertNotIn(phrase, all_text)
        parent = reports["parent_analysis"]
        self.assertEqual(["1"], [item["q_no"] for item in parent["approved_items"]])
        parent_text = json.dumps(parent, ensure_ascii=False)
        for phrase in (
            "quote",
            "risk_flags",
            "陈老师原话",
            "内部风险标签",
            "内部员工评价",
            "teacher_judgment",
            "小川",
        ):
            self.assertNotIn(phrase, parent_text)

    def test_planned_and_forgetting_rules_require_evidence(self):
        question = review.QuestionInput(q_no="1", score=0, full_score=5)
        plan = review.Evidence(
            occurred_at="2026-09-02T10:00:00+08:00", source_kind="teaching_plan", source_id="plan"
        )
        not_taught = review.Evidence(
            occurred_at="2026-11-02T10:00:00+08:00",
            source_kind="feedback",
            source_id="feedback",
            taught=False,
        )
        self.assertEqual(REASONS[7], review.infer_reason(question, [plan]))
        self.assertEqual(REASONS[1], review.infer_reason(question, [plan, not_taught]))
        earlier = review.Evidence(
            occurred_at="2026-11-02T10:00:00+08:00",
            source_kind="practice",
            source_id="p1",
            taught=True,
            check_correct=3,
            check_total=3,
        )
        later = review.Evidence(
            occurred_at="2026-11-09T10:00:00+08:00",
            source_kind="practice",
            source_id="p2",
            check_correct=0,
            check_total=3,
        )
        self.assertEqual(REASONS[4], review.infer_reason(question, [earlier, later]))

    def test_mock_import_edit_and_approve(self):
        url = self.url("S002")
        self.assertEqual(404, self.client.get(url).status_code)
        response = self.client.post(
            url + "/import", json={"source_name": "sample.pdf", "score": 80}
        )
        self.assertEqual(200, response.status_code, response.text)
        draft = response.json()
        self.assertEqual("mock_fallback", draft["mode"])
        self.assertIn("未接入真实 OCR", draft["message"])
        self.assertTrue(draft["questions"])
        stored = self.client.get(url).json()
        self.assertEqual(
            ("mock_fallback", "sample.pdf", 80),
            (stored["ocr_mode"], stored["source_name"], stored["score"]),
        )
        changes = {
            "score": 83,
            "questions": [
                dict(
                    q_no="3",
                    score=2,
                    full_score=8,
                    error_reason=REASONS[5],
                    approved_for_parent=True,
                ),
                dict(
                    q_no="4",
                    score=0,
                    full_score=6,
                    outside_teaching_scope=True,
                    observation_note="考前约定范围不含勾股定理。",
                ),
            ],
        }
        result = self.client.put(url + "/questions", json=changes)
        self.assertEqual(200, result.status_code, result.text)
        edited = result.json()
        self.assertEqual((83, "manual"), (edited["score"], edited["ocr_mode"]))
        self.assertEqual(
            [REASONS[5], REASONS[0]], [item["error_reason"] for item in edited["questions"]]
        )
        self.assertFalse(edited["parent_report_approved"])
        approved = self.client.post(
            url + "/approve-parent-report", headers={"X-Demo-Role": "homeroom"}
        )
        self.assertEqual(200, approved.status_code, approved.text)
        self.assertTrue(approved.json()["approved"])
        self.assertEqual(approved.json(), self.client.get(url).json()["reports"]["parent_analysis"])
        with domain.connect(main.DATABASE_NAME) as connection:
            paper = domain.exam_paper(connection, (EXAM_ID, "S002", "数学"))
            self.assertEqual("H1", paper["approved_by"])
            self.assertIsNotNone(paper["approved_at"])
        self.assertEqual(
            422,
            self.client.put(
                url + "/questions", json={"full_score": 50, "questions": []}
            ).status_code,
        )
        self.assertTrue(self.client.get(url).json()["parent_report_approved"])
        self.assertFalse(
            self.client.put(url + "/questions", json=changes).json()["parent_report_approved"]
        )

    def test_retest_workflow_and_persistence(self):
        assign_url = self.url() + "/remediations"
        result = self.client.post(assign_url, json={"q_no": 1, "assigned_teacher": "T1"})
        self.assertEqual(201, result.status_code, result.text)
        task = result.json()
        self.assertEqual("pending", task["status"])
        self.assertEqual([3, 7, 14], task["schedule_days"])
        self.assertEqual(
            ["2026-11-19", "2026-11-23", "2026-11-30"],
            [todo["due_on"] for todo in task["retest_todos"]],
        )
        task_url = "/api/v1/remediations/" + task["id"]
        skipped = self.client.patch(task_url, json={"status": "mastered"})
        self.assertEqual(
            (409, "INVALID_REMEDIATION_TRANSITION"), (skipped.status_code, skipped.json()["code"])
        )
        for status, completed in [
            ("re_taught", 0),
            ("retesting_d3", 0),
            ("retesting_d7", 1),
            ("retesting_d14", 2),
            ("mastered", 3),
        ]:
            response = self.client.patch(
                task_url, json={"status": status, "variation_note": "改用新坐标独立解题"}
            )
            self.assertEqual(200, response.status_code, response.text)
            self.assertEqual(status, response.json()["status"])
            self.assertEqual(
                completed, sum(todo["done"] for todo in response.json()["retest_todos"])
            )
        customized = self.client.post(
            assign_url, json={"q_no": 3, "assigned_teacher": "T1", "schedule_days": [1, 5, 9]}
        )
        self.assertEqual(201, customized.status_code, customized.text)
        self.assertEqual("2026-11-25", customized.json()["retest_todos"][-1]["due_on"])
        self.assertEqual(
            422,
            self.client.post(
                assign_url, json={"q_no": 3, "assigned_teacher": "T1", "schedule_days": [1, 1, 9]}
            ).status_code,
        )
        with TestClient(main.app) as rebuilt:
            persisted = rebuilt.get(self.url()).json()["remediations"]
        self.assertEqual(3, len(persisted))
        self.assertEqual(
            response.json(), next(item for item in persisted if item["id"] == task["id"])
        )

    def test_consultant_matches_homeroom(self):
        self.client.headers["X-Demo-Role"] = "consultant"
        url = self.url()
        subject = {"subject": "英语"}
        question = dict(
            q_no="1", score=2, full_score=8, error_reason=REASONS[5], approved_for_parent=True
        )
        for method, path, body, status in [
            ("POST", url + "/import", dict(subject, source_name="sample.pdf"), 200),
            ("PUT", url + "/questions", dict(subject, questions=[question]), 200),
            ("POST", url + "/approve-parent-report", subject, 200),
            ("POST", url + "/remediations", dict(subject, q_no="1", assigned_teacher="H1"), 201),
            ("PATCH", "/api/v1/remediations/REM-SEED-1", {"status": "re_taught"}, 200),
        ]:
            result = self.client.request(method, path, json=body)
            self.assertEqual(status, result.status_code, result.text)
        summary = "/api/v1/students/S001/remediations"
        for role in main.ACTORS:
            items = self.client.get(summary, headers={"X-Demo-Role": role}).json()["items"]
            self.assertEqual(["数学", "英语"], [row["subject"] for row in items])
        for state in ("retesting_d3", "retesting_d7", "retesting_d14", "mastered"):
            result = self.client.patch(
                "/api/v1/remediations/REM-SEED-1",
                json={"status": state, "variation_note": "复测完成"},
            )
            self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(
            ["pending", "mastered"],
            [row["status"] for row in self.client.get(summary).json()["items"]],
        )


if __name__ == "__main__":
    unittest.main()
