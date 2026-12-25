import unittest

from fastapi.testclient import TestClient

from student_learning_system import main
from tests.support.mysql_database import isolated_database

STUDENT = "/students/S001"
FEEDBACK = dict(
    subject="数学",
    occurred_on=main.DEMO_DAY,
    topic="一次函数图像复习",
    raw_note="  完成复习  ",
    classroom_performance="独立完成",
    next_lesson_todo="复测",
    parent_wechat_final="完成复习",
)
FOLLOWUP = dict(
    kind="trial",
    occurred_on=main.DEMO_DAY,
    content="体验课记录",
    channel="线下",
    contact_or_teacher="李老师",
    parent_feedback="满意",
    next_followup_date="2026-11-20",
)
PACK = dict(subjects=["数学"], total_lessons=12, used_lessons=2.5)


class TestSharing(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def request(self, method, path, body=None, role="consultant", status=200, key=None):
        headers = {"X-Demo-Role": role}
        if key:
            headers["Idempotency-Key"] = key
        response = self.client.request(method, main.API_PREFIX + path, json=body, headers=headers)
        self.assertEqual(status, response.status_code, response.text)
        return response.json()

    def replay(self, path, body, role="consultant"):
        key = "sharing-" + path.split("/")[-1]
        result = self.request("POST", path, body, role, key=key)
        self.assertEqual(result, self.request("POST", path, body, role, key=key))
        return result

    def test_shared_profile_and_followups(self):
        fields = dict(
            name="新名字",
            gender="女",
            source="介绍",
            textbook="教材",
            guardian_phone="138-0000-1234",
            notes="备注",
            core_needs="复习",
        )
        result = self.request("PATCH", STUDENT, fields)
        for key, value in fields.items():
            self.assertEqual(value, result[key])
        self.assertEqual({fields["name"]}, {item["name"] for item in result["tasks"]})
        self.assertEqual(fields["name"], self.request("GET", "/lessons/L001")["roster"][0]["name"])
        matches = self.request("GET", "/students/check-duplicate?phone=13800001234")["matches"]
        self.assertEqual(["S001"], [item["id"] for item in matches])
        trial = self.replay(STUDENT + "/followups", FOLLOWUP)
        self.request(
            "POST",
            STUDENT + "/followups",
            dict(FOLLOWUP, content="冲突"),
            status=409,
            key="sharing-followups",
        )
        note = self.request(
            "POST",
            STUDENT + "/followups",
            dict(kind="followup", occurred_on=main.DEMO_DAY, content="已沟通"),
        )
        self.assertNotEqual(note["source_id"], trial["source_id"])
        self.assertEqual(
            FOLLOWUP["next_followup_date"],
            self.request("GET", STUDENT, role="homeroom")["next_followup_date"],
        )
        items = self.request("GET", STUDENT + "/timeline")["items"]
        self.assertEqual(1, items.count(trial))
        self.assertIn(note, items)

    def test_feedback_drives_reports_without_debit(self):
        def execution():
            return self.request("GET", "/management/overview", role="academic_lead")["kpis"][
                "teaching_execution"
            ]

        def actual():
            return self.request("GET", STUDENT + "/plan")["progress"]["total_actual"]

        before = self.request("GET", STUDENT)["packages"]
        count = actual()
        self.request("GET", STUDENT + "/monthly-report?month=2026-11&persist=true")
        event = self.replay(STUDENT + "/feedback", FEEDBACK)
        self.assertEqual(FEEDBACK["raw_note"], event["raw_note"])
        self.assertEqual("复测", event["next_action"])
        self.assertIn(event, self.request("GET", STUDENT + "/timeline")["items"])
        absent = self.request("POST", STUDENT + "/feedback", dict(FEEDBACK, attendance="absent"))
        self.assertNotEqual(event["lesson_id"], absent["lesson_id"])
        self.assertEqual(count + 1, actual())
        self.assertEqual(1, execution()["completed"])
        self.assertEqual(3, execution()["total"])
        report = self.request("GET", STUDENT + "/monthly-report?month=2026-11")["report"]
        self.assertIn(event["lesson_id"], {row["lesson_id"] for row in report["classroom_records"]})
        self.assertEqual(1, report["attendance"]["absent"])
        self.assertIn(event["source_id"], str(self.request("POST", STUDENT + "/meetings/briefing")))
        self.request(
            "POST",
            "/lessons/L001/students/S001/feedback",
            dict(lesson_version=1, raw="课堂反馈"),
            key="lesson-001",
        )
        self.assertEqual(before, self.request("GET", STUDENT)["packages"])

    def test_manual_packages_and_scope(self):
        created = self.replay(STUDENT + "/packages", PACK, "academic_lead")
        self.assertEqual(
            (9.5, 1.0, main.DEMO_DAY, "manual"),
            tuple(created[k] for k in ("balance", "weekly_rate", "as_of", "source")),
        )
        url = "/packages/" + created["id"]
        for role in ("homeroom", "consultant"):
            self.request("POST", STUDENT + "/packages", PACK, role, 403)
            self.request("PATCH", url, {"weekly_rate": 2}, role, 403)
        for role in ("owner", "campus_manager", "academic_lead"):
            updated = self.request(
                "PATCH",
                url,
                dict(weekly_rate=2, remaining_lessons=5, expires_on="2027-01-01"),
                role,
            )
            self.assertEqual(5, updated["balance"])
            self.assertIn(updated, self.request("GET", STUDENT)["packages"])
            self.request("PATCH", url, {"weekly_rate": 0}, role, 422)
        remote = self.request(
            "POST", "/students/S005/packages", dict(PACK, remaining_lessons=3), "owner"
        )
        self.assertEqual(3, remote["balance"])
        for method, path, body in [
            ("PATCH", STUDENT, {"campus": "分校"}),
            ("PATCH", "/students/S005", {"notes": "跨校区"}),
            ("PATCH", "/packages/" + remote["id"], {"weekly_rate": 2}),
            ("GET", "/students/S005/remediations", None),
            ("POST", "/students/S005/packages", PACK),
            ("POST", "/students/S005/followups", FOLLOWUP),
            ("POST", "/students/S005/feedback", FEEDBACK),
        ]:
            self.assertEqual(
                "CAMPUS_FORBIDDEN", self.request(method, path, body, "campus_manager", 403)["code"]
            )
