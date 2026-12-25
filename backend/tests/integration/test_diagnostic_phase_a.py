import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from student_learning_system import main
from student_learning_system.agents.diagnosis import service as diagnosis_service
from student_learning_system.agents.diagnosis.schemas import EnrollmentDiagnosisOutput
from student_learning_system.integrations import llm_client, llm_gateway
from student_learning_system.models import entities as db
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from tests.integration.test_enrollment import ENROLLMENT, STUDENTS
from tests.integration.test_paper_reports import pdf_input
from tests.support.mysql_database import isolated_database
from tests.support.paper_report import sample_extraction

CATALOG = "/api/v1/catalog/legacy-assessment"
PAYLOAD = {
    "questionnaire": {"habits": {"preview": "经常预习", "review": "定期复习", "homework": "认真完成",
                                     "class": "比较专注", "errorbook": "偶尔整理", "summary": "考前总结"},
                      "parent_expectations": "提升稳定性"},
    "subject_ability": {
        "subjects": [
            {
                "subject_id": "junior-math",
                "recent_score": 81,
                "max_score": 100,
                "target_score": 95,
                "knowledge_self_assessment": {"方程": "掌握一般"},
            }
        ],
        "entrance_papers": [
            {"subject_id": "junior-math", "filename": "卷一.txt", "text": "第3题待复核"}
        ],
    },
    "habits_personality": {"answers": {"1": "B", "2": "B", "3": "D", "4": "B", "5": "B", "6": "B", "7": "C", "8": "D"}},
}


class TestDiagnosticPhaseAApi(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def enroll(self):
        response = self.client.post(
            STUDENTS,
            json=ENROLLMENT | {"campus": "外校区"},
            headers={"Idempotency-Key": "phase-a-enroll", "X-Demo-Role": "owner"},
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        return f"{STUDENTS}/{response.json()['id']}"

    def test_catalog_and_draft_report_history_are_isolated_and_read_only(self):
        catalog = self.client.get(CATALOG).json()
        self.assertEqual(19, len(catalog["subjects"]))
        self.assertNotIn("gradeGroups", str(catalog))
        self.assertTrue(
            self.client.get(CATALOG, params={"subject_id": "junior-math"}).json()["subject"][
                "gradeGroups"
            ]
        )
        self.assertEqual(
            422, self.client.get(CATALOG, headers={"X-Demo-Role": "teacher"}).status_code
        )
        endpoint = self.enroll()
        assessment = endpoint + "/assessments"
        self.assertEqual(200, self.client.put(assessment + "/draft", json=PAYLOAD).status_code)
        response = self.client.post(assessment + "/diagnostic-report")
        self.assertEqual(200, response.status_code, response.text)
        report = response.json()
        self.assertEqual("mock_fallback", report["mode"])
        self.assertEqual("yellow", report["personality_color"])
        self.assertEqual(8, len(report["radar_scores"]))
        self.assertEqual(7, report["report_html"].count('<section id="module-'))
        for label in ("81.0%", "方程", "掌握一般（1 项", "交叉验证", "7.6", "<rect", "<polygon"):
            self.assertIn(label, report["report_html"])
        self.assertTrue(report["preview_images"])
        self.assertTrue(report["pdf_available"])
        history = assessment + "/diagnostic-reports"
        detail = history + "/" + report["id"]
        with patch.object(llm_client, "generate_text") as generate:
            self.assertEqual([report], self.client.get(history).json())
            self.assertEqual(report, self.client.get(detail).json())
            self.assertEqual(
                404,
                self.client.get(
                    f"{STUDENTS}/S001/assessments/diagnostic-reports/{report['id']}"
                ).status_code,
            )
            for route in (history, detail):
                self.assertEqual(
                    403,
                    self.client.get(route, headers={"X-Demo-Role": "campus_manager"}).status_code,
                )
            self.assertEqual(
                403,
                self.client.post(
                    assessment + "/diagnostic-report", headers={"X-Demo-Role": "campus_manager"}
                ).status_code,
            )
            generate.assert_not_called()
        events = self.client.get(endpoint + "/timeline").json()["items"]
        event = next(item for item in events if item["source_id"] == report["id"])
        self.assertEqual(report["summary_excerpt"], event["summary"])
        self.assertNotIn("report_html", event)

    def test_new_student_draft_and_completed_html_summary(self):
        with patch.object(llm_client, "generate_text") as generate:
            response = self.client.post(
                STUDENTS, json=ENROLLMENT | {"name": "测试数据三", "next_followup_date": "2026-11-25"},
                headers={"Idempotency-Key": "enrollment-test-three"},
            )
            self.assertEqual(200, response.status_code, response.text)
            student_id = response.json()["id"]
            path = f"{STUDENTS}/{student_id}"
            self.assertEqual("not_started", self.client.get(path).json()["assessment_status"])
            self.assertIsNone(self.client.get(path + "/assessments").json()["draft"])
            self.assertFalse(self.client.get(path + "/ai-summary").json()["exists"])
            self.assertEqual(422, self.client.post(path + "/ai-summary").status_code)
            generate.assert_not_called()
            self.assertEqual(200, self.client.put(path + "/assessments/draft", json=PAYLOAD).status_code)
            self.assertEqual("draft", self.client.get(path).json()["assessment_status"])
            self.assertFalse(self.client.get(path + "/ai-summary").json()["exists"])
            generate.assert_not_called()
            with patch.object(llm_gateway, "call_json", return_value=(sample_extraction(), "llm")) as extract:
                uploaded = self.client.post(path + "/assessments/paper-analysis", json={
                    "subject": "数学", "source_name": "三模原卷", "pdf_base64": pdf_input(),
                    "wrong_notes": "110/150，错题 8、18、19",
                })
            self.assertEqual(200, uploaded.status_code, uploaded.text)
            self.assertEqual("PaperExtraction", extract.call_args.args[3].__name__)
            parsed = uploaded.json()
            self.assertFalse(parsed["pdf_available"])
            self.assertIsNone(parsed["report_json"])
            self.assertEqual({"8", "18", "19"}, {item["q_no"] for item in parsed["analysis_json"]["focus_items"] if item["is_wrong_marked"]})
            self.assertIn("19 questions", uploaded.json()["paper_text"])
            with patch.object(llm_gateway, "call_json", return_value=(sample_extraction(), "llm")):
                other = self.client.post(path + "/assessments/paper-analysis", json={
                    "subject": "数学", "source_name": "另一份历史试卷", "paper_text": "19 questions",
                    "wrong_notes": "90/150",
                })
            self.assertEqual(200, other.status_code, other.text)
            self.assertEqual("draft", self.client.get(path).json()["assessment_status"])
            self.assertFalse(self.client.get(path + "/ai-summary").json()["exists"])
            content = dict(
                headline="数学入学基线81/100，目标95分。",
                stage_tag="初三",
                strengths=[],
                weak_points=["方程"],
                teaching_advice="结合错题加强方程练习。",
            )
            generate.return_value = json.dumps(content, ensure_ascii=False), "llm"
            def model_report(agent, prompt, payload, schema, **kwargs):
                self.assertEqual("diagnosis", agent)
                self.assertIs(EnrollmentDiagnosisOutput, schema)
                self.assertEqual([parsed["id"]], [item["id"] for item in payload["baseline_papers"]])
                self.assertEqual(8, len([item for item in payload["personality_answers"] if item["selected"]]))
                self.assertEqual(6, len(payload["habits"]))
                report = diagnosis_service.fallback(payload).model_dump()
                return schema.model_validate(report | {"overview_summary": content}), "llm"

            with patch.object(llm_gateway, "call_json", side_effect=model_report):
                submitted = self.client.post(path + "/assessments/diagnostic-report",
                    json={"subject_ability": {"entrance_papers": [{"analysis_id": parsed["id"]}]}},
                    headers={"Idempotency-Key": "enrollment-test-three-report"})
            self.assertEqual(200, submitted.status_code, submitted.text)
            report = submitted.json()
            self.assertIn("<!DOCTYPE html>", report["html_content"])
            self.assertIn("@page", report["html_content"])
            self.assertEqual(report["report_html"], report["html_content"])
            generate.assert_not_called()
            self.assertEqual(7, report["html_content"].count('<section id="module-'))
            for label in ("三模原卷", "单次样本 110/150", "第 17 题", "关键分水岭题", "第 19 题",
                          "kp-tag", "八维学习力评分明细（已答 8 / 8 题）", "7.6", "73.3%"):
                self.assertIn(label, report["html_content"])
            self.assertEqual(6, report["html_content"].count("<polygon"))
            self.assertNotIn("另一份历史试卷", report["html_content"])
            self.assertIn('width="322.7"', report["html_content"])
            self.assertTrue(report["pdf_available"])
            detail = self.client.get(path).json()
            self.assertEqual("completed", detail["assessment_status"])
            self.assertEqual("提升稳定性", detail["core_needs"])
            self.assertIn("经常预习", detail["habit_changes"])
            self.assertTrue(detail["habits_updated_at"])
            scores = self.client.get(path + "/score-overview").json()["items"]
            self.assertEqual((81, 100, 95), tuple(scores[0][key] for key in (
                "baseline_score", "baseline_full_score", "target_score")))
            self.assertEqual((110, 150), (scores[0]["latest_score"], scores[0]["latest_full_score"]))
            self.assertEqual("enrollment_paper", scores[0]["latest_score_source"])
            summary = self.client.get(path + "/ai-summary").json()
            self.assertEqual(report["id"], summary["source_report_id"])
            self.assertEqual("基于入学测评报告生成", summary["summary"]["source_label"])
            self.assertEqual(content, {key: summary["summary"][key] for key in content})
            self.assertEqual(200, self.client.post(path + "/ai-summary").status_code)
            payload = generate.call_args.args[1]
            for field in ("diagnostic_inputs", "archived_classroom", "scores.items", "null"):
                self.assertNotIn(field, payload)
            self.assertIn("提升稳定性", payload)
            self.assertEqual(204, self.client.delete(path + "/ai-summary").status_code)
            self.assertFalse(self.client.get(path + "/ai-summary").json()["exists"])
        with Session(get_engine(self.database)) as session:
            row = session.get(db.EnrollmentReport, report["id"])
            self.assertEqual(report["html_content"], row.html_content)
            self.assertEqual(student_id, row.student_id)

    def test_consultation_fallback_persistence_and_permissions(self):
        endpoint = self.enroll() + "/consultation"
        self.assertEqual("consulting", self.client.get(endpoint).json()["enrollment_status"])
        self.assertEqual(
            "enrolled", self.client.get(STUDENTS + "/S001/consultation").json()["enrollment_status"]
        )
        body = {
            "course_recommendations": ["每周错题复盘"],
            "notes": "面谈前准备",
            "open_questions": [],
        }
        response = self.client.put(endpoint, json=body | {"enrollment_status": "trialed"})
        self.assertEqual(200, response.status_code, response.text)
        response = self.client.post(
            endpoint + "/advice", json={"followup_note": "家长关注计算稳定性"}
        )
        self.assertEqual(200, response.status_code, response.text)
        advice = response.json()
        self.assertEqual("post_trial", advice["scenario"])
        self.assertEqual("mock_fallback", advice["mode"])
        for phrase in (
            "现状共识",
            "目标共识",
            "需求共识",
            "必要共识",
            "价值共识",
            "成交共识",
            "每周错题复盘",
            "计算稳定性",
        ):
            self.assertIn(phrase, advice["advice_text"])
        updated = self.client.put(endpoint, json=body | {"notes": "旧调用未传新增字段"}).json()
        self.assertEqual(advice["advice_text"], updated["advice_text"])
        self.assertEqual(advice["generated_at"], updated["advice_generated_at"])
        self.assertEqual("trial", updated["enrollment_status"])
        forbidden = {"X-Demo-Role": "campus_manager"}
        with patch.object(llm_client, "generate_text") as generate:
            self.assertEqual(
                403, self.client.post(endpoint + "/advice", headers=forbidden).status_code
            )
            self.assertEqual(403, self.client.get(endpoint, headers=forbidden).status_code)
            self.assertEqual(
                403, self.client.put(endpoint, json=body, headers=forbidden).status_code
            )
            generate.assert_not_called()

    def test_additive_migration_from_0002_is_idempotent(self):
        engine = get_engine(self.database)
        url = STUDENTS + "/S001/consultation"
        response = self.client.put(
            url,
            json={"course_recommendations": ["旧方案"], "notes": "旧记录", "open_questions": []},
        )
        self.assertEqual(200, response.status_code, response.text)
        with Session(engine) as session, session.begin():
            for revision in schema.REVISIONS[2:]:
                session.delete(session.get(db.SchemaRevision, revision))
        db.PaperAnalysisReport.__table__.drop(engine)
        db.EnrollmentReport.__table__.drop(engine)
        db.DiagnosticReport.__table__.drop(engine)
        schema._ddl(
            engine,
            "ALTER TABLE consultations DROP COLUMN advice_text, DROP COLUMN advice_scenario, DROP COLUMN advice_mode, DROP COLUMN advice_generated_at, DROP COLUMN enrollment_status",
        )
        before = set(inspect(engine).get_table_names())
        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        self.assertEqual(
            before | {"diagnostic_reports", "paper_analysis_reports", "enrollment_reports"},
            set(inspect(engine).get_table_names()),
        )
        record = self.client.get(url).json()
        self.assertEqual("旧记录", record["notes"])
        self.assertEqual("enrolled", record["enrollment_status"])
        self.assertIsNone(record["advice_text"])
