import unittest

from fastapi.testclient import TestClient

from student_learning_system import main
from tests.support.mysql_database import isolated_database

MIDTERM = "EX-2026-T1-MID"
FINAL = "EX-2027-T1-FIN"


class TestCatalogExams(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def request(self, method, path, body=None, *, role="homeroom", status=200):
        response = self.client.request(
            method, main.API_PREFIX + path, json=body, headers={"X-Demo-Role": role}
        )
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def put_rules(self, *rules, role="owner", status=200):
        return self.request(
            "PUT",
            "/exams/reminder-rules",
            {
                "rules": [
                    {"code": code, "offset_days": offset, "enabled": enabled}
                    for code, offset, enabled in rules
                ]
            },
            role=role,
            status=status,
        )

    def test_core_calendar_and_student_collection_reminder(self):
        overview = self.request("GET", "/exams")
        self.assertEqual(overview["today"], "2026-11-16")
        self.assertEqual(
            [(exam["exam_type"], exam["exam_date"], exam["status"]) for exam in overview["exams"]],
            [
                ("midterm_1", "2026-11-12", "completed"),
                ("final_1", "2027-01-18", "upcoming"),
                ("midterm_2", "2027-04-22", "upcoming"),
                ("final_2", "2027-06-28", "upcoming"),
            ],
        )
        self.assertEqual(
            {rule["code"]: rule["offset_days"] for rule in overview["reminder_rules"]},
            {
                "pre_14_progress": -14,
                "pre_7_review": -7,
                "exam_day_create": 0,
                "post_3_collect": 3,
                "post_7_collect": 7,
            },
        )
        (reminder,) = overview["active_reminders"]
        self.assertEqual(
            (reminder["exam_id"], reminder["rule_code"], reminder["due_on"]),
            (MIDTERM, "post_3_collect", "2026-11-15"),
        )
        self.assertEqual(
            reminder["missing_students"],
            [
                dict(student_id="S001", subjects=["数学"]),
                dict(student_id="S005", subjects=["数学", "物理"]),
                dict(student_id="S007", subjects=["数学"]),
            ],
        )
        (student_reminder,) = self.request("GET", "/students/S001/exam-reminders")["items"]
        self.assertEqual(student_reminder["missing_subjects"], ["数学"])
        self.assertEqual(
            {row["subject"]: row["status"] for row in student_reminder["submissions"]},
            {"数学": "missing", "英语": "uploaded"},
        )
        self.assertEqual(self.request("GET", "/students/S002/exam-reminders")["items"], [])

    def test_writes_permissions_persistence_and_pre_exam(self):
        monthly = dict(
            id="EX-MONTHLY",
            title="十一月月考",
            exam_type="monthly",
            exam_date="2026-11-16",
            academic_year="2026-2027",
            region="西城",
            school="示例二中（演示）",
            grade="初二",
            subjects=["物理"],
        )
        patch_date = {"exam_date": "2026-11-23", "region": "示例地区"}
        update = {"status": "analyzed", "score": 0, "full_score": 100, "note": "已完成分析"}
        submission_path = f"/exams/{MIDTERM}/submissions/S001/数学"
        for role in ("homeroom", "consultant", "academic_lead"):
            self.request("POST", "/exams", dict(monthly, id="EX-" + role), role=role, status=201)
            self.request("PATCH", f"/exams/{FINAL}", {"region": "示例地区"}, role=role)
            self.put_rules(("pre_7_review", -7, False), role=role, status=403)
            self.request("PUT", submission_path, update, role=role)
        self.put_rules(("pre_7_review", -7, True), role="campus_manager")
        saved = self.request("PUT", submission_path, update)
        self.assertEqual(saved["score"], 0)
        self.assertEqual(self.request("GET", "/students/S001/exam-reminders")["items"], [])
        self.request("PUT", f"/exams/{MIDTERM}/submissions/S005/英语", update, status=422)
        self.request("PUT", submission_path, dict(update, score=101), status=422)
        self.request("PATCH", f"/exams/{FINAL}", patch_date, role="homeroom")
        (reminder,) = self.request("GET", "/students/S001/exam-reminders")["items"]
        self.assertEqual((reminder["exam_id"], reminder["rule_code"]), (FINAL, "pre_7_review"))
        self.put_rules(("pre_7_review", -7, False), ("unknown_code", -1, False), status=404)
        self.assertEqual(
            self.request("GET", "/students/S001/exam-reminders")["items"][0]["rule_code"],
            "pre_7_review",
        )
        self.put_rules(("pre_7_review", -7, False), ("pre_14_progress", -7, True))
        self.assertEqual(
            self.request("POST", "/exams", monthly, role="homeroom", status=201)["status"],
            "ongoing",
        )
        self.request("POST", "/exams", monthly, role="homeroom", status=409)
        with TestClient(main.app) as reopened:
            response = reopened.get(main.API_PREFIX + "/exams")
            self.assertEqual(response.status_code, 200, response.text)
            overview = response.json()
        exams = {exam["id"]: exam for exam in overview["exams"]}
        self.assertEqual(exams[FINAL]["exam_date"], patch_date["exam_date"])
        self.assertEqual(exams[FINAL]["region"], patch_date["region"])
        self.assertEqual(exams[monthly["id"]]["subjects"], ["物理"])
        self.assertEqual(
            [row["student_id"] for row in overview["matrix"] if row["exam_id"] == monthly["id"]],
            ["S005"],
        )
        self.assertIn(saved, overview["matrix"])
        active = {(entry["exam_id"], entry["rule_code"]) for entry in overview["active_reminders"]}
        self.assertIn((FINAL, "pre_14_progress"), active)
        self.assertNotIn((FINAL, "pre_7_review"), active)
        self.assertIn((monthly["id"], "exam_day_create"), active)


if __name__ == "__main__":
    unittest.main()
