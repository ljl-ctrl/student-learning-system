import base64
import json
import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import pymupdf

from student_learning_system.agents.diagnosis import context, service
from student_learning_system.integrations.llm_gateway import LLMGatewayError
from student_learning_system.models.diagnostic import DiagnosticInput
from student_learning_system.models.paper_analysis import PaperAnalysisInput
from student_learning_system.repositories import domain_store as domain
from student_learning_system.services import diagnostic_service as diagnostic
from student_learning_system.services.pdf_processor import extract_pdf_pages
from student_learning_system.services.profile_phase_c_service import aggregate_scores

PROFILE = dict(id="S013", name="学生", grade="高二", school="学校", subjects=["数学"])
ASSESSMENT = {
    "questionnaire": {"habits": {"preview": "经常"}, "parent_core_needs": "提高稳定性"},
    "habits_personality": {"personality_answers": {"1": "A"}, "habits": {"review": "经常"}},
    "habits": {"class": "认真"},
    "subject_ability": {
        "subjects": [
            {
                "subject_name": "高中数学",
                "recent_total": 150,
                "baseline_score": 110,
                "usual_score": 115,
                "expected_score": 128,
                "class_rank": "12/40",
                "mastery_points": [
                    {"id": "g2-sx-4", "status": "掌握较好"},
                    {"id": "g3-sx-3", "status": "掌握一般"},
                ],
            }
        ]
    },
}


class TestS013Regressions(unittest.TestCase):
    def test_gateway_error_http_mapping(self):
        with patch.dict(os.environ, {"LEARNING_DEMO_SKIP_DOTENV": "1"}):
            from student_learning_system import main
        for reason, status in (("ReadTimeout", 504), ("truncated", 502), ("ValidationError", 502)):
            error = LLMGatewayError("diagnosis", "reasoning", "error", reason, "脱敏原因", 90000)
            # The handler completes without I/O. Running the coroutine directly
            # avoids Windows sandbox socketpair creation by the event loop.
            with self.assertRaises(StopIteration) as completed:
                main.llm_error(None, error).send(None)
            response = completed.exception.value
            self.assertEqual(status, response.status_code)
            self.assertEqual("脱敏原因", json.loads(response.body)["message"])

    def test_aliases_and_seven_modules(self):
        row = diagnostic.subject_rows(PROFILE, ASSESSMENT["subject_ability"])[0]
        self.assertEqual("高中数学", row["display_subject"])
        self.assertEqual("数学", row["subject_key"])
        self.assertEqual("高中数学", diagnostic.normalize_subject_name("数学", ["高中数学"]))
        self.assertEqual(
            (150, 110, 115, 128, "12/40"),
            tuple(
                row[key]
                for key in (
                    "max_score",
                    "recent_score",
                    "usual_score",
                    "target_score",
                    "rank",
                )
            ),
        )
        self.assertEqual(
            {"立体几何初步": "掌握较好", "圆锥曲线的方程": "掌握一般"},
            row["knowledge_self_assessment"],
        )
        payload = context.build(PROFILE, ASSESSMENT, [])
        self.assertEqual(1, sum(payload["metrics"]["personality_counts"].values()))
        self.assertEqual(3, len(payload["assessment"]["habits_personality"]["habits"]))
        self.assertEqual("提高稳定性", payload["assessment"]["parent_goals"]["core_needs"])
        self.assertIn("圆锥曲线", str(payload["assessment"]))
        with patch.dict(os.environ, {"LLM_API_KEY": "", "LLM_REASONING_API_KEY": ""}):
            report, _ = service.generate(PROFILE, ASSESSMENT, "2026-12-22", strict=True)
        html = report["report_html"]
        self.assertEqual(7, html.count('<section id="module-'))
        self.assertNotIn("teacher_brief", report["report_json"])
        self.assertIn("模块 2 ｜ 整体概览", html)
        self.assertIn("模块 3 ｜ 试卷总评", html)
        self.assertIn("模块 4 ｜ 学科深度诊断", html)
        self.assertIn("模块 5 ｜ 试卷深度分析", html)
        self.assertIn("模块 6 ｜ 交叉验证与核心归因", html)
        self.assertIn("模块 7 ｜ 个性化提升方案", html)
        self.assertIn("未上传原卷", html)
        self.assertIn("圆锥曲线", html)
        self.assertNotIn("待核验", html)
        overview = aggregate_scores(
            PROFILE,
            [ASSESSMENT],
            [
                {
                    "subject": "高中数学",
                    "exam_date": "2026-12-22",
                    "exam_id": "E",
                    "score": 120,
                    "full_score": 150,
                    "title": "月考",
                }
            ],
        )
        self.assertEqual(1, len(overview.items))
        item = overview.items[0]
        self.assertEqual(
            (110, 150, 120, 128, 150),
            (
                item.baseline_score,
                item.baseline_full_score,
                item.latest_score,
                item.target_score,
                item.target_full_score,
            ),
        )

    def test_pdf_images_and_text(self):
        with pymupdf.open() as doc:
            for index in range(9):
                doc.new_page().insert_text((40, 40), f"Page {index + 1}")
            pdf = doc.tobytes()
        result = extract_pdf_pages(pdf, dpi=100)
        self.assertEqual((9, 9), (result["page_count"], result["used_pages"]))
        self.assertEqual([], result["warnings"])
        self.assertIn("Page 8", result["paper_text"])
        self.assertIn("Page 9", result["paper_text"])
        image = result["images"][0].split(",")[1]
        pixmap = pymupdf.Pixmap(base64.b64decode(image))
        self.assertGreater(pixmap.height, 2000)
        long_text = "手工补录" + "甲" * 35000
        tiny_img = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff").decode()
        body = PaperAnalysisInput(
            subject="数学",
            paper_text=long_text,
            wrong_notes="错题" * 5000,
            images=[tiny_img] * 10,
            pdf_base64=base64.b64encode(pdf).decode(),
        )
        self.assertNotIn("pdf_base64", body.model_dump())
        self.assertEqual(len(long_text), len(body.paper_text))
        self.assertEqual(10, len(body.images))
        with patch.dict(os.environ, {"LEARNING_DEMO_SKIP_DOTENV": "1"}):
            from student_learning_system import main
        prepared, warnings = main.prepare_pdf(body)
        self.assertEqual(9, len(prepared.images))
        self.assertIn("手工补录", prepared.paper_text)
        self.assertIn("Page 9", prepared.paper_text)
        self.assertEqual([], warnings)
        with self.assertRaises(ValueError):
            extract_pdf_pages(b"invalid")

    def test_core_needs_backfill_in_report_transaction(self):
        with patch.dict(os.environ, {"LEARNING_DEMO_SKIP_DOTENV": "1"}):
            from student_learning_system import main

        @contextmanager
        def connect(*args, **kwargs):
            yield "transaction"

        profile = PROFILE | {"stage": "assessed", "core_needs": None}
        with (
            patch.object(domain, "connect", side_effect=connect),
            patch.object(main, "require_student", return_value=profile),
            patch.object(domain, "assessment", return_value=None),
            patch.object(context, "baseline_papers", return_value=[]),
            patch.object(service, "generate", return_value=({"report_html": "<html>报告</html>", "mode": "llm"}, {})),
            patch.object(main.report_pdf_service, "generate_report_assets", return_value={}),
            patch.object(main.phase_c, "generate_summary", return_value=("{}", "llm")),
            patch.object(main.phase_c_store, "source_stats", return_value=(1, None, 0)),
            patch.object(main.phase_c_store, "save_summary"),
            patch.object(domain, "put_diagnostic_report", return_value={}),
            patch.object(domain, "update_student_profile") as update,
            patch.object(main.DiagnosticReportView, "model_validate"),
        ):
            body = DiagnosticInput(questionnaire={"parent_core_needs": "提高稳定性"})
            main.create_diagnostic_report("S013", "homeroom", body)
            update.assert_called_once_with("transaction", "S013", {"core_needs": "提高稳定性"})
            update.reset_mock()
            profile["core_needs"] = "已有诉求"
            main.create_diagnostic_report("S013", "homeroom", body)
            update.assert_called_once_with("transaction", "S013", {"core_needs": "提高稳定性"})
