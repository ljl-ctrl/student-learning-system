import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from student_learning_system import main
from student_learning_system.integrations import llm_client
from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from tests.support.mysql_database import isolated_database
from tests.support.paper_report import mock_paper_model

STUDENTS = "/api/v1/students"
STUDENT = STUDENTS + "/S001"
EXAM_ID = "EX-2026-T1-MID"
EXAM = STUDENT + "/exams/" + EXAM_ID
PAPER = EXAM + "/paper-analysis"
PAPERS = EXAM + "/paper-analyses"
RECORD = EXAM + "/subject-record"
MATRIX = STUDENT + "/exam-matrix"


class TestProfilePhaseB(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def put(self, path, body):
        response = self.client.put(path, json=body)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()

    def post(self, path, body, **kwargs):
        response = self.client.post(path, json=body, **kwargs)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()

    def test_feedback_fallback_report_evidence_scope_and_read_only_history(self):
        raw = "  本课讲解一次函数；学生表示听懂，能独立完成例题。作业：复习例题。  "
        body = {"subject": "数学", "occurred_at": "2026-11-09T09:00:00+08:00", "raw_summary": raw}
        with domain.connect(self.database) as connection:
            before = domain.student_packages(connection, "S001")
        event = self.post(
            STUDENT + "/feedback", body, headers={"Idempotency-Key": "paste-lesson-001"}
        )
        with patch.object(llm_client, "generate_json") as rerun:
            self.assertEqual(
                event,
                self.post(
                    STUDENT + "/feedback", body, headers={"Idempotency-Key": "paste-lesson-001"}
                ),
            )
            rerun.assert_not_called()
        self.assertEqual(raw, event["raw_note"])
        self.assertEqual("mock_fallback", event["ai_analysis"]["mode"])
        self.assertIn("一次函数", event["ai_analysis"]["covered_topics_summary"])
        self.assertIn("作业", event["ai_analysis"]["homework_note"])
        self.post(
            STUDENT + "/feedback",
            {"subject": "数学", "lesson_date": "2026-11-13", "raw": "考后讲解一次函数"},
        )
        mock_paper_model(self, 100)
        report = self.post(
            PAPER,
            {
                "subject": "数学",
                "score": 68,
                "full_score": 100,
                "wrong_notes": "一次函数失分",
                "source_name": "数学.pdf",
            },
        )
        self.assertEqual("llm", report["mode"])
        self.assertEqual("", report["report_markdown"])
        self.assertEqual(68, report["archived_data"]["got_score"])
        self.assertEqual(32, report["lost_score"])
        self.assertEqual([], report["evidence_refs"])
        self.assertTrue(report["preview_images"])
        self.assertNotIn(event["source_id"], report["historical_comparison"]["markdown"])
        with patch.object(llm_client, "generate_text") as generate:
            items = self.client.get(PAPERS, params={"subject": "数学"}).json()["items"]
            self.assertEqual([report], items)
            self.assertEqual(
                [], self.client.get(PAPERS, params={"subject": "英语"}).json()["items"]
            )
            generate.assert_not_called()
        timeline = self.client.get(STUDENT + "/timeline").json()["items"]
        self.assertIn(event, timeline)
        summary = next(item for item in timeline if item["source_id"] == report["id"])
        self.assertEqual("paper_analysis", summary["kind"])
        self.assertNotIn("archive_meta", summary["text"])
        with domain.connect(self.database) as connection:
            self.assertEqual(before, domain.student_packages(connection, "S001"))
            submission = next(
                row
                for row in domain.submissions(connection, "S001")
                if row["exam_id"] == EXAM_ID and row["subject"] == "数学"
            )
            self.assertEqual(
                ("analyzed", 68, 100),
                (submission["status"], submission["score"], submission["full_score"]),
            )

    def test_fixed_month_and_automatic_dismissal(self):
        exam_id = "NOVEMBER-TRIGGER"
        response = self.client.post(
            "/api/v1/exams",
            json={
                "id": exam_id,
                "exam_date": "2026-12-10",
                "title": "期中",
                "exam_type": "midterm_1",
                "academic_year": "2026-2027",
                "grade": "初二",
                "subjects": ["数学", "英语"],
            },
        )
        self.assertEqual(201, response.status_code, response.text)
        path = STUDENT + "/exams/" + exam_id
        record = path + "/subject-record"
        with patch.object(main, "DEMO_DAY", "2026-11-01"):
            self.assertEqual(
                self.client.get("/api/v1/me").json()["today"],
                self.client.get(MATRIX).json()["today"],
            )

            def matrix():
                response = self.client.get(MATRIX)
                self.assertEqual(200, response.status_code, response.text)
                return response.json()

            initial = matrix()
            self.assertEqual(
                {1, 4, 6, 11}, {row["trigger_month"] for row in initial["rows"] if row["is_core"]}
            )
            pending = next(item for item in initial["pending_todos"] if item["exam_id"] == exam_id)
            self.assertIn("数学", pending["missing_subjects"])
            self.assertEqual(
                "not_taken", self.put(record, {"subject": "数学", "status": "not_taken"})["status"]
            )
            self.assertTrue(
                all(
                    "数学" not in item["missing_subjects"]
                    for item in matrix()["pending_todos"]
                    if item["exam_id"] == exam_id
                )
            )
            self.put(
                record,
                {"subject": "数学", "status": "missing_paper", "score": 71, "full_score": 100},
            )
            mock_paper_model(self, 100)
            report = self.post(
                path + "/paper-analysis", {"subject": "数学", "paper_text": "求一次函数表达式。"}
            )
            result = matrix()
            cell = next(row for row in result["rows"] if row["exam_id"] == exam_id)["cells"]["数学"]
            self.assertEqual(
                ("analyzed", 71, 1, report["id"]),
                (cell["status"], cell["score"], cell["analysis_count"], cell["latest_analysis_id"]),
            )
            self.assertTrue(
                all(
                    "数学" not in item["missing_subjects"]
                    for item in result["pending_todos"]
                    if item["exam_id"] == exam_id
                )
            )
            self.assertEqual(200, self.client.get("/api/v1/exams").status_code)
            self.assertEqual(200, self.client.get(STUDENT + "/exam-reminders").status_code)

    def test_campus_scope_blocks_reads_writes_and_llm(self):
        self.assertEqual(
            200,
            self.client.patch(
                STUDENT, json={"campus": "外校区"}, headers={"X-Demo-Role": "owner"}
            ).status_code,
        )
        headers = {"X-Demo-Role": "campus_manager"}
        with (
            patch.object(llm_client, "generate_text") as report,
            patch.object(llm_client, "generate_json") as feedback,
        ):
            for method, path, body in [
                ("GET", MATRIX, None),
                ("GET", PAPERS, None),
                ("POST", PAPER, {"subject": "数学"}),
                ("PUT", RECORD, {"subject": "数学", "status": "not_taken"}),
                (
                    "POST",
                    STUDENT + "/feedback",
                    {"subject": "数学", "lesson_date": "2026-11-01", "raw": "复习"},
                ),
            ]:
                self.assertEqual(
                    403, self.client.request(method, path, headers=headers, json=body).status_code
                )
            report.assert_not_called()
            feedback.assert_not_called()

    def test_0003_upgrade_preserves_old_revisions_and_expands_checks(self):
        engine = get_engine(self.database)
        with Session(engine) as session, session.begin():
            session.delete(session.get(db.SchemaRevision, schema.REVISION))
        db.PaperAnalysisReport.__table__.drop(engine)
        schema._ddl(
            engine,
            "ALTER TABLE exam_submissions DROP CHECK phase_b_submission_status, ADD CHECK (status IN ('missing', 'uploaded', 'analyzed', 'communicated'))",
        )
        old_tables = set(inspect(engine).get_table_names())
        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        self.assertEqual(
            old_tables | {"paper_analysis_reports"}, set(inspect(engine).get_table_names())
        )
        with Session(engine) as session:
            self.assertCountEqual(
                schema.REVISIONS, session.scalars(select(db.SchemaRevision.revision)).all()
            )
        self.assertEqual(
            "not_taken", self.put(RECORD, {"subject": "数学", "status": "not_taken"})["status"]
        )
