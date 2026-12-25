import hashlib
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from student_learning_system import main
from student_learning_system.models import entities as db
from tests.support.mysql_database import isolated_database
from tests.support.paths import CONTRACT_DIRECTORY

ROOT = CONTRACT_DIRECTORY
LEGACY = {
    "lesson_version": 1,
    "raw": "图像题能独立完成，应用题自己说听懂了，独立检测两题均未通过。",
    "observations": [
        {
            "point_id": "K1",
            "self_report": "unknown",
            "teacher_view": "independent",
            "independent_check": None,
        },
        {
            "point_id": "K3",
            "self_report": "understood",
            "teacher_view": "needs_help",
            "independent_check": {"correct": 0, "total": 2},
        },
    ],
    "next_action": "下次课先做两道应用题变式复测",
}


class TestFeedback(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))
        self.body = json.loads((ROOT / "feedback_example.json").read_text(encoding="utf-8"))

    def get(self, url, role="homeroom"):
        response = self.client.get(main.API_PREFIX + url, headers={"X-Demo-Role": role})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def submit(self, student="S001", key="test-00001", role="homeroom", body=None):
        return self.client.post(
            main.API_PREFIX + f"/lessons/L001/students/{student}/feedback",
            json=self.body if body is None else body,
            headers={"X-Demo-Role": role, "Idempotency-Key": key},
        )

    def parse(self, role="homeroom", **fields):
        request = {
            "lesson_id": "L001",
            "student_id": "S001",
            "subject": "数学",
            "raw_note": self.body["raw_note"],
        }
        return self.client.post(
            main.API_PREFIX + "/ai/feedback/parse",
            json={**request, **fields},
            headers={"X-Demo-Role": role},
        )

    def test_contract(self):
        schema = main.app.openapi()
        phase_a_routes = {
            "/api/v1/catalog/legacy-assessment": "get",
            "/api/v1/students/{student_id}/assessments/diagnostic-report": "post",
            "/api/v1/students/{student_id}/assessments/diagnostic-reports": "get",
            "/api/v1/students/{student_id}/assessments/diagnostic-reports/{report_id}": "get",
            "/api/v1/students/{student_id}/consultation/advice": "post",
        }
        phase_b_routes = {
            "/api/v1/students/{student_id}/exam-matrix": "get",
            "/api/v1/students/{student_id}/exams/{exam_id}/subject-record": "put",
            "/api/v1/students/{student_id}/exams/{exam_id}/paper-analysis": "post",
            "/api/v1/students/{student_id}/exams/{exam_id}/paper-analyses": "get",
        }
        phase_c_routes = {
            "/api/v1/students/{student_id}/stage": {"post"},
            "/api/v1/students/{student_id}/ai-summary": {"get", "post", "delete"},
            "/api/v1/students/{student_id}/score-overview": {"get"},
            "/api/v1/renewals/{student_id}/report": {"post"},
            "/api/v1/renewals/{student_id}/reports": {"get"},
            "/api/v1/renewals/{student_id}/records": {"get", "post"},
        }
        student = "/api/v1/students/{student_id}"
        plan_routes = {
            student + "/teaching-plans": {"get"},
            student + "/teaching-plans/extract": {"post"},
            student + "/teaching-plans/confirm": {"post"},
            student + "/teaching-plans/{plan_id}": {"delete"},
            student + "/teaching-plans/{plan_id}/statuses": {"patch"},
            student + "/teaching-plans/{plan_id}/lifecycle": {"patch"},
            student + "/teaching-plans/{plan_id}/terminate": {"post"},
            student + "/teaching-plans/{plan_id}/deletion-impact": {"get"},
            student + "/teaching-plans/{plan_id}/revisions/{revision_id}": {"delete"},
            student + "/teaching-plans/{plan_id}/source": {"get"},
            student + "/lesson-summaries/{summary_id}/plan/suggestions": {"get"},
            student + "/lesson-summaries/{summary_id}/plan/sync": {"post"},
        }
        for path, operations in plan_routes.items():
            self.assertEqual(operations, set(schema["paths"][path]))
        for path, operation in (phase_a_routes | phase_b_routes).items():
            self.assertIn(operation, schema["paths"][path])
        for path, operations in phase_c_routes.items():
            self.assertEqual(operations, set(schema["paths"][path]))
        self.assertEqual(schema, json.loads((ROOT / "openapi.json").read_text(encoding="utf-8")))
        self.assertIn("feedback.parse", self.get("/me")["actions"])
        self.assertTrue(self.get("/me")["demo"])

    def test_search(self):
        self.assertEqual(self.get("/students?q=小禾")["total"], 1)
        self.assertEqual(self.get("/students?grade=高三")["total"], 0)
        self.assertEqual(self.get("/students?page=2&page_size=1")["items"][0]["id"], "S002")

    def test_roles(self):
        for role in ("owner", "campus_manager", "academic_lead", "homeroom", "consultant"):
            self.assertEqual(len(self.get("/students/S001", role)["packages"]), 2)
            self.assertEqual(
                {item["kind"] for item in self.get("/tasks", role)["items"]},
                {"feedback", "renewal", "collect_paper", "remediation"},
            )
            self.assertTrue(self.get("/lessons/L001", role)["roster"][0]["can_submit"])
            self.assertEqual(self.parse(role=role).status_code, 200)
        with patch("student_learning_system.services.feedback_parser.httpx.post") as provider:
            self.assertEqual(self.parse(role="teacher").status_code, 422)
            self.assertEqual(self.submit(role="teacher").status_code, 422)
        provider.assert_not_called()
        self.assertEqual(self.submit(role="consultant").status_code, 200)
        for role in main.ACTORS:
            self.assertFalse(self.get("/lessons/L001", role)["roster"][0]["can_submit"])
            self.assertNotIn("F-S001", [item["id"] for item in self.get("/tasks", role)["items"]])

    def test_attendance(self):
        self.assertEqual(self.submit("S003").json()["code"], "ABSENT")
        self.assertEqual(self.submit("S999").status_code, 404)
        self.assertEqual(self.parse(student_id="S003").status_code, 409)
        self.assertEqual(self.parse(student_id="S999").status_code, 404)
        self.assertEqual(
            [item["kind"] for item in self.get("/students/S003/timeline")["items"]],
            ["exam"],
        )
        row = self.get("/lessons/L001")["roster"][2]
        self.assertEqual(
            (row["attendance_status"], row["feedback_status"]), ("absent", "not_required")
        )
        self.assertIsNone(row["receipt"])

    def test_parse_validation(self):
        self.assertEqual(self.parse(lesson_id="missing").status_code, 404)
        self.assertEqual(self.parse(subject="英语").json()["code"], "SUBJECT_MISMATCH")
        self.assertEqual(self.parse(raw_note="  \n").status_code, 422)

    def test_parse_without_key(self):
        with patch("student_learning_system.services.feedback_parser.httpx.post") as provider:
            response = self.parse()
            repeated = self.parse()
        provider.assert_not_called()
        self.assertEqual(response.status_code, 200, response.text)
        output = response.json()
        self.assertEqual(
            set(output),
            {
                "parse_id",
                "mode",
                "needs_teacher_confirm",
                "internal_evidence",
                "parent_wechat_draft",
            },
        )
        self.assertEqual(output["mode"], "mock_fallback")
        self.assertIs(output["needs_teacher_confirm"], True)
        self.assertTrue(output["parse_id"])
        evidence = output["internal_evidence"]
        self.assertEqual(evidence, repeated.json()["internal_evidence"])
        self.assertEqual(output["parent_wechat_draft"], repeated.json()["parent_wechat_draft"])
        self.assertNotIn("knowledge_points", evidence)
        self.assertEqual(evidence["risk_flags"], self.body["internal_evidence"]["risk_flags"])
        self.assertEqual(
            evidence["homework_assigned"], self.body["internal_evidence"]["homework_assigned"]
        )
        self.assertNotIn("自称听懂", output["parent_wechat_draft"])
        self.assertEqual(len(self.get("/tasks")["items"]), 5)
        s001_items = self.get("/students/S001/timeline", "homeroom")["items"]
        self.assertEqual(len(s001_items), 4)
        self.assertEqual(
            {item["kind"] for item in s001_items},
            {"assessment", "teaching_plan", "exam", "remediation"},
        )

    def test_public_content_and_personal_evidence(self):
        result = self.parse(
            raw_note="应用题学生说没听懂，提示下答对0/2。图像学生表示听懂，独立检测共2题，答对0题。下次讲增减性。",
            public_content="一次函数图像。",
        ).json()
        evidence = result["internal_evidence"]
        self.assertNotIn("knowledge_points", evidence)
        self.assertNotIn("增减性", result["parent_wechat_draft"])

    def test_llm_success(self):
        evidence = self.body["internal_evidence"]
        evidence["risk_flags"] = []
        draft = {
            "internal_evidence": evidence,
            "parent_wechat_draft": "本节课学习了一次函数图像和应用，应用题还需要巩固。",
        }
        upstream = httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.test/v1/chat/completions"),
            json={"choices": [{"message": {"content": json.dumps(draft, ensure_ascii=False)}}]},
        )
        with patch.dict(
            os.environ,
            {
                "LLM_API_KEY": "test-key",
                "LLM_BASE_URL": "https://example.test/v1/",
                "LLM_MODEL": "test-model",
            },
        ):
            with patch(
                "student_learning_system.services.feedback_parser.httpx.post", return_value=upstream
            ) as provider:
                response = self.parse()
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["mode"], "llm")
        self.assertEqual(result["parent_wechat_draft"], draft["parent_wechat_draft"])
        self.assertEqual(len(result["internal_evidence"]["risk_flags"]), 0)
        args, supplied = provider.call_args
        self.assertEqual(args, ("https://example.test/v1/chat/completions",))
        self.assertEqual(supplied["json"]["model"], "test-model")
        self.assertEqual(supplied["json"]["response_format"], {"type": "json_object"})
        self.assertNotIn("student_id", json.loads(supplied["json"]["messages"][1]["content"]))

    def test_llm_timeout_http_error_and_invalid_output(self):
        request = httpx.Request("POST", "https://example.test/v1/chat/completions")
        responses = [
            httpx.ReadTimeout("timeout", request=request),
            httpx.Response(429, request=request),
            httpx.Response(
                200, request=request, json={"choices": [{"message": {"content": "{}"}}]}
            ),
        ]
        with patch.dict(os.environ, {"LLM_API_KEY": "test-key"}):
            for upstream in responses:
                with (
                    self.subTest(upstream=type(upstream).__name__),
                    self.assertLogs(
                        "student_learning_system.services.feedback_parser", level="WARNING"
                    ),
                ):
                    with patch(
                        "student_learning_system.services.feedback_parser.httpx.post",
                        side_effect=[upstream],
                    ):
                        response = self.parse()
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.json()["mode"], "mock_fallback")

    def test_confirmation_validation(self):
        self.body["lesson_version"] = 2
        self.assertEqual(self.submit().status_code, 409)
        self.body["lesson_version"] = 1
        for bad in (
            {"knowledge_points": []},
            {"classroom_performance": "文" * 501},
            {"risk_flags": [""]},
        ):
            invalid = dict(self.body, internal_evidence={**self.body["internal_evidence"], **bad})
            self.assertEqual(self.submit(body=invalid).status_code, 422)
        invalid = {k: v for k, v in self.body.items() if k != "parent_wechat_final"}
        self.assertEqual(self.submit(body=invalid).status_code, 422)
        self.assertEqual(len(self.get("/tasks")["items"]), 5)

    def test_idempotence(self):
        first = self.submit()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.submit().json(), first.json())
        self.assertEqual(self.submit(student="S002").json()["code"], "KEY_REUSED")
        self.assertEqual(self.submit(key="another-key").json()["code"], "ALREADY_SUBMITTED")
        for field in ("raw_note", "parent_wechat_final", "internal_evidence"):
            with self.subTest(field=field):
                changed = {**self.body}
                if field == "internal_evidence":
                    changed[field] = {**self.body[field], "risk_flags": ["老师修订风险标记"]}
                else:
                    changed[field] += "（修订）"
                self.assertEqual(self.submit(body=changed).json()["code"], "KEY_REUSED")
        s001_timeline = self.get("/students/S001/timeline", "homeroom")["items"]
        self.assertEqual(
            sum(1 for item in s001_timeline if item["kind"] == "feedback"), 1
        )
        self.assertEqual(
            sum(1 for item in s001_timeline if item["kind"] == "exam"), 1
        )
        self.assertEqual(len(s001_timeline), 5)

    def test_flow_and_roster(self):
        before = self.get("/students/S001", "homeroom")["packages"]
        roster = self.get("/lessons/L001")["roster"]
        self.assertEqual(
            [item["feedback_status"] for item in roster], ["pending", "pending", "not_required"]
        )
        self.assertEqual(roster[0]["student_name"], roster[0]["name"])
        self.assertEqual(roster[0]["attendance_status"], roster[0]["attendance"])
        draft = self.parse().json()
        self.body.update(
            internal_evidence=draft["internal_evidence"],
            raw_note="  " + self.body["raw_note"] + "\n",
        )
        self.body["internal_evidence"]["classroom_performance"] = "老师确认：变式题需要提示"
        response = self.submit()
        self.assertEqual(response.status_code, 200, response.text)
        receipt = response.json()
        self.assertEqual(
            [i["student_id"] for i in self.get("/tasks")["items"] if i["kind"] == "feedback"],
            ["S002"],
        )
        self.assertEqual(self.get("/students/S001", "homeroom")["packages"], before)
        roster = self.get("/lessons/L001")["roster"]
        self.assertEqual(roster[0]["receipt"], receipt)
        self.assertEqual(
            [item["feedback_status"] for item in roster], ["submitted", "pending", "not_required"]
        )
        self.assertTrue(roster[1]["can_submit"])
        self.assertEqual(
            [item["kind"] for item in self.get("/students/S002/timeline")["items"]],
            ["exam"],
        )
        items = self.get("/students/S001/timeline", "homeroom")["items"]
        feedback_items = [item for item in items if item["kind"] == "feedback"]
        self.assertEqual(len(feedback_items), 1)
        event = feedback_items[0]
        self.assertEqual(event["source_id"], receipt["id"])
        self.assertTrue(event["summary"])
        self.assertEqual(event["text"], self.body["raw_note"].strip())
        for field in ("raw_note", "internal_evidence", "parent_wechat_final"):
            self.assertEqual(event[field], self.body[field])
        self.assertNotEqual(event["parent_wechat_final"], draft["parent_wechat_draft"])
        self.assertEqual(event["observations"], [])
        self.assertEqual(self.submit("S002", key="test-00002").status_code, 200)
        self.assertEqual(
            sorted(item["kind"] for item in self.get("/tasks")["items"]),
            ["collect_paper", "remediation", "renewal"],
        )

    def test_legacy_status_writes_are_disabled(self):
        self.assertEqual(422, self.submit(body=LEGACY).status_code)
        body = {key: value for key, value in LEGACY.items() if key != "observations"}
        self.assertEqual(200, self.submit(body=body).status_code)

    def test_legacy_mysql_receipt_is_readable(self):
        old_receipt = {
            **LEGACY,
            "id": "FB-LEGACY",
            "lesson_id": "L001",
            "student_id": "S001",
            "revision": 1,
            "created_at": "2026-11-16T11:30:00+08:00",
        }
        legacy_json = json.dumps(LEGACY, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(("L001|S001|" + legacy_json).encode()).hexdigest()
        with main.domain.connect(self.db, write=True) as connection:
            connection.add(
                db.Feedback(sid="S001", idem="legacy-00001", digest=digest, content=old_receipt)
            )
        self.assertEqual("FB-LEGACY", self.get("/lessons/L001")["roster"][0]["receipt"]["id"])
        items = self.get("/students/S001/timeline", "homeroom")["items"]
        event = next(item for item in items if item["source_id"] == "FB-LEGACY")
        self.assertEqual(event["raw_note"], LEGACY["raw"])
        self.assertEqual(event["observations"], LEGACY["observations"])
        self.assertIsNone(event["internal_evidence"])

    def test_parallel_different_keys(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda n: self.submit(key=f"parallel-{n}").status_code, range(2)))
        self.assertEqual(sorted(codes), [200, 409])

    def test_parallel_same_key(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.submit(), range(2)))
        self.assertEqual([r.status_code for r in responses], [200, 200])
        self.assertEqual(responses[0].json(), responses[1].json())


if __name__ == "__main__":
    unittest.main()
