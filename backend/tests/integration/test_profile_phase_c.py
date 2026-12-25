import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from student_learning_system import main
from student_learning_system.integrations import llm_client
from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from student_learning_system.services.profile_phase_c_service import SECTIONS
from tests.support.mysql_database import isolated_database

STUDENT = "/api/v1/students/S001"
RENEWAL = "/api/v1/renewals/S001"
SUMMARY = STUDENT + "/ai-summary"
RECORD = dict(record_date="2026-11-16", stage="沟通中", note="家长希望调整频次", outcome="待复核")


class TestProfilePhaseC(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def request(self, method, path, role="homeroom", status=200, **kwargs):
        response = self.client.request(method, path, headers={"X-Demo-Role": role}, **kwargs)
        self.assertEqual(status, response.status_code, response.text)
        return response.json()

    def test_manual_summary_with_backfilled_record_and_regeneration(self):
        with patch.object(
            llm_client, "generate_text", return_value=(json.dumps({
                "headline": "数学基础较稳。", "stage_tag": "初三",
                "strengths": [], "weak_points": [], "teaching_advice": "按当前学习记录安排练习。"
            }, ensure_ascii=False), "llm")
        ) as generate:
            missing = self.request("GET", SUMMARY)
            self.assertFalse(missing["exists"])
            self.assertFalse(missing["is_stale"])
            generate.assert_not_called()
            first = self.request("POST", SUMMARY)
            generate.assert_called_once()
            self.assertEqual("数学基础较稳。", first["summary"]["headline"])
            self.assertEqual(first, self.request("GET", SUMMARY))
            self.request(
                "POST",
                STUDENT + "/followups",
                json={
                    "kind": "followup",
                    "occurred_on": "2026-01-01",
                    "content": "补记一次沟通",
                },
            )
            stale = self.request("GET", SUMMARY)
            self.assertEqual(first["source_record_count"], stale["source_record_count"])
            self.assertEqual(first["current_record_count"] + 1, stale["current_record_count"])
            self.assertEqual(1, stale["new_records_since_generated"])
            self.assertTrue(stale["is_stale"])
            generate.assert_called_once()
            generate.return_value = (None, "mock_fallback")
            refreshed = self.request("POST", SUMMARY, "consultant")
            self.assertIn("补记一次沟通", generate.call_args.args[1])
            self.assertEqual("C1", refreshed["generated_by"])
            self.assertEqual("mock_fallback", refreshed["mode"])
            self.assertEqual(0, refreshed["new_records_since_generated"])
            self.assertFalse(refreshed["is_stale"])
            self.assertEqual(refreshed, self.request("GET", SUMMARY))
            self.assertEqual(2, generate.call_count)
        with domain.connect(self.database) as session:
            self.assertEqual(
                1, session.scalar(select(func.count()).select_from(db.StudentAISummary))
            )

    def test_score_overview_is_read_only(self):
        self.request(
            "PUT",
            STUDENT + "/assessments/draft",
            json={
                "subject_ability": {
                    "subjects": [
                        {
                            "subject": "数学",
                            "recent_score": 60,
                            "max_score": 100,
                            "target_score": 80,
                        },
                    ]
                }
            },
        )
        self.request(
            "PUT",
            STUDENT + "/exams/EX-2026-T1-MID/subject-record",
            json={
                "subject": "数学",
                "status": "missing_paper",
                "score": 88,
                "full_score": 120,
            },
        )
        with (
            patch.object(llm_client, "generate_text") as text,
            patch.object(llm_client, "generate_json") as structured,
        ):
            overview = self.request("GET", STUDENT + "/score-overview")
            text.assert_not_called()
            structured.assert_not_called()
        score = next(item for item in overview["items"] if item["subject"] == "数学")
        self.assertEqual(
            (60, 100, 88, 120, 80, 100),
            tuple(
                score[key]
                for key in (
                    "baseline_score",
                    "baseline_full_score",
                    "latest_score",
                    "latest_full_score",
                    "target_score",
                    "target_full_score",
                )
            ),
        )
        self.assertTrue(score["latest_exam_title"])
        self.assertTrue(score["latest_exam_date"])
        self.assertTrue(overview["comparability_note"])

    def test_report_history_and_followups_for_all_roles_without_package_writes(self):
        with domain.connect(self.database) as session:
            original_packages = domain.student_packages(session, "S001")
        contents = json.dumps(
            {key: f"已记录：{title}" for key, title in reversed(SECTIONS)}, ensure_ascii=False
        )
        generated = []
        records = []
        with patch.object(llm_client, "generate_text", return_value=(contents, "llm")) as llm:
            for role in main.ACTORS:
                report = self.request("POST", RENEWAL + "/report", role)
                self.assertEqual(
                    list(SECTIONS), [(row["key"], row["title"]) for row in report["sections"]]
                )
                self.assertEqual("llm", report["mode"])
                self.assertEqual(1, report["report_markdown"].count("# 续课分析报告"))
                self.assertTrue(report["needs_human_confirm"])
                self.assertEqual(main.ACTORS[role], report["created_by"])
                generated.append(report)
                records.append(self.request("POST", RENEWAL + "/records", role, json=RECORD))
                self.assertEqual(generated[::-1], self.request("GET", RENEWAL + "/reports", role))
                self.assertEqual(records[::-1], self.request("GET", RENEWAL + "/records", role))
            self.assertEqual(len(main.ACTORS), llm.call_count)
        with domain.connect(self.database) as session:
            self.assertEqual(original_packages, domain.student_packages(session, "S001"))
            self.assertEqual(
                len(main.ACTORS), session.scalar(select(func.count()).select_from(db.RenewalReport))
            )
        self.assertEqual([], self.request("GET", RENEWAL.replace("S001", "S005") + "/reports"))

    def test_campus_scope_checks_before_generation(self):
        with patch.object(llm_client, "generate_text") as llm:
            for method, path in (
                ("GET", SUMMARY),
                ("POST", SUMMARY),
                ("GET", STUDENT + "/score-overview"),
                ("POST", RENEWAL + "/report"),
                ("GET", RENEWAL + "/reports"),
                ("GET", RENEWAL + "/records"),
                ("POST", RENEWAL + "/records"),
            ):
                data = {"json": RECORD} if method == "POST" and path.endswith("/records") else {}
                self.request(method, path.replace("S001", "S005"), "campus_manager", 403, **data)
            llm.assert_not_called()

    def test_package_sync_metadata_is_nullable_and_management_only(self):
        metadata = dict(
            external_system="erp", external_id="course-1", last_synced_at="2026-11-16T01:00:00Z"
        )
        package = self.request(
            "POST",
            STUDENT + "/packages",
            "academic_lead",
            json={
                "subjects": ["数学"],
                "remaining_lessons": 5,
                **metadata,
            },
        )
        path = "/api/v1/packages/" + package["id"]
        listed = next(
            row
            for row in self.request("GET", "/api/v1/renewals")["items"]
            if row["id"] == package["id"]
        )
        for key, value in metadata.items():
            self.assertEqual(value, package[key])
            self.assertEqual(value, listed[key])
        for role in ("consultant", "homeroom"):
            self.request("PATCH", path, role, 403, json={"external_id": "rejected"})
        updated = self.request("PATCH", path, "campus_manager", json={"external_id": None})
        self.assertIsNone(updated["external_id"])
        self.assertEqual(5, updated["balance"])

    def test_upgrade_from_phase_b_is_idempotent_and_preserves_rows(self):
        engine = get_engine(self.database)
        with Session(engine) as session, session.begin():
            session.delete(session.get(db.SchemaRevision, schema.REVISION))
        for model in (db.StudentAISummary, db.RenewalReport, db.RenewalRecord):
            model.__table__.drop(engine)
        schema._ddl(
            engine,
            "ALTER TABLE student_packages DROP COLUMN external_system, "
            "DROP COLUMN external_id, DROP COLUMN last_synced_at",
        )
        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        self.assertTrue(
            {"student_ai_summaries", "renewal_reports", "renewal_records"}
            <= set(inspect(engine).get_table_names())
        )
        with Session(engine) as session:
            self.assertEqual(
                list(schema.REVISIONS),
                list(
                    session.scalars(
                        select(db.SchemaRevision.revision).order_by(db.SchemaRevision.revision)
                    )
                ),
            )
            packs = domain.student_packages(session, "S001")
            self.assertTrue(packs)
            self.assertTrue(all(package["external_id"] is None for package in packs))
