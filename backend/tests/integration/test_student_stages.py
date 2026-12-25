import json
import unittest
from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from student_learning_system import main
from student_learning_system.models import entities as db
from student_learning_system.models.student_stage import STAGES
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from tests.integration.test_diagnostic_phase_a import PAYLOAD
from tests.integration.test_enrollment import DATA, ENROLLMENT, STUDENTS
from tests.support.mysql_database import isolated_database
from tests.support.paper_report import mock_paper_model


class TestStudentStages(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))
        self.today = date.fromisoformat(main.DEMO_DAY)

    def request(self, method, path, body=None, role="homeroom", status=200):
        res = self.client.request(
            method, path, json=body, headers={"X-Demo-Role": role, "Idempotency-Key": uuid4().hex}
        )
        self.assertEqual(status, res.status_code, res.text[:500])
        return res.json()

    def create(self, **fields):
        row = self.request(
            "POST",
            STUDENTS,
            {
                **ENROLLMENT,
                "grade": "初二",
                "school": "示例中学",
                "allow_duplicate": True,
                **fields,
            },
        )
        self.assertEqual(
            ("consulting", "consulting", 0), (row["stage"], row["status"], row["stage_days"])
        )
        return STUDENTS + "/" + row["id"]

    def change(self, path, current, target, role="homeroom", status=200, **options):
        return self.request(
            "POST",
            path + "/stage",
            dict(expected_stage=current, target=target, **options),
            role,
            status,
        )

    def test_archive_free_stage_changes_trial_handoff_and_history(self):
        path = self.create(owner="王顾问")
        self.request("POST", path + "/assessments/archive", {}, status=422)
        self.assertEqual("consulting", self.request("GET", path)["stage"])
        snapshot = self.request("POST", path + "/assessments/archive", DATA)["baseline_snapshot"]
        self.assertEqual("assessed", self.request("GET", path)["stage"])
        self.assertEqual(
            str(self.today + timedelta(days=1)), self.request("GET", path)["next_followup_date"]
        )
        self.change(path, "assessed", "planned", "consultant", 422)
        plan = dict(course_recommendations=["数学 12 次课"], notes="访谈纪要", open_questions=[])
        self.request("PUT", path + "/consultation", plan)
        studying = self.change(path, "assessed", "studying", "consultant")
        self.assertIsNone(studying["next_followup_date"])
        self.assertEqual("studying", self.request("GET", path + "/consultation")["enrollment_status"])
        trial = self.change(path, "studying", "trial", "consultant")
        self.assertEqual(str(self.today + timedelta(days=1)), trial["next_followup_date"])
        self.request(
            "POST",
            path + "/followups",
            dict(kind="trial", occurred_on=main.DEMO_DAY, content="试课"),
        )
        trial_recorded = self.request("GET", path)
        self.assertEqual("trial", trial_recorded["stage"])
        self.assertEqual(str(self.today + timedelta(days=1)), trial_recorded["next_followup_date"])
        self.change(
            path, "trial", "enrolled", "consultant", 403, transfer_to="C1", confirm_baseline=True
        )
        row = self.change(
            path, "trial", "enrolled", "consultant", transfer_to="H1", confirm_baseline=True
        )
        self.assertEqual(
            ("周班主任", "enrolled", None), (row["owner"], row["status"], row["next_followup_date"])
        )
        self.assertTrue(path.endswith(row["id"]))
        self.assertEqual(snapshot, self.request("GET", path + "/baseline"))
        for k, v in plan.items():
            self.assertEqual(v, self.request("GET", path + "/consultation")[k])
        self.assertIn(
            "trial", [e["kind"] for e in self.request("GET", path + "/timeline")["items"]]
        )
        self.change(path, "enrolled", "lost", "consultant", 403)
        self.change(path, "trial", "lost", status=409)
        self.assertEqual("enrolled", self.request("GET", path)["stage"])

    def test_stage_changes_accept_every_current_target_from_any_phase(self):
        path = self.create()
        current = "consulting"
        targets = (
            "completed", "lost", "consulting", "assessed", "trial", "enrolled", "studying", "completed"
        )
        for target in targets:
            result = self.change(
                path,
                current,
                target,
                confirm_baseline=target == "enrolled",
            )
            self.assertEqual(target, result["stage"])
            current = target

    def test_historical_planned_stage_reads_as_studying_and_can_be_changed(self):
        path = self.create()
        student_id = path.rsplit("/", 1)[1]
        with domain.connect(self.database, write=True) as session:
            row = session.scalar(select(db.Student).where(db.Student.id == student_id))
            row.status = "planned"

        detail = self.request("GET", path)
        self.assertEqual("studying", detail["stage"])
        self.assertEqual("studying", detail["status"])
        self.assertEqual(
            1, self.request("GET", STUDENTS + "?quick_filter=studying")["total"]
        )
        self.assertEqual(
            1, self.request("GET", STUDENTS + "?quick_filter=planned")["total"]
        )
        self.assertEqual("completed", self.change(path, "studying", "completed")["stage"])

    def test_paper_any_stage_and_no_regression(self):
        path = self.create(subjects=[])
        exam = "/exams/EX-2026-T1-MID"
        paper = path + exam + "/paper-analysis"
        data = dict(subject="数学", paper_text="求一次函数的解析式。")
        self.assertTrue(self.request("GET", path + "/exam-matrix")["rows"])
        self.assertFalse(self.request("GET", path + "/exam-matrix")["pending_todos"])
        self.request(
            "PUT", path + exam + "/subject-record", dict(subject="数学", status="uploaded")
        )
        self.assertEqual("consulting", self.request("GET", path)["stage"])
        mock_paper_model(self)
        self.request("POST", paper, data)
        self.assertEqual("assessed", self.request("GET", path)["stage"])
        self.change(path, "assessed", "enrolled", status=422)
        row = self.change(path, "assessed", "enrolled", confirm_baseline=True)
        self.request("POST", paper, data)
        self.assertEqual(row["stage_at"], self.request("GET", path)["stage_at"])
        self.assertEqual("enrolled", self.request("GET", path)["stage"])
        self.change(path, "enrolled", "lost")
        self.request("POST", paper, data)
        self.assertEqual("lost", self.request("GET", path)["stage"])
        self.assertEqual(3, len(self.request("GET", path + exam + "/paper-analyses")["items"]))
        self.assertEqual(
            row["id"], self.request("GET", STUDENTS + "?quick_filter=lost")["items"][0]["id"]
        )
        self.change(path, "lost", "consulting")
        self.assertEqual("consulting", self.request("GET", path)["stage"])

    def test_first_diagnosis_remains_locked_across_restart(self):
        path = self.create()
        report = path + "/assessments/diagnostic-report"
        self.request("POST", report, PAYLOAD)
        self.request("POST", report, DATA)
        self.change(path, "assessed", "enrolled", confirm_baseline=True)
        baseline = self.request("GET", path + "/baseline")
        self.assertEqual(PAYLOAD["subject_ability"], baseline["assessment"]["subject_ability"])
        self.request("POST", report, DATA)
        self.assertEqual(baseline, self.request("GET", path + "/baseline"))
        self.assertEqual(1, sum(r["is_baseline"] for r in self.request("GET", report + "s")))
        with TestClient(main.app) as restarted:
            self.assertEqual("enrolled", restarted.get(path).json()["stage"])
            self.assertEqual(baseline, restarted.get(path + "/baseline").json())

    def test_counts_scope_search_followup_and_direct_signing(self):
        path = self.create(owner="周班主任")
        due = str(self.today + timedelta(days=10))
        self.request("PATCH", path, dict(next_followup_date=due))
        self.assertEqual(due, self.change(path, "consulting", "trial")["next_followup_date"])
        self.request("PATCH", path, dict(next_followup_date=str(self.today - timedelta(days=3))))
        with domain.connect(self.database, write=True) as session:
            domain.update_student_profile(
                session, path.split("/")[-1], dict(stage_at=str(self.today - timedelta(days=7)))
            )
        for q in ["小兰", "示例中学", "周班主任", "初二"]:
            result = self.request("GET", f"{STUDENTS}?q={q}&grade=初二&quick_filter=trial")
            self.assertEqual(1, result["total"])
            self.assertEqual(
                (7, 3), (result["items"][0]["stage_days"], result["items"][0]["overdue_days"])
            )
        for role in main.ACTORS:
            counts = self.request("GET", STUDENTS + "?page_size=1", role=role)["stage_counts"]
            self.assertEqual(counts["all"], sum(counts[k] for k in STAGES))
            for stage in STAGES:
                subset = self.request("GET", STUDENTS + "?quick_filter=" + stage, role=role)
                self.assertEqual(counts[stage], subset["total"])
                self.assertTrue(all(r["stage"] == stage for r in subset["items"]))
                if role == "campus_manager":
                    self.assertTrue(all(r["campus"] == main.DEMO_CAMPUS for r in subset["items"]))
        path = self.create(campus="西城分校")
        self.change(path, "consulting", "lost", "campus_manager", 403)
        self.change(
            path, "consulting", "enrolled", "owner", 403, transfer_to="H1", confirm_baseline=True
        )
        self.assertEqual(
            "enrolled",
            self.change(path, "consulting", "enrolled", "owner", confirm_baseline=True)["stage"],
        )
        self.assertTrue(self.request("GET", path)["has_baseline"])

    def test_legacy_migration(self):
        engine = get_engine(self.database)
        with domain.connect(self.database, write=True) as session:
            session.delete(session.get(db.SchemaRevision, schema.REVISION))
            for sid, stage in [("S004", "analyzed"), ("S001", "renewing")]:
                row = session.scalar(select(db.Student).where(db.Student.id == sid))
                row.status = "pending_assessment" if sid == "S004" else "active"
                row.profile = domain.encode(
                    dict(
                        json.loads(row.profile),
                        stage=stage,
                        stageAt="2026-10-01",
                        next="2026-10-02",
                    )
                )
        schema.migrate_schema(engine)
        self.assertEqual("assessed", self.request("GET", STUDENTS + "/S004")["stage"])
        self.assertEqual("enrolled", self.request("GET", STUDENTS + "/S001")["stage"])
        self.assertFalse(schema.migrate_schema(engine))
