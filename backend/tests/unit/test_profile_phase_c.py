import unittest
from unittest.mock import patch

from student_learning_system.integrations import llm_client
from student_learning_system.services.profile_phase_c_service import (
    SECTIONS,
    aggregate_scores,
    generate_report,
    summary_view,
)


class TestProfilePhaseC(unittest.TestCase):
    def test_baseline_priority_zero_and_latest_exam_tie_breaker(self):
        profile = {"id": "S123", "subjects": ["数学", "英语"]}
        baseline = {"subject_ability": {"数学": {"recent_score": "0", "max_score": 100}}}
        draft = {
            "subject_ability": {
                "subjects": {
                    "数学": {"recent_score": 50, "target_score": 75, "target_full_score": 120}
                }
            }
        }
        exams = [
            dict(
                subject="数学",
                exam_date="2026-10-01",
                exam_id=key,
                title=key,
                score=score,
                full_score=150,
            )
            for key, score in (("B", 100), ("A", 110))
        ]
        score_items = aggregate_scores(profile, [baseline, draft], exams).items
        self.assertEqual(["数学"], [item.subject for item in score_items])
        math = score_items[0]
        self.assertEqual(
            (0, 100, 75, 120, 100, 150, "B"),
            (
                math.baseline_score,
                math.baseline_full_score,
                math.target_score,
                math.target_full_score,
                math.latest_score,
                math.latest_full_score,
                math.latest_exam_title,
            ),
        )
        self.assertNotIn("英语", [item.subject for item in score_items])

    def test_staleness_detects_timestamp_change_even_if_total_is_unchanged(self):
        saved = dict(
            summary_text="待复核",
            mode="mock_fallback",
            generated_by="H1",
            generated_at="2026-11-16T11:00:00+08:00",
            source_record_count=2,
            source_latest_at="2026-11-16T10:00:00+08:00",
        )
        view = summary_view("S123", saved, (2, "2026-11-16T11:30:00+08:00", 1))
        self.assertTrue(view.is_stale)
        self.assertEqual(1, view.new_records_since_generated)

    def test_malformed_report_output_yields_exactly_seven_fallback_sections(self):
        data = dict(
            diagnostics=[],
            scores={"items": []},
            classroom=[],
            packages=[],
            initial_parent_goals={"core_needs": "建立学习信心", "assessment": None},
        )
        with patch.object(llm_client, "generate_text", return_value=("{}", "llm")):
            report = generate_report(data)
        self.assertEqual("mock_fallback", report["mode"])
        self.assertEqual(
            list(SECTIONS), [(section["key"], section["title"]) for section in report["sections"]]
        )
        self.assertIn("建立学习信心", report["report_markdown"])
        self.assertIn("阶段休整", report["report_markdown"])
