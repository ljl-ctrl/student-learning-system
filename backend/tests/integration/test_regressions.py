import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from student_learning_system import main
from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as domain
from student_learning_system.services import meeting_renewal_service as meeting
from tests.integration.test_enrollment import DATA, ENROLLMENT
from tests.support.mysql_database import isolated_database


class TestRegressions(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def request(self, method, path, *, role="homeroom", status=200, key=None, **kwargs):
        headers = {"X-Demo-Role": role}
        if key:
            headers["Idempotency-Key"] = key
        response = self.client.request(method, main.API_PREFIX + path, headers=headers, **kwargs)
        self.assertEqual(status, response.status_code, response.text)
        return response.json()

    def test_profile_history_and_business_reports(self):
        student = "/students/S001"
        self.request(
            "POST",
            student + "/assessments/archive",
            role="homeroom",
            key="assessment-profile",
            json=DATA,
        )
        self.request(
            "PATCH",
            student + "/habits",
            role="homeroom",
            json={"habits_personality": {"观察": "主动检查计算过程"}},
        )
        self.request(
            "POST",
            "/lessons/L001/students/S001/feedback",
            key="new-summary",
            json={"lesson_version": 1, "raw": "本节课能独立检查步骤。"},
        )
        self.request(
            "POST", "/students/S002/meetings/notes", json={"transcript": "其他学生的沟通记录"}
        )
        detail = self.request("GET", student, role="homeroom")
        self.assertIn("负数减法易错", detail["initial_summary"])
        self.assertIn("独立尝试后提问", detail["habit_changes"])
        self.assertIn("主动检查计算过程", detail["habit_changes"])
        self.assertTrue(any(row["score"] == 74 and row["has_paper"] for row in detail["exams"]))
        generated = meeting.MeetingAnalysis(
            question_ids=["classroom", "exams", "promises"],
            suggestions=["先听家长反馈，再讨论下节课的学习安排。"],
        )
        with patch.object(
            meeting.llm_client, "generate_json", return_value=(generated, "llm")
        ) as model:
            result = self.request("POST", student + "/meetings/briefing", role="homeroom")
            payload = str(model.call_args.args[1])
            self.assertIn("独立检查步骤", payload)
            self.assertIn("主动检查计算过程", payload)
            self.assertIn("专项练习", payload)
            self.assertNotIn("其他学生的沟通记录", payload)
        report = result["meeting"]["briefing"]
        self.assertEqual(generated.suggestions, report["suggestions"])
        self.assertNotIn("current_issues", report)
        self.assertNotIn("resolved_progress", report)
        with patch.object(
            meeting.llm_client,
            "generate_json",
            return_value=(meeting.RenewalAdvice(talking_points=["复核近期作业安排"]), "llm"),
        ):
            renewal = self.request("GET", "/renewals/S001/materials", role="homeroom")
            self.assertIn("复核近期作业安排", renewal["homeroom_reference"]["talking_points"])
            self.assertNotIn("points", renewal["current_weaknesses"])

    def test_archived_reports_are_read_without_rewriting_snapshots(self):
        student = "/students/S001"
        generated = self.request("POST", student + "/meetings/briefing")["meeting"]
        old = generated["briefing"]
        for field in ("habit_changes", "communication_history", "suggestions"):
            old.pop(field)
        old.update(current_issues=[{"kp_code": "K1"}], resolved_progress=[])
        month = self.request("GET", student + "/monthly-report?month=2026-11&persist=false")[
            "report"
        ]
        month.update(newly_mastered=[{"kp_code": "K1"}], resolved_points=[])
        with domain.connect(self.db, write=True) as connection:
            connection.execute(
                update(db.Meeting)
                .where(db.Meeting.id == generated["id"])
                .values(briefing_json=json.dumps(old))
            )
            domain.put_monthly_report(connection, "S001", "2026-11", month, "mock_fallback")
        result = self.request("GET", student + "/meetings")["meetings"][0]["briefing"]
        self.assertEqual(old["exam_changes"], result["exam_changes"])
        self.assertNotIn("current_issues", result)
        monthly = self.request("GET", student + "/monthly-report?month=2026-11")["report"]
        self.assertNotIn("newly_mastered", monthly)
        with domain.connect(self.db) as connection:
            self.assertEqual(old, domain.meeting(connection, generated["id"])["briefing"])
            self.assertEqual(month, domain.monthly_report(connection, "S001", "2026-11")["report"])

    def test_consultant_reads_same_internal_records(self):
        student = "/students/S001"
        private = "仅内部可见的课堂标记"
        self.request(
            "POST",
            "/lessons/L001/students/S001/feedback",
            key="audit-feedback",
            json={"lesson_version": 1, "raw": private, "next_action": private},
        )
        self.request(
            "POST", student + "/meetings/notes", json={"transcript": "家长会纪要：仅内部会议标记。"}
        )
        for path in (
            student + "/exams/EX-2026-T1-MID",
            student,
            student + "/meetings",
            student + "/timeline",
            "/exams",
        ):
            staff = self.request("GET", path)
            consultant = self.request("GET", path, role="consultant")
            if path == student:
                self.assertTrue(staff.pop("can_manage_stage"))
                self.assertFalse(consultant.pop("can_manage_stage"))
                self.assertTrue(staff.pop("transfer_targets"))
                self.assertEqual({}, consultant.pop("transfer_targets"))
            self.assertEqual(staff, consultant)
        self.request("POST", student + "/assessments/generate-reports", role="consultant")

    def test_duplicate_search_scopes_and_normalizes_phone(self):
        for index, campus in enumerate((main.DEMO_CAMPUS, "审计分校")):
            self.request(
                "POST",
                "/students",
                role="homeroom",
                key=f"audit-enroll-{index}",
                json={
                    **ENROLLMENT,
                    "campus": campus,
                    "name": f"测试学员{index}",
                    "guardian_phone": "+86 (138) 0013-8000",
                    "allow_duplicate": bool(index),
                },
            )
        path = "/students/check-duplicate"
        query = {"phone": "86 138-0013-8000"}
        self.assertEqual(2, len(self.request("GET", path, role="owner", params=query)["matches"]))
        found = self.request("GET", path, role="campus_manager", params=query)["matches"]
        self.assertEqual([("测试学员0", "exact")], [(x["name"], x["match_type"]) for x in found])
        self.assertEqual(
            "+86 (138) 0013-8000",
            self.request("GET", path, params=query)["matches"][0]["guardian_phone"],
        )
        for name in ("小", "演", "演示"):
            self.assertEqual(
                [],
                self.request("GET", path, role="campus_manager", params={"name": name})["matches"],
            )
        for query in ("S001", "小禾", "示例中学", "初二"):
            self.assertIn(
                "S001",
                {
                    item["id"]
                    for item in self.request("GET", "/students", params={"q": query})["items"]
                },
            )
        with domain.connect(self.db, write=True) as connection:
            profile = json.loads(
                connection.execute(select(db.Student.profile).where(db.Student.id == "S001"))
                .mappings()
                .fetchone()["profile"]
            )
            profile["campus"] = "审计分校"
            connection.execute(
                update(db.Student)
                .where(db.Student.id == "S001")
                .values(profile=domain.encode(profile))
            )
        self.assertEqual(
            ["F-S002"],
            [task["id"] for task in self.request("GET", "/tasks", role="campus_manager")["items"]],
        )

    def test_simulated_clock_reaches_renewal_materials(self):
        result = self.request(
            "POST",
            "/students/S004/assessments/archive",
            role="homeroom",
            key="audit-freeze-baseline",
            json=DATA,
        )
        self.assertEqual(main.DEMO_DAY, result["baseline_snapshot"]["frozen_at"][:10])
        materials = self.request("GET", "/renewals/S004/materials", role="owner")
        self.assertIn("入学归档诊断", materials["outcome_comparison"]["baseline_comparison"])
        self.request("POST", "/students/S001/plan/generate-draft")
        planned = self.request("POST", "/students/S001/plan/confirm", key="audit-confirm-plan")
        self.assertEqual(main.DEMO_DAY, planned["confirmed_at"][:10])
        briefing = self.request("POST", "/students/S001/meetings/briefing")["meeting"]["briefing"]
        self.assertIn(planned["id"], json.dumps(briefing))

    def test_exam_submission_scoring_approval_and_retest(self):
        exam = "EX-2026-T1-MID"
        url = f"/students/S001/exams/{exam}"

        def submission():
            return next(
                row
                for row in self.request("GET", "/exams")["matrix"]
                if (row["exam_id"], row["student_id"], row["subject"]) == (exam, "S001", "数学")
            )

        self.assertEqual("missing", submission()["status"])
        incoming = {"source_name": "audit.pdf", "full_score": 100}
        first = self.request("POST", url + "/import", key="audit-import", json=incoming)
        self.assertEqual(
            first, self.request("POST", url + "/import", key="audit-import", json=incoming)
        )
        self.assertEqual("uploaded", submission()["status"])
        draft = self.request("GET", url)
        self.assertEqual("pending_score", draft["questions"][0]["scoring_status"])
        self.assertEqual(
            0, draft["reports"]["quality_review"]["coverage_summary"]["total_lost_items"]
        )
        assign = {"q_no": 1, "assigned_teacher": "T1"}
        error = self.request("POST", url + "/remediations", status=409, json=assign)
        self.assertEqual("QUESTION_PENDING_SCORE", error["code"])
        self.request("POST", url + "/approve-parent-report", status=422)
        scored = self.request(
            "PUT",
            url + "/questions",
            json={
                "score": 70,
                "questions": [
                    {
                        "q_no": 1,
                        "score": 1,
                        "full_score": 5,
                        "approved_for_parent": True,
                        "observation_note": "计算时漏写负号，不是机构的责任。",
                    }
                ],
            },
        )
        self.assertEqual("计算时漏写负号", scored["questions"][0]["observation_note"])
        self.assertEqual("analyzed", submission()["status"])
        approved = self.request("POST", url + "/approve-parent-report", key="audit-approved")
        self.assertEqual(
            approved, self.request("POST", url + "/approve-parent-report", key="audit-approved")
        )
        self.assertEqual("communicated", submission()["status"])
        task = self.request(
            "POST", url + "/remediations", key="audit-retest", status=201, json=assign
        )
        self.assertEqual(
            task,
            self.request(
                "POST", url + "/remediations", key="audit-retest", status=201, json=assign
            ),
        )
        self.assertEqual(
            "DUPLICATE_REMEDIATION",
            self.request("POST", url + "/remediations", status=409, json=assign)["code"],
        )
        self.assertLess(task["created_at"][:10], task["retest_todos"][0]["due_on"])
        for status in (
            "re_taught",
            "retesting_d3",
            "retesting_d7",
            "retesting_d14",
            "mastered",
            "mastered",
        ):
            self.request("PATCH", "/remediations/" + task["id"], json={"status": status})
        with domain.connect(main.DATABASE_NAME) as connection:
            self.assertFalse(
                any(row["source_id"] == task["id"] for row in domain.kp_history(connection, "S001"))
            )

    def test_meeting_replay_promise_patch_and_monthly_read(self):
        url = "/students/S001/meetings"
        briefing = self.request("POST", url + "/briefing", key="audit-briefing")
        self.assertEqual(briefing, self.request("POST", url + "/briefing", key="audit-briefing"))
        body = {"meeting_id": briefing["meeting"]["id"], "transcript": "机构承诺下周提供练习。"}
        first = self.request("POST", url + "/notes", key="audit-notes", json=body)
        self.assertEqual(first, self.request("POST", url + "/notes", key="audit-notes", json=body))
        self.assertEqual(
            "KEY_REUSED",
            self.request(
                "POST",
                url + "/notes",
                key="audit-notes",
                status=409,
                json={**body, "transcript": "新的会议纪要。"},
            )["code"],
        )
        promise = first["created_promises"][0]
        self.assertEqual((None, None), (promise["owner"], promise["due_on"]))
        updated = self.request(
            "PATCH", "/promises/" + promise["id"], json={"owner": "陈老师", "due_on": "2026-11-19"}
        )
        self.assertEqual(
            ("陈老师", "2026-11-19", "open"),
            (updated["owner"], updated["due_on"], updated["status"]),
        )
        self.assertEqual(
            date(2026, 11, 19), meeting.stated_date("大后天交材料", date(2026, 11, 16))
        )
        self.assertEqual(date(2026, 11, 23), meeting.stated_date("本周一跟进", date(2026, 11, 18)))
        self.assertEqual((8.0, "prepare_results"), meeting.classify_weeks(7.99, 1)[:2])
        extracted = meeting.Extraction(
            new_parent_needs=[],
            teaching_adjustments=[],
            commitments=[],
            next_followup_date=date(2026, 11, 19),
        )
        with patch.object(meeting.llm_client, "generate_json", return_value=(extracted, "llm")):
            grounded, _ = meeting.extract_notes("确认大后天联系家长。", date(2026, 11, 16))
            uncertain, _ = meeting.extract_notes("可能大后天联系家长。", date(2026, 11, 16))
        self.assertEqual(date(2026, 11, 19), grounded.next_followup_date)
        self.assertIsNone(uncertain.next_followup_date)
        report = "/students/S001/monthly-report?month=2026-11&persist=false"
        self.assertEqual(self.request("GET", report), self.request("GET", report))
        with domain.connect(self.db) as connection:
            self.assertEqual(
                0,
                connection.execute(
                    select(func.count().label("total")).select_from(db.MonthlyReport)
                )
                .mappings()
                .fetchone()["total"],
            )

    def test_package_visibility(self):
        expected = self.request("GET", "/students/S001", role="homeroom")["packages"]
        self.assertEqual(2, len(expected))
        for role in ("owner", "campus_manager"):
            self.assertEqual(expected, self.request("GET", "/students/S001", role=role)["packages"])
            self.assertIn(
                "可编辑谈单内容",
                self.request("GET", "/students/S001/consultation", role=role)["isolation_notice"],
            )
        self.assertEqual(expected, self.request("GET", "/students/S001")["packages"])

    def test_multisubject_drafts_and_history_progress(self):
        url = "/students/S001/plan"
        for subject, expected in [
            ("物理", {"P-01", "P-02", "P-04"}),
            ("英语", {"E-01", "E-03", "E-04"}),
        ]:
            draft = self.request("POST", url + "/generate-draft", json={"subject": subject})["plan"]
            self.assertEqual(expected, {stage["id"] for stage in draft["stages"]})
        self.request("POST", url + "/confirm", key="audit-english-plan")
        with domain.connect(self.db, write=True) as connection:
            stamp = domain.demo_now()
            for index in range(2):
                connection.add(
                    db.KnowledgeHistory(
                        id=f"AUDIT-HISTORY-{index}",
                        student_id="S001",
                        kp_code="E-01",
                        occurred_at=stamp,
                        source_kind="feedback",
                        source_id="AUDIT-LESSON",
                        taught=1,
                        self_report="unexpressed",
                        teacher_judgment="mastered",
                        check_correct=2,
                        check_total=2,
                        quote="",
                        note="",
                    )
                )
        progress = self.request("GET", url)["progress"]
        self.assertEqual(1, progress["total_actual"])
        self.assertEqual("passed", progress["stages"][0]["status"])

    def test_concurrent_mysql_writes_and_rollback(self):

        def enroll(n):
            with domain.connect(self.db, write=True) as connection:
                return domain.enroll(connection, {"name": str(n)})["id"]

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(8, len(set(pool.map(enroll, range(8)))))
        with self.assertRaises(RuntimeError):
            with domain.connect(self.db, write=True) as connection:
                domain.enroll(connection, {"name": "rolled back"})
                raise RuntimeError("abort")
        with domain.connect(self.db) as connection:
            self.assertEqual(16, len(domain.students(connection)))
            self.assertEqual(
                self.db,
                connection.execute(select(func.database().label("db"))).mappings().fetchone()["db"],
            )

    def test_management_rates_and_non_midterm_gaps(self):
        overview = self.request("GET", "/management/overview", role="owner")
        self.assertEqual(0.6667, overview["kpis"]["attendance_rate"])
        self.assertIsNone(overview["kpis"]["homework_completion_rate"])
        self.assertIn("正常结课", overview["kpis"]["non_renewal_reasons"])
        self.request(
            "POST",
            "/lessons/L001/students/S002/feedback",
            key="audit-homework",
            json={"lesson_version": 1, "raw": "上次作业已完成。"},
        )
        data = {
            "title": "审计月考",
            "exam_type": "monthly",
            "exam_date": "2026-11-10",
            "academic_year": "2026-2027",
            "grade": "初二",
            "subjects": ["数学"],
        }
        exam = self.request(
            "POST", "/exams", role="homeroom", status=201, key="audit-create-exam", json=data
        )
        self.assertEqual(
            exam,
            self.request(
                "POST", "/exams", role="homeroom", status=201, key="audit-create-exam", json=data
            ),
        )
        overview = self.request("GET", "/management/overview", role="owner")
        self.assertEqual(1.0, overview["kpis"]["homework_completion_rate"])
        self.assertIn(
            exam["id"], {source for gap in overview["service_gaps"] for source in gap["source_ids"]}
        )
