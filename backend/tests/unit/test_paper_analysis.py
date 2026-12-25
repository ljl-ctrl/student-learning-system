import unittest
from datetime import date
from unittest.mock import patch

from student_learning_system.agents.paper_analysis import prompt as paper_prompt
from student_learning_system.agents.paper_analysis import service as paper_agent
from student_learning_system.agents.paper_analysis.scoring import (
    PaperError,
    reconcile,
    wrong_questions,
)
from student_learning_system.integrations import llm_gateway
from student_learning_system.models.paper_analysis import PaperAnalysisInput
from student_learning_system.services import paper_analysis_service as service
from student_learning_system.services.catalog_exam_service import Exam
from tests.support.paper_report import sample_report


class TestPaperAnalysis(unittest.TestCase):
    def test_paper_contract_and_no_fallback(self):
        for heading in (
            "paper_kpi",
            "knowledge_distribution",
            "paper_evaluation",
            "error_focus",
            "teaching_suggestions",
            "archive_meta",
        ):
            self.assertIn(heading, paper_prompt.SYSTEM_PROMPT)
        with (
            patch.object(llm_gateway, "call_json", return_value=(None, "mock_fallback")),
            self.assertRaises(PaperError),
        ):
            paper_agent.generate(PaperAnalysisInput(subject="数学"), {"exam_type": "mock"}, "初二")

    def test_teacher_marks_and_total_validation(self):
        for note in (
            "110/150，错题 8、18、19",
            "实得110分，总分150，第8、18、19题错了",
            "110／150，第8题、18题、19题错了",
        ):
            self.assertEqual({"8", "18", "19"}, wrong_questions(note))
            body = PaperAnalysisInput(subject="数学", wrong_notes=note)
            result = reconcile(sample_report(), body, "高二")
            self.assertEqual(73.3, result.paper_kpi.score_rate)
            self.assertEqual(40, result.archive_meta.lost_score)
            self.assertTrue(
                all(x.got_score is None for x in result.knowledge_distribution.module_breakdown)
            )
            self.assertEqual(
                150, sum(x.score for x in result.knowledge_distribution.question_types)
            )
        bad = sample_report()
        bad.knowledge_distribution.items[0].score = 10
        with self.assertRaisesRegex(PaperError, "逐题分值合计"):
            reconcile(bad, body, "高二")
        pure = reconcile(
            sample_report(),
            PaperAnalysisInput(subject="数学", paper_text="求 1/100 的倒数"),
            "高二",
        )
        self.assertIsNone(pure.paper_kpi.got_score)
        self.assertTrue(all(x.status is None for x in pure.knowledge_distribution.items))

    def test_fixed_june_window_covers_a_july_exam(self):
        exam = Exam(
            id="JULY",
            title="期末",
            exam_type="final_2",
            exam_date="2027-07-05",
            academic_year="2026-2027",
            grade="初二",
            subjects=["数学"],
            status="upcoming",
        )
        self.assertFalse(service._triggered(exam, date(2027, 5, 31), 6))
        self.assertTrue(service._triggered(exam, date(2027, 6, 1), 6))
        self.assertTrue(service._triggered(exam, date(2027, 7, 1), 6))
