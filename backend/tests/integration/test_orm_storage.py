"""Real MySQL concurrency, pool lifecycle and schema-migration regression tests."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.automap import automap_base
from sqlalchemy.orm import Session

from student_learning_system import main
from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as store
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from student_learning_system.repositories.orm_helpers import as_dict
from tests.integration.test_enrollment import ENROLLMENT
from tests.integration.test_meetings_renewals import TRANSCRIPT
from tests.support.mysql_database import isolated_database


class TestOrmStorage(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def test_package_upgrade_from_0001_resumes_after_commit(self):
        engine = get_engine(self.database)
        with Session(engine) as session, session.begin():
            before = store.student_packages(session)
            self.assertTrue(before)
            for revision in schema.REVISIONS[1:]:
                session.delete(session.get(db.SchemaRevision, revision))
        schema._ddl(
            engine,
            "ALTER TABLE student_packages DROP COLUMN total_lessons, DROP COLUMN used_lessons, DROP COLUMN expires_on",
        )
        with self.assertRaisesRegex(RuntimeError, "migrate-learning-database"):
            schema.initialize_schema(engine)
        original = schema._ddl

        def interrupt(engine, statement):
            original(engine, statement)
            raise RuntimeError("interrupted")

        with (
            patch.object(schema, "_ddl", side_effect=interrupt),
            self.assertRaisesRegex(RuntimeError, "interrupted"),
        ):
            schema.migrate_schema(engine)
        self.assertFalse(schema.is_current(engine))
        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        with Session(engine) as session:
            self.assertIsNotNone(session.get(db.SchemaRevision, "0002_profile_packages"))
            self.assertCountEqual(before, store.student_packages(session))

    def parallel(self, action, count=2):
        barrier = Barrier(count)

        def run(index):
            barrier.wait(timeout=10)
            return action(index)

        with ThreadPoolExecutor(count) as pool:
            return list(pool.map(run, range(count)))

    def test_pool_reuses_connection_and_rolls_back_before_checkin(self):
        engine = get_engine(self.database)
        with store.connect(self.database) as session:
            original = session.scalar(select(func.connection_id()))
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with store.connect(self.database, write=True) as session:
                self.assertEqual(original, session.scalar(select(func.connection_id())))
                store.put_habits(session, "S001", {"rollback": True}, store.now())
                session.flush()
                raise RuntimeError("abort")
        with store.connect(self.database) as session:
            self.assertEqual(original, session.scalar(select(func.connection_id())))
            self.assertNotIn("rollback", store.habits(session, "S001"))
        self.assertEqual(0, engine.pool.checkedout())

    def test_read_scope_cannot_flush_changes(self):
        with self.assertRaisesRegex(RuntimeError, "read scope"):
            with store.connect(self.database) as session:
                row = session.scalar(select(db.Student).where(db.Student.id == "S001"))
                row.status = "archived"
                session.flush()
        with store.connect(self.database) as session:
            self.assertEqual("enrolled", store.student(session, "S001")["status"])

    def test_different_students_can_write_while_a_row_is_locked(self):
        def update_other():
            with store.connect(self.database, write=True) as session:
                store.put_habits(session, "S002", {"independent": True}, store.now())

        with ThreadPoolExecutor(1) as pool:
            with store.connect(self.database, write=True) as session:
                store.student(session, "S001")
                pool.submit(update_other).result(timeout=5)
        with store.connect(self.database) as session:
            self.assertTrue(store.habits(session, "S002")["independent"])

    def test_concurrent_idempotency_claims_create_exactly_one_student(self):
        def request(index):
            return self.client.post(
                "/api/v1/students",
                json=ENROLLMENT,
                headers={
                    "X-Demo-Role": "homeroom",
                    "Idempotency-Key": "orm-same-request",
                },
            )

        responses = self.parallel(request, 6)
        self.assertEqual([200] * 6, [response.status_code for response in responses])
        self.assertEqual(1, len({response.json()["id"] for response in responses}))
        with store.connect(self.database) as session:
            self.assertEqual(9, session.scalar(select(func.count()).select_from(db.Student)))
            self.assertEqual(1, session.scalar(select(func.count()).select_from(db.IdempotencyKey)))

    def test_concurrent_same_phone_checks_and_explicit_duplicate_override(self):
        def request(index):
            phone = "+86 000-0000-0001" if index else ENROLLMENT["guardian_phone"]
            return self.client.post(
                "/api/v1/students",
                json=dict(ENROLLMENT, guardian_phone=phone),
                headers={"X-Demo-Role": "homeroom", "Idempotency-Key": f"orm-phone-{index}"},
            )

        responses = self.parallel(request)
        self.assertEqual([200, 409], sorted(response.status_code for response in responses))
        failed = next(response for response in responses if response.status_code == 409)
        self.assertEqual("DUPLICATE_STUDENT", failed.json()["code"])
        result = self.client.post(
            "/api/v1/students",
            json=dict(ENROLLMENT, allow_duplicate=True),
            headers={"X-Demo-Role": "homeroom", "Idempotency-Key": "orm-phone-override"},
        )
        self.assertEqual(200, result.status_code, result.text)

    def test_concurrent_draft_merge_preserves_both_patches(self):
        def request(index):
            return self.client.put(
                "/api/v1/students/S004/assessments/draft",
                json={"parent_goals": {f"goal{index}": str(index)}},
                headers={"X-Demo-Role": "homeroom"},
            )

        responses = self.parallel(request)
        self.assertEqual([200, 200], [response.status_code for response in responses])
        with store.connect(self.database) as session:
            goals = store.assessment(session, "S004", "draft")["parent_goals"]
        self.assertEqual("0", goals["goal0"])
        self.assertEqual("1", goals["goal1"])

    def test_concurrent_confirm_keeps_one_current_plan(self):
        with store.connect(self.database, write=True) as session:
            previous = store.plans(session, "S001")[0]
            draft = store.put_plan_draft(session, "S001", previous, "T1")

        def request(index):
            return self.client.post(
                "/api/v1/students/S001/plan/confirm",
                json={},
                headers={"X-Demo-Role": "homeroom", "Idempotency-Key": f"orm-confirm-{index}"},
            )

        responses = self.parallel(request)
        self.assertEqual([200, 409], sorted(response.status_code for response in responses))
        with store.connect(self.database) as session:
            plans = store.plans(session, "S001")
            self.assertEqual(["confirmed", "superseded"], [plan["status"] for plan in plans])
            self.assertEqual(draft["version"], plans[0]["version"])

    def test_database_rejects_a_second_current_plan(self):
        with store.connect(self.database) as session:
            fields = as_dict(session.get(db.LearningPlan, "PLAN-S001-V1"))
        fields.update(id="invalid-second-current", version=2)
        with self.assertRaises(IntegrityError):
            with store.connect(self.database, write=True) as session:
                session.add(db.LearningPlan(**fields))

    def test_concurrent_monthly_snapshots_keep_the_first_committed_result(self):
        def create(index):
            with store.connect(self.database, write=True) as session:
                return store.put_monthly_report(
                    session, "S001", "2026-12", {"generated_by": index}, "mock_fallback"
                )

        responses = self.parallel(create, 5)
        self.assertTrue(all(result == responses[0] for result in responses))
        with store.connect(self.database) as session:
            self.assertEqual(responses[0], store.monthly_report(session, "S001", "2026-12"))

    def test_failed_claim_does_not_consume_the_idempotency_key(self):
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with store.connect(self.database, write=True) as session:
                self.assertIsNone(store.replay(session, "failed-claim", "request"))
                store.enroll(session, ENROLLMENT)
                raise RuntimeError("abort")
        with store.connect(self.database, write=True) as session:
            self.assertIsNone(store.replay(session, "failed-claim", "retry"))
            store.remember(session, "failed-claim", "retry", {"done": True})
        with store.connect(self.database) as session:
            self.assertEqual({"done": True}, store.replay(session, "failed-claim", "retry"))
            self.assertEqual(8, session.scalar(select(func.count()).select_from(db.Student)))

    def test_concurrent_meeting_notes_create_commitments_only_once(self):
        result = self.client.post("/api/v1/students/S001/meetings/briefing")
        self.assertEqual(200, result.status_code, result.text)
        meeting_id = result.json()["meeting"]["id"]

        def request(index):
            return self.client.post(
                "/api/v1/students/S001/meetings/notes",
                json={"meeting_id": meeting_id, "transcript": TRANSCRIPT},
                headers={"Idempotency-Key": f"orm-notes-{index}"},
            )

        responses = self.parallel(request)
        self.assertEqual([200, 409], sorted(response.status_code for response in responses))
        with store.connect(self.database) as session:
            count = session.scalar(
                select(func.count())
                .select_from(db.Promise)
                .where(db.Promise.meeting_id == meeting_id)
            )
        self.assertEqual(1, count)

    def test_concurrent_remediation_assignment_keeps_one_active_task(self):
        def request(index):
            return self.client.post(
                "/api/v1/students/S001/exams/EX-2026-T1-MID/remediations",
                json={"q_no": "1", "assigned_teacher": "T1"},
                headers={"Idempotency-Key": f"orm-remediation-{index}"},
            )

        responses = self.parallel(request)
        self.assertEqual([201, 409], sorted(response.status_code for response in responses))
        conflict = next(response for response in responses if response.status_code == 409)
        self.assertEqual("DUPLICATE_REMEDIATION", conflict.json()["code"])

    def test_auto_increment_advances_after_rollback_without_reusing_ids(self):
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with store.connect(self.database, write=True) as session:
                abandoned = store.enroll(session, ENROLLMENT)["id"]
                raise RuntimeError("abort")
        with store.connect(self.database, write=True) as session:
            committed = store.enroll(session, ENROLLMENT)["id"]
        self.assertGreater(int(committed[1:]), int(abandoned[1:]))


class TestLegacyMigration(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database(initialize=False))
        self.engine = get_engine(self.database)
        fixture = Path(__file__).parents[1] / "fixtures" / "legacy_schema.sql"
        with self.engine.begin() as connection:
            for statement in fixture.read_text(encoding="utf8").split(";"):
                if statement.strip():
                    connection.exec_driver_sql(statement)
        legacy = automap_base()
        legacy.prepare(autoload_with=self.engine)
        self.snapshot = '{"历史基线": "保留原始文本和空格"}'
        with Session(self.engine) as session, session.begin():
            for student_id in ("S120", "LEGACY-X"):
                profile = dict(ENROLLMENT, id=student_id, created_at="2026-01-01T00:00:00+08:00")
                session.add(
                    legacy.classes.students(
                        id=student_id, profile=store.encode(profile), status="active"
                    )
                )
            session.flush()
            session.add(
                legacy.classes.baseline_snapshots(student_id="S120", snapshot=self.snapshot)
            )
            session.add(
                legacy.classes.idempotency_keys(
                    key="legacy-request", digest="original", response='{"preserved":true}'
                )
            )
            session.add(
                legacy.classes.learning_plans(
                    id="legacy-plan",
                    student_id="S120",
                    version=3,
                    subject="数学",
                    title="旧计划",
                    status="confirmed",
                    stages_json="[]",
                    created_from="manual",
                    adjustment_reason="",
                    created_by="T1",
                    created_at="2026-01-01",
                    confirmed_at="2026-01-02",
                    confirmed_by="T1",
                )
            )
        legacy.registry.dispose()

    def assert_migrated(self):
        self.assertTrue(schema.is_current(self.engine))
        with store.connect(self.database, write=True) as session:
            self.assertEqual(self.snapshot, session.get(db.BaselineSnapshot, "S120").snapshot)
            self.assertEqual(
                {"preserved": True}, store.replay(session, "legacy-request", "original")
            )
            self.assertEqual(3, store.plans(session, "S120")[0]["version"])
            self.assertEqual(2, len(store.duplicates(session, phone=ENROLLMENT["guardian_phone"])))
            self.assertEqual("S122", store.enroll(session, ENROLLMENT)["id"])
        self.assertEqual(
            ["student_number"],
            inspect(self.engine).get_pk_constraint("students")["constrained_columns"],
        )
        with self.assertRaisesRegex(DBAPIError, "baseline is immutable"):
            with store.connect(self.database, write=True) as session:
                session.get(db.BaselineSnapshot, "S120").snapshot = "{}"
        self.assertFalse(schema.migrate_schema(self.engine))
        store.initialize(self.database)
        with store.connect(self.database) as session:
            self.assertEqual(
                3, len(store.students(session))
            )  # No demo data added to an existing DB.

    def test_migration_preserves_ids_snapshots_and_advances_auto_increment(self):
        with self.assertRaisesRegex(RuntimeError, "migrate-learning-database"):
            schema.initialize_schema(self.engine)
        self.assertTrue(schema.migrate_schema(self.engine))
        self.assert_migrated()

    def test_migration_resumes_after_ddl_was_committed(self):
        original = schema._ddl

        def interrupt(engine, statement):
            original(engine, statement)
            if "ADD PRIMARY KEY" in statement:
                raise RuntimeError("simulated interruption after DDL commit")

        with patch.object(schema, "_ddl", side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                schema.migrate_schema(self.engine)
        self.assertFalse(schema.is_current(self.engine))
        self.assertTrue(schema.migrate_schema(self.engine))
        self.assert_migrated()
