"""Cross-check sample documents using the same API as the student profile."""

import unittest

from fastapi.testclient import TestClient

from student_learning_system import main
from student_learning_system.models import entities as db
from student_learning_system.scripts.seed_examples import CASES, seed
from tests.support.mysql_database import isolated_database


class TestExampleCases(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app, headers={"X-Demo-Role": "homeroom"}))

    def test_complete_cases(self):
        self.assertEqual(seed(self.db), 3)
        with main.domain.connect(self.db) as connection:
            self.assertEqual(1, connection.get(db.SeedState, "examples").completed)
        self.assertEqual(seed(self.db), 0)
        with main.domain.connect(self.db) as connection:
            self.assertEqual(1, connection.get(db.SeedState, "examples").completed)
        overview = self.client.get(
            main.API_PREFIX + "/management/overview", headers={"X-Demo-Role": "owner"}
        )
        self.assertEqual(200, overview.status_code, overview.text)
        self.assertEqual(
            {"completed": 12, "total": 14, "rate": 0.8571},
            overview.json()["kpis"]["teaching_execution"],
        )
        for case, totals in zip(CASES, [[68, 84], [78, 80], [87, 72]], strict=True):
            student_id = case["id"]
            url = main.API_PREFIX + "/students/" + student_id

            def read(path):
                response = self.client.get(url + path)
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            profile = read("")
            self.assertIn(case["diagnosis"], profile["initial_summary"])
            self.assertIn(case["after"], profile["habit_changes"])
            self.assertEqual(profile["packages"][0]["balance"], case["balance"])
            snapshot = read("/baseline")
            self.assertEqual(snapshot.pop("snapshot_hash"), main.domain.digest(snapshot))
            self.assertEqual(len(snapshot["reports"]), 4)
            self.assertEqual(len(read("/consultation")["course_recommendations"]), 2)
            self.assertEqual(read("/plan")["progress"]["total_actual"], 4)
            events = read("/timeline")["items"]
            self.assertEqual(sum(item["kind"] == "feedback" for item in events), 4)
            self.assertEqual([row["score"] for row in reversed(profile["exams"])], totals)
            for exam in profile["exams"]:
                paper = read("/exams/" + exam["exam_id"] + "?subject=" + case["subject"])
                self.assertEqual(sum(q["score"] for q in paper["questions"]), exam["score"])
                self.assertEqual(sum(q["full_score"] for q in paper["questions"]), 100)
                self.assertTrue(paper["parent_report_approved"])
                self.assertTrue(paper["reports"])
            history = read("/meetings")
            self.assertEqual(len(history["meetings"]), 2)
            self.assertEqual(len(history["promises"]), 2)
            briefing = history["meetings"][0]["briefing"]
            self.assertEqual(case["takeaway"], briefing["exam_changes"]["conclusion"])
            self.assertIn(case["home"], briefing["suggestions"])
            self.assertEqual(len(briefing["recent_performance"]), 4)
            self.assertEqual(len(briefing["exam_changes"]["scores"]), 2)
            self.assertEqual(len(briefing["communication_history"]), 1)
            new = self.client.post(url + "/meetings/briefing", json={}).json()["meeting"][
                "briefing"
            ]
            self.assertEqual(len(new["recent_performance"]), 4)
            self.assertEqual(len(new["communication_history"]), 2)
            self.assertEqual(new["plan_progress"]["total_actual"], 4)
            for month in ("2026-10", "2026-11"):
                report = read("/monthly-report?persist=false&month=" + month)["report"]
                self.assertEqual(report["attendance"]["present"], 2)
                self.assertTrue(
                    all(
                        item["occurred_on"].startswith(month)
                        for item in report["classroom_records"]
                    )
                )
            renewal = self.client.get(
                main.API_PREFIX + "/renewals/" + student_id + "/materials"
            ).json()
            self.assertIn(case["lessons"][-1][2], renewal["current_weaknesses"]["note"])
            self.assertTrue(renewal["next_stage_plan"]["recommended_lessons"])

    def test_existing_profile_prevents_import(self):
        with main.domain.connect(self.db, write=True) as connection:
            student = main.domain.enroll(connection, {"name": "原有学生"})
        with self.assertRaises(ValueError):
            seed(self.db)
        with main.domain.connect(self.db) as connection:
            self.assertEqual(main.domain.student(connection, student["id"])["name"], "原有学生")
            self.assertEqual(len(main.domain.students(connection)), 9)
