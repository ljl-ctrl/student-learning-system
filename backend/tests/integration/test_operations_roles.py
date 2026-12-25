"""F5 API regression tests over an isolated MySQL database."""

import codecs
import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from student_learning_system import main
from student_learning_system.models import entities as db
from tests.support.mysql_database import isolated_database
from tests.support.paths import CONTRACT_DIRECTORY


class TestOperationsRoles(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def request(self, method, path, role="owner", status=200, **kwargs):
        response = self.client.request(
            method, main.API_PREFIX + path, headers={"X-Demo-Role": role}, **kwargs
        )
        self.assertEqual(status, response.status_code, response.text)
        return response.json()

    def test_five_roles_and_actions(self):
        roles = {
            "owner": ("O1", "赵总", "全部校区"),
            "campus_manager": ("CM1", "孙校长", "演示校区"),
            "academic_lead": ("AL1", "李教务", "演示校区"),
            "homeroom": ("H1", "周班主任", "演示校区"),
            "consultant": ("C1", "王顾问", "演示校区"),
        }
        actions = {}
        self.assertEqual("homeroom", self.client.get(main.API_PREFIX + "/me").json()["role"])
        for invalid in ("teacher", "bad"):
            self.assertEqual("INVALID_INPUT", self.request("GET", "/me", invalid, 422)["code"])
        for role, expected in roles.items():
            with self.subTest(role=role):
                me = self.request("GET", "/me", role)
                self.assertEqual(expected, (me["id"], me["name"], me["campus"]))
                self.assertEqual(role, me["role"])
                actions[role] = me["actions"]
                if role != "campus_manager":
                    self.request("GET", "/students/S005", role)
        self.assertEqual(actions["homeroom"], actions["consultant"])
        daily = set(actions["homeroom"])
        self.assertTrue(
            {
                "student.read",
                "timeline.read",
                "package.read",
                "consultation.read",
                "consultation.write",
                "plan.read",
                "feedback.create",
                "feedback.parse",
            }
            <= daily
        )
        self.assertEqual(
            set(actions["academic_lead"]),
            daily | {"management.read", "integration.read", "package.write"},
        )
        self.assertEqual(
            set(actions["campus_manager"]),
            set(actions["academic_lead"]) | {"exam.reminder_rules.write"},
        )
        self.assertEqual(set(actions["owner"]), set(actions["campus_manager"]) | {"campus.all"})

    def test_campus_scope_legacy_and_new_routes(self):
        role = "campus_manager"
        for path, field in (("/students", "id"), ("/renewals", "student_id")):
            owner = {item[field] for item in self.request("GET", path)["items"]}
            scoped = {item[field] for item in self.request("GET", path, role)["items"]}
            self.assertLessEqual({"S005", "S007"}, owner)
            self.assertTrue(scoped.isdisjoint({"S005", "S007"}))
        self.assertEqual(0, self.request("GET", "/students?q=S005", role)["total"])
        self.assertEqual("西城分校", self.request("GET", "/students/S005")["campus"])
        for student_id in ("S005", "S007"):
            for suffix in ("", "/timeline", "/plan", "/meetings", "/exams/EX-2026-T1-MID"):
                with self.subTest(student_id=student_id, suffix=suffix):
                    payload = self.request("GET", f"/students/{student_id}{suffix}", role, 403)
                    self.assertEqual("CAMPUS_FORBIDDEN", payload["code"])
        self.assertEqual(
            "CAMPUS_FORBIDDEN", self.request("GET", "/renewals/S007/materials", role, 403)["code"]
        )
        exams = self.request("GET", "/exams", role)
        self.assertFalse(
            {"S005", "S007"}.intersection(row["student_id"] for row in exams["matrix"])
        )

    def test_teaching_execution_deduplicates_feedback_per_student_and_lesson(self):
        def execution():
            return self.request("GET", "/management/overview")["kpis"]["teaching_execution"]

        response = self.client.post(
            main.API_PREFIX + "/lessons/L001/students/S002/feedback",
            headers={"X-Demo-Role": "homeroom", "Idempotency-Key": "execution-feedback"},
            json={"lesson_version": 1, "raw": "上次作业已完成。"},
        )
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual({"completed": 1, "total": 2, "rate": 0.5}, execution())

        def archive(student_id, kind, source_id):
            stamp = "2026-11-16T10:00:00+08:00"
            event = dict(kind=kind, source_id=source_id, lesson_id="L001", occurred_at=stamp)
            with main.domain.connect(self.db, write=True) as connection:
                connection.add(
                    db.StudentEvent(
                        student_id=student_id,
                        source_id=source_id,
                        occurred_at=stamp,
                        event=main.domain.encode(event),
                    )
                )

        archive("S002", "feedback", "duplicate")
        archive("S001", "assessment", "assessment-only")
        self.assertEqual({"completed": 1, "total": 2, "rate": 0.5}, execution())
        archive("S001", "feedback", "another-student")
        self.assertEqual({"completed": 2, "total": 2, "rate": 1.0}, execution())

    def test_overview_scope_and_data_driven_risks(self):
        overview = self.request("GET", "/management/overview")
        self.assertEqual(
            {"演示校区", "西城分校"}, {item["campus"] for item in overview["campus_comparison"]}
        )
        self.assertEqual(
            8,
            sum(
                overview["kpis"][field]
                for field in ("active_count", "pending_assessment_count", "archived_count")
            ),
        )
        self.assertEqual(6, len(overview["kpis"]["remaining_cycle_distribution"]))
        self.assertIsNone(overview["kpis"]["renewal_rate"])
        self.assertEqual(
            "教师评价须结合学生基础与学习周期，不唯分数涨幅排名。",
            overview["teacher_evaluation_notice"],
        )
        self.assertTrue("S003" in {item["student_id"] for item in overview["churn_risks"]})
        self.assertNotIn("承诺", str(overview["service_gaps"] + overview["churn_risks"]))
        self.assertNotIn("unresolved_points", overview)
        self.assertIn("S001", {item["student_id"] for item in overview["cross_subject_hints"]})
        self.assertTrue(overview["service_gaps"])
        self.assertIn("PRM-SEED-2", {item["id"] for item in overview["global_promises"]})
        scoped = self.request("GET", "/management/overview", "campus_manager")
        self.assertEqual(["演示校区"], [item["campus"] for item in scoped["campus_comparison"]])
        for field in ("churn_risks", "service_gaps", "cross_subject_hints", "global_promises"):
            self.assertTrue(all(item["campus"] == "演示校区" for item in scoped[field]))
        self.request("PATCH", "/promises/PRM-SEED-2", "homeroom", json={"status": "done"})
        changed = self.request("GET", "/management/overview", "academic_lead")
        self.assertNotIn("S006", {item["student_id"] for item in changed["churn_risks"]})
        self.assertEqual(
            changed["kpis"]["service_completion"], overview["kpis"]["service_completion"]
        )
        self.assertGreater(
            changed["kpis"]["promise_completion"]["rate"],
            overview["kpis"]["promise_completion"]["rate"],
        )

    def test_removed_routes_and_permissions(self):
        for method, path in [
            ("GET", "/knowledge-points"),
            ("GET", "/catalog/knowledge-points"),
            ("POST", "/catalog/knowledge-points"),
            ("GET", "/students/S001/mastery"),
            ("GET", "/students/S001/mastery/K1/history"),
            ("POST", "/students/S001/ai-qa"),
            ("GET", "/students/S001/parent-readonly"),
            ("GET", "/students/S001/handovers"),
            ("POST", "/students/S001/handover"),
            ("GET", "/students/S001/closure"),
            ("POST", "/students/S001/close"),
            ("POST", "/students/S001/reopen"),
        ]:
            self.request(method, path, status=404)
        for role in main.ACTORS:
            self.assertFalse(
                any(
                    action.startswith(("closure.", "archive.", "handover.", "parent.", "catalog."))
                    for action in self.request("GET", "/me", role)["actions"]
                )
            )

    def test_integration_status_and_role_denials(self):
        status = self.request("GET", "/integrations/status", "academic_lead")
        self.assertEqual("mock_fallback", status["llm_status"]["mode"])
        self.assertEqual(
            {"llm_status", "tiers", "usage_summary", "export", "reconciliation", "ocr", "voice"},
            set(status),
        )
        secrets = {
            "LLM_API_KEY": "llm-test-secret",
            "MYSQL_PASSWORD": "db-test-secret",
            "VOICE_TOKEN": "Voice-Secret",
        }
        with patch.dict(
            os.environ,
            dict(
                secrets,
                LLM_MODEL="model-db-test-secret",
                LLM_BASE_URL="https://login:llm-test-secret@voice-secret.example/v1",
            ),
        ):
            result = self.request("GET", "/integrations/status", "campus_manager")
        self.assertEqual("llm", result["llm_status"]["mode"])
        for secret in secrets.values():
            self.assertNotIn(secret.casefold(), json.dumps(result).casefold())
        for role in ("homeroom", "consultant"):
            for path in ("/management/overview", "/integrations/status"):
                self.assertEqual("FORBIDDEN", self.request("GET", path, role, 403)["code"])

    def test_contract_matches_live_schema_without_bom(self):
        contract = CONTRACT_DIRECTORY / "openapi.json"
        content = contract.read_bytes()
        self.assertFalse(content.startswith(codecs.BOM_UTF8))
        self.assertEqual(main.app.openapi(), json.loads(content.decode("utf-8")))
