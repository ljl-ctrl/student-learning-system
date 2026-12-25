import json
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from student_learning_system import main
from student_learning_system.models import entities as db
from student_learning_system.services import meeting_renewal_service as meeting_service
from tests.support.mysql_database import isolated_database
from tests.support.paths import CONTRACT_DIRECTORY

HOMEROOM = {"X-Demo-Role": "homeroom"}
CONSULTANT = {"X-Demo-Role": "consultant"}
STUDENTS = main.API_PREFIX + "/students"
MEETINGS = STUDENTS + "/S001/meetings"
RENEWALS = main.API_PREFIX + "/renewals"
TRANSCRIPT = (
    "家长希望增加函数应用题练习。陈老师承诺下周一安排一次独立复测。"
    "教学调整：增加每周一次短测。下次跟进日期为2026-11-25。"
)


class TestMeetingsRenewals(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def success(self, response):
        self.assertEqual(200, response.status_code, response.text)
        return response.json()

    def error(self, response, status, code):
        self.assertEqual(status, response.status_code, response.text)
        self.assertEqual(code, response.json()["code"])

    def test_briefing_has_grounded_answers_and_verification(self):
        result = self.success(
            self.client.post(
                MEETINGS + "/briefing",
                json={
                    "meeting_date": "2026-11-18",
                    "date_from": "2026-11-01",
                    "date_to": "2026-11-16",
                },
            )
        )
        self.assertEqual(result["mode"], "mock_fallback")
        self.assertIs(result["needs_human_confirm"], True)
        meeting = result["meeting"]
        self.assertTrue(meeting["id"].startswith("MTG-"))
        details = meeting["briefing"]
        questions = details["predicted_questions"]
        self.assertIn(len(questions), range(3, 6))
        sources = {
            item["source_id"] for question in questions for item in question["evidence_chain"]
        }
        self.assertTrue({"L001", "PLAN-S001-V1", "EX-2026-T1-MID"} <= sources, sources)
        self.assertTrue(
            any(meeting_service.VERIFY in item["reference_answer"] for item in questions)
        )
        self.assertEqual(details["historical_promises"], [])
        self.assertNotIn("PRM-SEED-1", sources)
        self.assertNotIn("承诺", str(questions))
        legacy = {**details, "predicted_questions": [*questions, questions[0]]}
        self.assertEqual(
            len(meeting_service.Briefing.model_validate(legacy).predicted_questions), 5
        )
        self.assertEqual(self.success(self.client.get(MEETINGS))["meetings"][0], meeting)
        empty = self.success(
            self.client.post(STUDENTS + "/S007/meetings/briefing", headers=HOMEROOM)
        )
        self.assertTrue(
            all(
                item["reference_answer"] == meeting_service.VERIFY and not item["evidence_chain"]
                for item in empty["meeting"]["briefing"]["predicted_questions"]
            )
        )
        self.error(
            self.client.post(MEETINGS + "/briefing", json={"date_from": "2026-11-17"}),
            422,
            "INVALID_INPUT",
        )

    def test_edit_meeting_memory_without_new_meeting_or_promises(self):
        report = self.success(self.client.post(MEETINGS + "/briefing"))["meeting"]
        before = self.success(self.client.get(MEETINGS))
        path = f"{MEETINGS}/{report['id']}/memory"
        body = {"transcript": TRANSCRIPT, "previous_transcript": None}
        self.error(
            self.client.put(path.replace("S001", "S002"), json=body), 404, "MEETING_NOT_FOUND"
        )
        self.success(self.client.put(path, json=body))
        self.success(self.client.put(path, json=body))
        updated = {"transcript": "改为复习几何", "previous_transcript": TRANSCRIPT}
        self.success(self.client.put(path, json=updated))
        self.error(self.client.put(path, json=body), 409, "MEMORY_CHANGED")
        after = self.success(self.client.get(MEETINGS))
        self.assertEqual(after["promises"], before["promises"])
        self.assertEqual(len(after["meetings"]), len(before["meetings"]))
        saved = next(row for row in after["meetings"] if row["id"] == report["id"])
        self.assertEqual(saved["briefing"], report["briefing"])
        self.assertEqual(saved["transcript"], updated["transcript"])
        next_report = self.success(self.client.post(MEETINGS + "/briefing"))["meeting"]
        history = str(next_report["briefing"]["communication_history"])
        self.assertIn(updated["transcript"], history)
        self.assertNotIn(TRANSCRIPT, history)

    def test_notes_create_promises_and_patch_status(self):
        briefing = self.success(self.client.post(MEETINGS + "/briefing"))["meeting"]
        body = {"meeting_id": briefing["id"], "transcript": TRANSCRIPT}
        notes = self.success(self.client.post(MEETINGS + "/notes", headers=HOMEROOM, json=body))
        self.assertEqual(notes["mode"], "mock_fallback")
        self.assertIs(notes["needs_human_confirm"], True)
        self.assertEqual(briefing["briefing"], notes["meeting"]["briefing"])
        extracted = notes["meeting"]["extracted"]
        self.assertEqual(extracted["next_followup_date"], "2026-11-25")
        self.assertEqual(extracted["new_parent_needs"], ["家长希望增加函数应用题练习"])
        self.assertEqual(extracted["teaching_adjustments"], ["教学调整：增加每周一次短测"])
        self.assertEqual(len(notes["created_promises"]), 1)
        promise = notes["created_promises"][0]
        self.assertTrue(promise["id"].startswith("PRM-"))
        self.assertEqual(promise["meeting_id"], briefing["id"])
        self.assertEqual(
            (promise["status"], promise["owner"], promise["due_on"]),
            ("open", "陈老师", "2026-11-23"),
        )
        self.assertIn("独立复测", promise["content"])
        self.assertIn(promise, self.success(self.client.get(MEETINGS))["promises"])
        self.error(self.client.post(MEETINGS + "/notes", json=body), 409, "MEETING_NOTES_EXISTS")
        self.error(
            self.client.post(STUDENTS + "/S002/meetings/notes", json=body), 404, "MEETING_NOT_FOUND"
        )
        url = main.API_PREFIX + "/promises/" + promise["id"]
        for status in ("in_progress", "done"):
            patched = self.success(self.client.patch(url, json={"status": status}))
            self.assertEqual(patched["status"], status)
            self.assertIn(patched, self.success(self.client.get(MEETINGS))["promises"])
        self.error(self.client.patch(url, json={"status": "closed"}), 422, "INVALID_INPUT")

    def test_no_fabricated_promises_or_dates(self):
        result = self.success(
            self.client.post(
                MEETINGS + "/notes",
                json={
                    "transcript": (
                        "家长承诺监督练习。家长希望陈老师安排复测。陈老师可能下周三安排复测。"
                        "陈老师会安排复测吗？陈老师不会安排补课。机构承诺下周提供练习。"
                    )
                },
            )
        )
        self.assertEqual(len(result["created_promises"]), 1)
        promise = result["created_promises"][0]
        self.assertIn("提供练习", promise["content"])
        self.assertIsNone(promise["owner"])
        self.assertIsNone(promise["due_on"])
        generated = meeting_service.Extraction(
            new_parent_needs=["不存在的诉求"],
            teaching_adjustments=[],
            next_followup_date=date(2026, 11, 23),
            commitments=[
                meeting_service.Commitment(
                    content="陈老师承诺免费加课", owner="陈老师", due_on=date(2026, 11, 23)
                )
            ],
        )
        with patch.object(
            meeting_service.llm_client, "generate_json", return_value=(generated, "llm")
        ):
            notes = self.success(
                self.client.post(MEETINGS + "/notes", json={"transcript": "家长表示已收到材料。"})
            )
        self.assertEqual(notes["created_promises"], [])
        self.assertEqual(notes["meeting"]["extracted"]["new_parent_needs"], [])
        self.assertIsNone(notes["meeting"]["extracted"]["next_followup_date"])

    def test_monthly_report_uses_lesson_date_and_month_history(self):
        example = CONTRACT_DIRECTORY / "feedback_example.json"
        original = json.loads(example.read_text(encoding="utf-8"))
        feedback = self.success(
            self.client.post(
                main.API_PREFIX + "/lessons/L001/students/S001/feedback",
                json=original,
                headers={"Idempotency-Key": "f4-monthly-evidence"},
            )
        )
        url = STUDENTS + "/S001/monthly-report"
        response = self.success(self.client.get(url, params={"month": "2026-11"}))
        report = response["report"]
        self.assertEqual(response["month"], "2026-11")
        self.assertEqual((report["date_from"], report["date_to"]), ("2026-11-01", "2026-11-30"))
        self.assertEqual(report["attendance"]["present"], 1)
        self.assertEqual(report["classroom_records"][0]["feedback_id"], feedback["id"])
        self.assertTrue(report["completed_content"])
        self.assertTrue(report["homework"]["assigned"])
        self.assertTrue(
            all(item["occurred_on"].startswith("2026-11") for item in report["history_records"])
        )
        self.assertIn("EX-2026-T1-MID", {item["source_id"] for item in report["history_records"]})
        self.assertTrue(report["next_month_plan"])
        self.assertNotIn("newly_mastered", report)
        self.assertNotIn("resolved_points", report)
        october = self.success(self.client.get(url, params={"month": "2026-10"}))["report"]
        self.assertEqual(october["classroom_records"], [])
        self.assertEqual(october["attendance"]["recorded"], 0)
        self.assertEqual(october["homework"]["assigned"], [])
        self.error(self.client.get(url, params={"month": "2026-13"}), 422, "INVALID_INPUT")

    def test_sorted_renewals_cover_six_stages(self):
        result = self.success(self.client.get(RENEWALS, headers=HOMEROOM))
        self.assertEqual(result["today"], main.DEMO_DAY)
        self.assertEqual(
            [
                (item["student_id"], item["subjects"][0], item["remaining_weeks"], item["stage"])
                for item in result["items"]
            ],
            [
                ("S008", "数学", 0.0, "closure_review"),
                ("S007", "数学", 1.5, "urgent_followup"),
                ("S005", "数学", 3.0, "communicate"),
                ("S001", "数学", 4.0, "prepare_plan"),
                ("S006", "数学", 5.0, "prepare_plan"),
                ("S003", "数学", 7.0, "prepare_results"),
                ("S002", "数学", 10.0, "normal"),
                ("S001", "英语", 18.0, "normal"),
            ],
        )
        self.assertEqual(len({item["stage_label"] for item in result["items"]}), 6)
        for weeks, stage in (
            (-1, "closure_review"),
            (2, "communicate"),
            (4, "prepare_plan"),
            (6, "prepare_results"),
            (8, "normal"),
        ):
            self.assertEqual(
                meeting_service.classify_weeks(weeks * 2, 2)[:2], (max(weeks, 0), stage)
            )
        self.assertEqual(meeting_service.classify_weeks(5, 3)[:2], (1.7, "urgent_followup"))
        overdue = self.success(self.client.get(STUDENTS + "/S006/meetings"))["promises"][0]
        self.assertEqual(overdue["id"], "PRM-SEED-2")
        self.assertIs(overdue["overdue"], True)

    def test_four_renewal_materials_and_completed_goal_choices(self):
        materials = self.success(self.client.get(RENEWALS + "/S008/materials", headers=HOMEROOM))
        self.assertIs(materials["goal_reached"], True)
        self.assertEqual(materials["packages"][0]["stage"], "closure_review")
        for key in (
            "outcome_comparison",
            "current_weaknesses",
            "next_stage_plan",
            "homeroom_reference",
        ):
            self.assertTrue(materials[key]["title"])
        self.assertEqual(materials["next_stage_plan"]["recommended_lessons"], 0)
        self.assertEqual(
            materials["homeroom_reference"]["options"], ["降频", "转自主学习", "正常结课"]
        )
        current = self.success(self.client.get(RENEWALS + "/S001/materials", headers=HOMEROOM))
        comparison = current["outcome_comparison"]["exam_comparison"]
        self.assertIn("同口径", comparison["comparability_note"])
        self.assertIn("未记录", comparison["scores"][0]["difficulty"])
        self.assertEqual(len(current["packages"]), 2)

    def test_permissions(self):
        for url in (RENEWALS, RENEWALS + "/S001/materials"):
            self.assertEqual(
                self.success(self.client.get(url)),
                self.success(self.client.get(url, headers=CONSULTANT)),
            )
        self.success(
            self.client.post(
                MEETINGS + "/notes", headers=CONSULTANT, json={"transcript": TRANSCRIPT}
            )
        )
        self.success(
            self.client.patch(
                main.API_PREFIX + "/promises/PRM-SEED-1",
                headers=CONSULTANT,
                json={"status": "done"},
            )
        )

    def test_mysql_persistence_after_rebuilding_client(self):
        url = STUDENTS + "/S001/monthly-report?month=2026-11"
        with TestClient(main.app) as client:
            notes = self.success(client.post(MEETINGS + "/notes", json={"transcript": TRANSCRIPT}))
            report = self.success(client.get(url))
            updated = self.success(
                client.patch(
                    main.API_PREFIX + "/promises/" + notes["created_promises"][0]["id"],
                    json={"status": "done"},
                )
            )
        with main.domain.connect(self.db, write=True) as connection:
            self.assertEqual(
                connection.execute(
                    select(db.Meeting.transcript).where(db.Meeting.id == notes["meeting"]["id"])
                )
                .mappings()
                .fetchone()["transcript"],
                TRANSCRIPT,
            )
            self.assertEqual(
                connection.execute(
                    select(func.count().label("total")).select_from(db.MonthlyReport)
                )
                .mappings()
                .fetchone()["total"],
                1,
            )
            self.assertEqual(
                connection.execute(
                    select(func.count().label("total")).select_from(db.StudentPackage)
                )
                .mappings()
                .fetchone()["total"],
                8,
            )
        with TestClient(main.app) as other:
            history = self.success(other.get(MEETINGS))
            self.assertIn(notes["meeting"], history["meetings"])
            self.assertIn(updated, history["promises"])
            self.assertEqual(len(history["promises"]), 2)
            self.assertEqual(self.success(other.get(url)), report)
