import unittest

from fastapi.testclient import TestClient

from student_learning_system import main
from tests.support.mysql_database import isolated_database


class TestStudentListFilters(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def request(self, method, path, body=None, *, role="homeroom", status=200):
        response = self.client.request(
            method, main.API_PREFIX + path, json=body, headers={"X-Demo-Role": role}
        )
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def test_renewal_threshold_and_sort_apply_before_pagination(self):
        first = self.request("GET", "/students?quick_filter=renewal&page_size=3")
        second = self.request("GET", "/students?quick_filter=renewal&page_size=3&page=2")
        self.assertEqual(first["total"], 5)
        self.assertEqual(
            [
                (row["id"], row["lesson_balances"][0]["balance"])
                for row in first["items"] + second["items"]
            ],
            [("S008", 0), ("S007", 3), ("S005", 6), ("S006", 10), ("S001", 12)],
        )
        scoped = self.request(
            "GET", "/students?quick_filter=renewal&grade=初二", role="campus_manager"
        )
        self.assertEqual([row["id"] for row in scoped["items"]], ["S001"])
        active = self.request("GET", "/students?quick_filter=active")
        self.assertTrue(all(row["status"] == "enrolled" for row in active["items"]))
        self.assertEqual(self.request("GET", "/students?q=S004")["total"], 1)

    def test_missing_papers_and_missing_feedback_are_independent(self):
        def missing():
            result = self.request("GET", "/students?quick_filter=missing")
            return {row["id"]: row for row in result["items"]}

        rows = missing()
        self.assertEqual(rows["S001"]["recent_exam"]["paper_statuses"]["数学"], "missing_paper")
        self.assertTrue(rows["S002"]["missing_feedback"])
        self.assertFalse(rows["S002"]["missing_paper"])
        self.assertTrue(rows["S005"]["missing_paper"])
        self.assertFalse(rows["S005"]["missing_feedback"])
        papers = self.request("GET", "/students?todo=paper")
        feedback = self.request("GET", "/students?todo=feedback")
        self.assertEqual(
            {row["id"] for row in papers["items"]},
            {sid for sid, row in rows.items() if row["missing_paper"]},
        )
        self.assertEqual(
            {row["id"] for row in feedback["items"]},
            {sid for sid, row in rows.items() if row["missing_feedback"]},
        )
        for subject in ("数学", "物理"):
            self.request(
                "PUT",
                "/students/S005/exams/EX-2026-T1-MID/subject-record",
                {"status": "not_taken", "subject": subject},
            )
        self.assertNotIn("S005", missing())

    def test_removed_expansion_filter(self):
        self.request("GET", "/students?quick_filter=expansion", status=422)

    def test_subject_owner_and_followup_filters_compose_with_stage_filter(self):
        for student_id, next_date in (
            ("S001", "2026-11-16"),
            ("S002", "2026-11-20"),
            ("S004", "2026-11-15"),
        ):
            self.request(
                "POST",
                f"/students/{student_id}/followups",
                dict(
                    kind="followup",
                    occurred_on="2026-11-15",
                    content="确认下次沟通时间",
                    next_followup_date=next_date,
                ),
            )
        scoped = self.request(
            "GET", "/students?subject=物理&owner=周班主任&page_size=1", role="campus_manager"
        )
        self.assertEqual([row["id"] for row in scoped["items"]], ["S006"])
        self.assertIn("英语", scoped["subject_options"])
        self.assertIn("初一", scoped["grade_options"])
        self.assertIn("周班主任", scoped["owner_options"])
        due_today = self.request("GET", "/students?followup=today")
        self.assertEqual([row["id"] for row in due_today["items"]], ["S001"])
        future = self.request("GET", "/students?followup=scheduled")
        self.assertEqual([row["id"] for row in future["items"]], ["S002"])
        overdue = self.request("GET", "/students?followup=overdue&quick_filter=consulting")
        self.assertEqual([row["id"] for row in overdue["items"]], ["S004"])
        self.assertEqual(self.request("GET", "/students?followup=none&q=S001")["total"], 0)
        enrolled_math = self.request("GET", "/students?quick_filter=enrolled&subject=数学")
        self.assertTrue(all("数学" in row["subjects"] for row in enrolled_math["items"]))
        self.assertTrue(all(row["stage"] == "enrolled" for row in enrolled_math["items"]))
