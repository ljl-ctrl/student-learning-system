import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from pydantic import ValidationError

from student_learning_system.agents.diagnosis import context, prompt, service
from student_learning_system.agents.diagnosis.schemas import DiagnosisAgentOutput
from student_learning_system.services import report_pdf_service, report_renderer

PROFILE = {"id": "S013", "name": "测试数据一", "grade": "高三", "school": "市第一中学", "subjects": ["数学"]}
ASSESSMENT = {
    "questionnaire": {"habits": {"preview": "偶尔预习", "review": "定期复习"}, "parent_core_needs": "冲刺 128+"},
    "habits_personality": {"personality_answers": {"1": "C", "2": "D", "3": "C"}, "note": "稳健严谨"},
    "subject_ability": {
        "subjects": [
            {
                "subject_id": "senior-math",
                "subject_name": "高中数学",
                "recent_score": 110,
                "recent_total": 150,
                "usual_score": 112,
                "expected_score": 128,
                "class_rank": "18/48",
                "trend": "中位持平",
                "mastery_points": [{"id": "g2-sx-4", "status": "掌握不理想"}],
                "sheet_ctrl": {"done120": "不能做完", "other": ["粗心错误"]},
                "sheet_train": {"amount": "每周 2~3 份"},
                "sheet_note": "最后三大题时间偏紧",
            }
        ]
    },
}


class TestDiagnosisV3(unittest.TestCase):
    def test_prompt_and_schema_forbid_teacher_brief(self):
        self.assertIn("ASSESS_SYS", dir(prompt))
        self.assertIn("module3_paper_summary", prompt.SYSTEM_PROMPT)
        self.assertIn("严禁输出 `teacher_brief`", prompt.SYSTEM_PROMPT)
        self.assertIn("待核验", prompt.SYSTEM_PROMPT)
        result, _ = service.generate(PROFILE, ASSESSMENT, "2026-12-22")
        self.assertNotIn("teacher_brief", result["report_json"])
        with self.assertRaises(ValidationError):
            DiagnosisAgentOutput.model_validate(result["report_json"] | {"teacher_brief": {}})

    def test_context_passes_sheet_tags_and_personality_details(self):
        payload = context.build(PROFILE, ASSESSMENT, [])
        subject = payload["assessment"]["subject_ability"]["subjects"][0]
        self.assertEqual({"done120": "不能做完", "other": ["粗心错误"]}, subject["sheet_ctrl"])
        self.assertEqual({"amount": "每周 2~3 份"}, subject["sheet_train"])
        self.assertEqual("最后三大题时间偏紧", subject["sheet_note"])
        self.assertTrue(any(item["selected"] == "C" for item in payload["personality_answers"]))

    def test_rich_text_latex_conversion_and_xss_safety(self):
        rendered = report_renderer.format_rich_text(
            r"<script>alert(1)</script> 满足 $a \le 0$，斜率 $k_1 + k_2 = \frac{a}{b}$ 且 $\sqrt{x^2}$"
        )
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertNotIn("$", rendered)
        self.assertIn("<mo>≤</mo>", rendered)
        self.assertIn("<msub><mi>k</mi><mn>1</mn></msub>", rendered)
        self.assertIn("<mfrac>", rendered)
        self.assertIn("<msqrt>", rendered)
        self.assertIn("<msup>", rendered)
        bare = report_renderer.format_rich_text(
            r"f(xy)=y^2f(x)+x^2f(y)，P_{m+2}，|AF2|，k1+k2，\frac{x_1^2}{\sqrt{a+b}}，sheet_train"
        )
        self.assertEqual(4, bare.count("<msub>"))
        self.assertIn("<msubsup>", bare)
        self.assertIn("<mfrac>", bare)
        self.assertIn("<msqrt>", bare)
        self.assertIn("sheet_train", bare)
        for raw in ("y^2", "P_{m+2}", "AF2", "k1+k2", r"\frac"):
            self.assertNotIn(raw, bare)
        self.assertNotIn("<script>", report_renderer.format_rich_text(r"$\text{<script>alert(1)</script>}$"))

    def test_v3_html_svgs_and_no_paper_mode(self):
        result, _ = service.generate(PROFILE, ASSESSMENT, "2026-12-22")
        html = result["report_html"]
        self.assertEqual("v3", result["template_version"])
        self.assertIsNone(result["report_json"]["module3_paper_summary"])
        self.assertEqual(7, html.count('<section id="module-'))
        self.assertEqual(2, html.count("<svg"))
        self.assertIn('viewBox="-80 0 520 310"', html)
        self.assertIn('viewBox="0 0 760 175"', html)
        self.assertIn("#FF6600", html)
        self.assertIn("110 / 150", html)
        self.assertIn("73.3%", html)
        self.assertNotIn("teacher_brief", html)
        self.assertNotIn("cdn.", html.lower())
        pdf_html = report_renderer.render_report_v3(
            PROFILE, ASSESSMENT, "2026-12-22", result["report_json"], for_pdf=True
        )
        self.assertIn(".rp-tools{display:none !important;}", pdf_html)

    def test_pdf_service_path_guard_and_png_rendering(self):
        for bad in ("../escape", "S/1", "a\\b", "", "a b"):
            with self.assertRaises(ValueError):
                report_pdf_service.validate_asset_id(bad)
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"REPORT_STORAGE_DIR": tmp}):
                def fake_browser(html_path: Path, pdf_path: Path) -> bool:
                    with pymupdf.open() as doc:
                        page = doc.new_page()
                        page.insert_text((40, 40), "Test PDF Page 1")
                        page2 = doc.new_page()
                        page2.insert_text((40, 40), "Test PDF Page 2")
                        doc.save(str(pdf_path))
                    return True

                with (
                    patch.object(report_pdf_service, "_playwright_pdf", return_value=False),
                    patch.object(report_pdf_service, "_browser_pdf", side_effect=fake_browser),
                ):
                    assets = report_pdf_service.generate_report_assets("<h1>Hello</h1>", "S013", "DR-TEST-1")
                self.assertTrue(Path(assets["pdf_path"]).exists())
                self.assertEqual(2, len(assets["preview_images"]))
                self.assertTrue((Path(tmp) / "S013" / "DR-TEST-1" / "page_1.png").exists())
                self.assertTrue((Path(tmp) / "S013" / "DR-TEST-1" / "page_2.png").exists())
