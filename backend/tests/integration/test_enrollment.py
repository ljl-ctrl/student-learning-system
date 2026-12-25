import hashlib
import json
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from student_learning_system import main
from student_learning_system.integrations import llm_client
from student_learning_system.services.assessment_service import TITLES
from tests.support.mysql_database import isolated_database

STUDENTS = "/api/v1/students"
HOMEROOM = {"X-Demo-Role": "homeroom"}
ENROLLMENT = dict(
    name="小兰（演示）",
    school="测试中学",
    grade="初一",
    campus="演示校区",
    guardian_name="周女士",
    guardian_phone="00000000001",
    owner="周班主任",
    consultant="朱顾问",
    gender="女",
    subjects=["数学"],
)
DATA = dict(
    questionnaire={"经历": "已学习有理数"},
    subject_ability={"数学": {"initial_level": "负数减法易错", "独立作答正确": 0}},
    habits_personality={"observation": "独立尝试后提问"},
    parent_goals={"core_request": "巩固负数运算", "target": "独立完成基础题"},
)


class TestEnrollment(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json()["code"], code)
        self.assertTrue(response.json()["request_id"])

    def enroll(self, key="enrollment-1", role=HOMEROOM, **changes):
        return self.client.post(
            STUDENTS, json={**ENROLLMENT, **changes}, headers={**role, "Idempotency-Key": key}
        )

    def archive(self, student_url, key="archive-1", role=HOMEROOM, **body):
        return self.client.post(
            student_url + "/assessments/archive",
            json=body,
            headers={**role, "Idempotency-Key": key},
        )

    def new_assessment(self):
        response = self.enroll()
        self.assertEqual(response.status_code, 200, response.text)
        student_url = STUDENTS + "/" + response.json()["id"]
        draft = self.client.put(student_url + "/assessments/draft", headers=HOMEROOM, json=DATA)
        self.assertEqual(draft.status_code, 200, draft.text)
        return student_url

    def test_duplicates_and_enrollment_idempotency(self):
        seeded_ids = [item["id"] for item in self.client.get(STUDENTS).json()["items"]]
        self.assert_error(self.enroll(role={"X-Demo-Role": "teacher"}), 422, "INVALID_INPUT")
        for headers in (HOMEROOM, {**HOMEROOM, "Idempotency-Key": "bad key"}):
            self.assert_error(
                self.client.post(STUDENTS, json=ENROLLMENT, headers=headers), 422, "INVALID_INPUT"
            )
        created = self.enroll()
        self.assertEqual(created.status_code, 200, created.text)
        detail = created.json()
        self.assertEqual(detail["id"], f"S{int(seeded_ids[-1][1:]) + 1:03d}")
        self.assertEqual(detail["status"], "consulting")
        self.assertIs(detail["has_baseline"], False)
        self.assertEqual(detail["guardian_phone"], ENROLLMENT["guardian_phone"])
        self.assertEqual(self.enroll().json(), detail)
        self.assert_error(self.enroll(name="另一个名字"), 409, "KEY_REUSED")
        self.assert_error(
            self.archive(STUDENTS + "/" + detail["id"], key="enrollment-1"), 409, "KEY_REUSED"
        )
        self.assert_error(self.enroll(key="enrollment-2"), 409, "DUPLICATE_STUDENT")
        allowed = self.enroll(key="enrollment-2", name="小兰的兄弟", allow_duplicate=True)
        self.assertEqual(allowed.status_code, 200, allowed.text)
        self.assertEqual(allowed.json()["id"], f"S{int(detail['id'][1:]) + 1:03d}")
        url = STUDENTS + "/check-duplicate"
        exact = self.client.get(url, params={"phone": ENROLLMENT["guardian_phone"]}).json()
        self.assertIs(exact["has_exact_match"], True)
        self.assertEqual(
            [(item["id"], item["match_type"]) for item in exact["matches"]],
            [(detail["id"], "exact"), (allowed.json()["id"], "exact")],
        )
        self.assertTrue(all(item["status"] == "consulting" for item in exact["matches"]))
        possible = self.client.get(url, params={"name": "小禾"}).json()
        self.assertIs(possible["has_possible_match"], True)
        self.assertIs(possible["has_exact_match"], False)
        self.assertEqual(
            [(item["id"], item["match_type"], item["status"]) for item in possible["matches"]],
            [("S001", "possible", "enrolled")],
        )
        self.assertEqual(
            self.client.get(url, params={"name": "无匹配姓名", "phone": "000"}).json(),
            dict(matches=[], has_exact_match=False, has_possible_match=False),
        )
        items = self.client.get(STUDENTS).json()["items"]
        self.assertEqual(
            [item["id"] for item in items], seeded_ids + [detail["id"], allowed.json()["id"]]
        )
        enrolled = next(item for item in items if item["id"] == detail["id"])
        self.assertEqual(enrolled["consultant"], ENROLLMENT["consultant"])

    def test_seed_and_progressive_draft(self):
        url = STUDENTS + "/S004/assessments"
        seeded = self.client.get(url).json()
        self.assertEqual(seeded["status"], "consulting")
        self.assertEqual(seeded["draft"]["status"], "draft")
        self.assertTrue(seeded["draft"]["subject_ability"]["数学"])
        self.assertIsNone(seeded["baseline_snapshot"])
        self.assertEqual(self.client.get(STUDENTS + "/S004").json()["grade"], "初一")
        self.assert_error(
            self.client.put(url + "/draft", json=DATA, headers={"X-Demo-Role": "teacher"}),
            422,
            "INVALID_INPUT",
        )
        update = self.client.put(
            url + "/draft",
            headers=HOMEROOM,
            json={"subject_ability": {"数学": {"复核": "两道基础题"}}},
        )
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(update.json()["questionnaire"], seeded["draft"]["questionnaire"])
        self.assertEqual(
            update.json()["subject_ability"]["数学"],
            {**seeded["draft"]["subject_ability"]["数学"], "复核": "两道基础题"},
        )

    def test_reports_fallback_is_grounded_and_does_not_write(self):
        student_url = self.new_assessment()
        url = student_url + "/assessments"
        before = self.client.get(url).json()
        with patch.object(llm_client.httpx, "post") as post:
            first = self.client.post(url + "/generate-reports")
            second = self.client.post(url + "/generate-reports", headers=HOMEROOM)
        post.assert_not_called()
        result = first.json()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(result["reports"], second.json()["reports"])
        self.assertEqual(result["mode"], "mock_fallback")
        self.assertIs(result["needs_human_confirm"], True)
        self.assertEqual({key: row["title"] for key, row in result["reports"].items()}, TITLES)
        self.assertIn("负数减法易错", result["reports"]["weakness_analysis"]["summary"])
        self.assertIn("独立作答正确：0", result["reports"]["weakness_analysis"]["summary"])
        self.assertIn("巩固负数运算", result["reports"]["parent_goals_record"]["summary"])
        self.assertIn(
            "仅辅助教学沟通，可后续更新", result["reports"]["teaching_suggestion"]["disclaimer"]
        )
        override = self.client.post(
            url + "/generate-reports", json={"parent_goals": {"target": "分数应用题"}}
        ).json()
        self.assertIn("分数应用题", override["reports"]["parent_goals_record"]["summary"])
        self.assertEqual(self.client.get(url).json(), before)

    def test_mocked_llm_success_and_failures(self):
        student_url = self.new_assessment()
        url = student_url + "/assessments/generate-reports"
        content = {
            key: dict(title=title, summary="按输入分析负数运算", key_points=["复核负数减法"])
            for key, title in TITLES.items()
        }
        request = httpx.Request("POST", "https://example.test/v1/chat/completions")
        response = httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]},
        )
        with patch.dict(
            os.environ,
            {
                "LLM_API_KEY": "synthetic-test-token",
                "LLM_BASE_URL": "https://example.test/v1/",
                "LLM_MODEL": "test-model",
            },
        ):
            self.assertEqual(
                llm_client.get_llm_status(),
                dict(configured=True, mode="llm", model="test-model", base_url_host="example.test"),
            )
            with patch.object(llm_client.httpx, "post", return_value=response) as post:
                result = self.client.post(url).json()
            self.assertEqual(result["mode"], "llm")
            self.assertEqual(
                result["reports"]["weakness_analysis"]["summary"], "按输入分析负数运算"
            )
            self.assertEqual(post.call_args.args, ("https://example.test/v1/chat/completions",))
            self.assertEqual(post.call_args.kwargs["timeout"], 8.0)
            payload = json.loads(post.call_args.kwargs["json"]["messages"][1]["content"])
            self.assertNotIn("guardian_phone", payload["student"])
            for mock_args in (
                {"side_effect": httpx.ReadTimeout("synthetic-test-token")},
                {"return_value": httpx.Response(503, request=request)},
                {
                    "return_value": httpx.Response(
                        200,
                        request=request,
                        json={"choices": [{"message": {"content": '{"weakness_analysis":{}}'}}]},
                    )
                },
            ):
                with (
                    patch.object(llm_client.httpx, "post", **mock_args),
                    self.assertLogs(
                        "student_learning_system.integrations.llm_client", "WARNING"
                    ) as logs,
                ):
                    self.assertEqual(self.client.post(url).json()["mode"], "mock_fallback")
                self.assertNotIn("synthetic-test-token", "\n".join(logs.output))

    def test_archive_timeline_hash_and_dynamic_habits(self):
        student_url = self.new_assessment()
        student_id = student_url.rsplit("/", 1)[-1]
        self.assert_error(self.client.get(student_url + "/baseline"), 404, "BASELINE_NOT_FOUND")
        self.assert_error(
            self.archive(student_url, role={"X-Demo-Role": "teacher"}), 422, "INVALID_INPUT"
        )
        archived = self.archive(student_url)
        self.assertEqual(archived.status_code, 200, archived.text)
        result = archived.json()
        snapshot = result["baseline_snapshot"]
        serialized = json.dumps(
            {key: value for key, value in snapshot.items() if key != "snapshot_hash"},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        self.assertEqual(snapshot["snapshot_hash"], hashlib.sha256(serialized).hexdigest())
        self.assertEqual(snapshot["student"]["status"], "consulting")
        self.assertEqual(snapshot["assessment"], DATA)
        self.assertEqual(snapshot["frozen_by"], "H1")
        self.assertEqual(set(snapshot["reports"]), set(TITLES))
        self.assertEqual(result["assessment"]["status"], "archived")
        self.assertEqual(result["mode"], "mock_fallback")
        self.assertEqual(self.archive(student_url).json(), result)
        self.assert_error(
            self.archive(student_url, key="archive-2"), 409, "BASELINE_ALREADY_FROZEN"
        )
        self.assert_error(
            self.archive(student_url, questionnaire={"其他": "不同"}), 409, "KEY_REUSED"
        )
        detail = self.client.get(student_url).json()
        self.assertEqual(detail["status"], "assessed")
        self.assertIs(detail["has_baseline"], True)
        (event,) = self.client.get(student_url + "/timeline").json()["items"]
        self.assertEqual(event["kind"], "assessment")
        self.assertEqual(event["source_id"], result["assessment"]["id"])
        self.assertEqual(
            event["summary"], snapshot["reports"]["comprehensive_diagnosis"]["summary"]
        )
        self.assertEqual(set(event["report_refs"]), set(TITLES))
        update = self.client.patch(
            student_url + "/habits", json={"habits_personality": {"observation": "现在先列步骤"}}
        )
        self.assertEqual(update.status_code, 200, update.text)
        self.assertIs(update.json()["baseline_unchanged"], True)
        current = self.client.get(student_url + "/assessments").json()
        self.assertEqual(current["current_habits_personality"], {"note": "现在先列步骤"})
        self.assertIsNone(current["draft"])
        self.assertEqual(current["archived"], [result["assessment"]])
        self.assertEqual(current["baseline_snapshot"], snapshot)
        self.assertEqual(self.client.get(student_url + "/baseline").json(), snapshot)
        with main.domain.connect(self.db, write=True) as connection:
            for mutation, params in (
                ("UPDATE baseline_snapshots SET snapshot = '{}'", ()),
                ("DELETE FROM baseline_snapshots", ()),
                ("REPLACE INTO baseline_snapshots VALUES (%s, '{}')", (student_id,)),
            ):
                with self.assertRaisesRegex(DBAPIError, "baseline is immutable"):
                    connection.connection().exec_driver_sql(mutation, params)

    def test_incomplete_archive_and_persistence_with_confirmed_reports(self):
        created = self.enroll().json()
        student_url = STUDENTS + "/" + created["id"]
        self.assert_error(
            self.archive(student_url, questionnaire={"经历": "有理数"}), 422, "INVALID_INPUT"
        )
        self.assertEqual(self.client.get(student_url).json()["status"], "consulting")
        with TestClient(main.app) as writer:
            response = writer.post(student_url + "/assessments/generate-reports", json=DATA)
            reports = response.json()["reports"]
            reports["teaching_suggestion"]["summary"] = "班主任确认：先用数轴复核负数减法。"
            with patch.object(main, "generate_reports") as generate:
                archived = writer.post(
                    student_url + "/assessments/archive",
                    json={**DATA, "reports": reports},
                    headers={**HOMEROOM, "Idempotency-Key": "archive-1"},
                )
            generate.assert_not_called()
            self.assertEqual(archived.status_code, 200, archived.text)
        with TestClient(main.app) as restarted:
            self.assertEqual(restarted.get(student_url).json()["status"], "assessed")
            frozen = restarted.get(student_url + "/baseline").json()
            self.assertEqual(frozen, archived.json()["baseline_snapshot"])
            self.assertEqual(frozen["reports"], reports)
            self.assertEqual(
                restarted.post(
                    STUDENTS,
                    json=ENROLLMENT,
                    headers={**HOMEROOM, "Idempotency-Key": "enrollment-1"},
                ).json(),
                created,
            )


if __name__ == "__main__":
    unittest.main()
