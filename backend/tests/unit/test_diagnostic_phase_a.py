import unittest
from unittest.mock import patch

import httpx

from student_learning_system.integrations import llm_client
from student_learning_system.models.diagnostic import LegacyAssessmentCatalog
from student_learning_system.services import diagnostic_service as diagnostic


class TestDiagnosticPhaseA(unittest.TestCase):
    def test_original_resource_integrity(self):
        catalog = diagnostic.CATALOG
        self.assertEqual(
            (19, 6, 8), tuple(len(catalog[key]) for key in ("subjects", "habits", "personality"))
        )
        self.assertEqual(
            set(catalog["subjects"]), {item["subjectId"] for item in catalog["subjects"].values()}
        )
        for subject_id, subject in catalog["subjects"].items():
            LegacyAssessmentCatalog.model_validate(diagnostic.catalog(subject_id))
            self.assertTrue(all(group["points"] for group in subject["gradeGroups"]))
        self.assertTrue(
            all(
                {choice["type"] for choice in question["choices"]} == set(diagnostic.COLORS)
                for question in catalog["personality"]
            )
        )
        self.assertIn("六层共识", diagnostic.PROMPTS["SCRIPT_SYS"])
        self.assertIn("模块7", diagnostic.PROMPTS["ASSESS_SYS"])

    def test_colors_ties_follow_question_order_and_radar_is_bounded(self):
        answers = {"2": "A", "1": "B", "3": "?", "5": "blue", "8": "D", "9": "B"}
        color, counts, hint = diagnostic.personality_summary(answers)
        self.assertEqual("yellow", color)
        self.assertEqual(dict(red=1, yellow=1, blue=1, green=1), counts)
        self.assertEqual(diagnostic.COLORS[color]["tip"], hint)
        high = diagnostic.radar_scores(answers, {"preview": "坚持预习"})
        low = diagnostic.radar_scores(answers, {"preview": "从不预习"})
        self.assertEqual(diagnostic.RADAR, tuple(high))
        self.assertEqual(high, low)
        self.assertEqual(4.0, high[diagnostic.RADAR[0]])
        self.assertTrue(all(0 <= value <= 5 for value in high.values()))
        self.assertEqual({}, diagnostic.radar_scores({}, {}))

    def test_svg_and_model_markup_are_safe(self):
        from student_learning_system.agents.diagnosis import service as diagnosis_service
        from student_learning_system.services import report_renderer

        profile = {"name": "<img>", "subjects": ["数学"]}
        assessment = {
            "subject_ability": {
                "subjects": [{"subject": "数学", "recent_score": 72, "max_score": 100}]
            },
            "habits_personality": {"answers": {"1": "A"}},
        }
        base, _ = diagnosis_service.generate(profile, assessment, "2026-12-21T10:00:00+08:00")
        structured = base["report_json"]
        structured["module1_cover"]["report_title"] = (
            '<p onclick="bad()">分析</p><script>bad()</script><img src="https://example.invalid/x">'
        )
        html = report_renderer.render_report_v3(
            profile, assessment, "2026-12-21T10:00:00+08:00", structured
        )
        self.assertEqual(7, html.count('<section id="module-'))
        self.assertEqual(2, html.count("<svg"))
        self.assertEqual(6, html.count("<polygon"))
        self.assertIn("72.0%", html)
        self.assertIn("&lt;img&gt;", html)
        self.assertIn("&lt;script&gt;bad()&lt;/script&gt;", html)
        for value in ("<script", "<img", "javascript:"):
            self.assertNotIn(value, html)
        self.assertEqual(
            {}, diagnostic.sanitize_sections('<section id="module-1">partial</section>')
        )

    def test_text_gateway_falls_back_for_missing_key_timeout_and_malformed_output(self):
        with (
            patch.object(
                llm_client, "_settings", return_value=("http://example.invalid", "", "model")
            ),
            patch.object(httpx, "post") as post,
        ):
            self.assertEqual((None, "mock_fallback"), llm_client.generate_text("system", "user"))
            post.assert_not_called()
        with (
            patch.object(
                llm_client,
                "_settings",
                return_value=("http://example.invalid", "test-only", "model"),
            ),
            patch.object(httpx, "post") as post,
        ):
            post.side_effect = httpx.ReadTimeout("test timeout")
            self.assertEqual((None, "mock_fallback"), llm_client.generate_text("system", "user"))
            post.side_effect = None
            post.return_value.json.return_value = {"choices": [{"message": {"content": []}}]}
            self.assertEqual((None, "mock_fallback"), llm_client.generate_text("system", "user"))
            post.return_value.json.return_value = {"choices": [{"message": {"content": " ok "}}]}
            self.assertEqual(("ok", "llm"), llm_client.generate_text("system", "user"))
