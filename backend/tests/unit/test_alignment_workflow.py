import unittest
from copy import deepcopy
from unittest.mock import patch

from student_learning_system.agents.exam_alignment import context, scoring, service, verifier
from student_learning_system.agents.exam_alignment.schemas import (
    ExamAlignmentGenerateInput,
    TargetQuestionInput,
)
from student_learning_system.agents.lesson_summary.schemas import LessonSummaryExtractOutput
from student_learning_system.agents.lesson_summary.validator import validate_extract
from student_learning_system.services.diagnostic_service import normalize_subject_name

RAW = (
    "上半节讲评《内能的利用》，下半节刚开《电流和电路》新课。"
    "预告电压、电阻、欧姆定律。布置教案最后综合练习，下节课讲评。"
)
EXTRACT = {
    "parent_card": {
        "headline": "讲评与新课",
        "covered_points": ["内能的利用", "电流和电路"],
        "homework_note": "教案最后综合练习，下节课讲评",
    },
    "teaching_events": [
        dict(
            chapter="内能的利用",
            teaching_stage="reviewed_consolidated",
            evidence_quote="上半节讲评《内能的利用》",
        ),
        dict(
            chapter="电流和电路",
            teaching_stage="first_taught",
            evidence_quote="下半节刚开《电流和电路》新课",
        ),
        *[
            dict(
                chapter=chapter,
                teaching_stage="preview_mentioned",
                evidence_quote="预告电压、电阻、欧姆定律",
            )
            for chapter in ("电压", "电阻", "欧姆定律")
        ],
    ],
    "homework_status": "assigned_pending_review",
    "homework_related_chapters": ["电流和电路"],
    "next_planned_chapters": ["电压", "电阻", "欧姆定律"],
}


def event(lid="L19", day="2026-12-19", extract=None, subject="初三物理"):
    return dict(
        kind="feedback",
        lesson_id=lid,
        occurred_at=day + "T12:00:00+08:00",
        subject=subject,
        raw_note=RAW,
        lesson_extract=extract or deepcopy(EXTRACT),
    )


def questions():
    return [
        TargetQuestionInput(
            q_no=str(index),
            chapter=chapter,
            kp_name=chapter,
            max_score=maximum,
            got_score=got,
            difficulty=difficulty,
        )
        for index, (chapter, maximum, got, difficulty) in enumerate(
            [
                ("内能的利用", 37, 33, "基础"),
                ("电流和电路", 31, 23, "中档"),
                ("欧姆定律", 32, 5, "压轴"),
            ],
            1,
        )
    ]


class AlignmentWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.events = [event(), event("L21", "2026-12-21")]
        self.lessons = context.filter_lesson_summaries(self.events, "物理", "2026-12-20")
        self.states = context.aggregate_chapter_states(self.lessons)

    def test_lesson_quotes_and_homework(self):
        extract = LessonSummaryExtractOutput.model_validate(EXTRACT)
        needs_review, reasons, checks = validate_extract(extract, RAW)
        self.assertFalse(needs_review, reasons)
        self.assertTrue(all(check.matched for check in checks))
        extract.teaching_events[0].evidence_quote = "已经完全掌握欧姆定律"
        self.assertTrue(validate_extract(extract, RAW)[0])
        extract = LessonSummaryExtractOutput.model_validate(EXTRACT)
        extract.parent_card.homework_note = "作业未交"
        self.assertTrue(validate_extract(extract, RAW)[0])

    def test_context_whitelist_cutoff_and_highest_stage(self):
        self.assertEqual(["L19"], [lesson["lesson_id"] for lesson in self.lessons])
        lower = deepcopy(EXTRACT)
        lower["teaching_events"][0]["teaching_stage"] = "first_taught"
        lessons = context.filter_lesson_summaries(
            [*self.events, event("L20", "2026-12-20", lower), event("M", subject="数学")],
            "物理",
            "2026-12-20",
        )
        self.assertEqual(["L19", "L20"], [lesson["lesson_id"] for lesson in lessons])
        states = context.aggregate_chapter_states(lessons)
        self.assertEqual("reviewed_consolidated", states["内能的利用"]["highest_stage"])
        self.assertEqual("L19", states["内能的利用"]["lesson_id"])
        self.assertEqual("first_taught", states["电流和电路"]["highest_stage"])
        self.assertEqual("preview_mentioned", states["欧姆定律"]["highest_stage"])
        payload = context.build_whitelist_payload(
            target_paper={"questions": [], "learning_plan": "禁止"},
            lesson_summaries=lessons,
            profile_snapshot={"overview_summary": "概述", "other": "禁止"},
        )
        self.assertEqual(
            {"target_paper", "lesson_summaries", "profile_snapshot", "selected_materials", "advisor_note"},
            set(payload),
        )
        self.assertNotIn("learning_plan", payload["target_paper"])
        self.assertNotIn("other", payload["profile_snapshot"])

    def test_exact_scores(self):
        score, rows, chapters = scoring.reconcile(
            questions(),
            score_mode="per_question_scores",
            chapter_states=self.states,
            total_score=100,
            got_score=61,
        )
        self.assertEqual(
            (37, 31, 32), (score.reviewed_total, score.just_taught_total, score.not_taught_total)
        )
        self.assertEqual(
            (33, 23, 5), (score.reviewed_got, score.just_taught_got, score.not_taught_got)
        )
        self.assertEqual(
            (4, 8, 27), (score.reviewed_lost, score.just_taught_lost, score.not_taught_lost)
        )
        self.assertEqual((100, 61, 39), (score.total_score, score.got_score, score.lost_score))
        self.assertEqual(82.4, score.adjusted_score)
        self.assertEqual(69.2, score.not_taught_lost_share)
        self.assertEqual(
            ["reviewed_lost", "just_taught", "not_taught"], [row.stage for row in rows]
        )
        self.assertEqual(100, sum(row.max_score for row in chapters))
        self.assertEqual(100, sum(row["max_score"] for row in score.difficulty_breakdown))
        self.assertEqual(61, sum(row["got_score"] for row in score.type_breakdown))
        for total, got in [(99, 61), (100, 62)]:
            with self.assertRaises(scoring.AlignmentScoreError):
                scoring.reconcile(
                    questions(),
                    score_mode="per_question_scores",
                    chapter_states=self.states,
                    total_score=total,
                    got_score=got,
                )

    def test_wrong_ids_only(self):
        score, rows, chapters = scoring.reconcile(
            questions(),
            score_mode="wrong_ids_only",
            chapter_states=self.states,
            total_score=100,
            got_score=61,
            wrong_q_nos=["1", "3"],
        )
        self.assertEqual(61, score.got_score)
        self.assertIsNone(score.adjusted_score)
        self.assertIsNone(score.not_taught_lost_share)
        self.assertEqual(
            [1, 0, 1], [row["wrong_question_count"] for row in score.wrong_ids_summary]
        )
        self.assertEqual(
            [["1"], [], ["3"]], [row["wrong_q_nos"] for row in score.wrong_ids_summary]
        )
        for row in [*rows, *chapters]:
            self.assertIsNone(row.got_score)
            self.assertIsNone(row.lost_score)
        for row in [*score.type_breakdown, *score.difficulty_breakdown]:
            self.assertIsNone(row["got_score"])
            self.assertIsNone(row["lost_score"])
            self.assertIsNone(row["score_rate"])

    def test_verifier_and_staff_stripping(self):
        body = dict(
            exam_date="2026-12-20",
            parent_lead="循序巩固",
            highlighted_lesson_id="L19",
            highlighted_quotes=[dict(lesson_id="L19", quote="上半节讲评内能的利用", tag="ok")],
            staff_wechat_copy="机构无责",
            staff_verify_checklist=["内部核对"],
        )
        self.assertEqual((True, []), verifier.verify_output(body, self.lessons))
        for field, value in [
            ("highlighted_lesson_id", "unknown"),
            ("highlighted_quotes", [dict(lesson_id="L19", quote="已经完全掌握", tag="ok")]),
            ("parent_lead", "家长没盯"),
            ("parent_lead", "2026-12-30 开课"),
            ("parent_lead", "第 4 讲开课"),
            ("parent_lead", "<b>课堂</b>"),
        ]:
            self.assertFalse(verifier.verify_output({**body, field: value}, self.lessons)[0], field)
        clean = verifier.strip_staff_fields(body)
        self.assertNotIn("staff_wechat_copy", clean)
        self.assertNotIn("staff_verify_checklist", clean)
        self.assertIn("staff_wechat_copy", body)

    def test_service_fallback_and_whitelist(self):
        body = ExamAlignmentGenerateInput(
            subject="物理",
            exam_date="2026-12-20",
            questions=questions(),
            total_score=100,
            got_score=61,
        )
        with patch.object(
            service.llm_gateway, "call_json", return_value=(None, "mock_fallback")
        ) as call:
            result = service.generate(
                body,
                student_name="小禾",
                grade="初三",
                feedback_events=self.events,
                target_paper={"unrelated_paper": "禁止"},
                strict=True,
            )
        self.assertTrue(result.verified_ok, result.verification_issues)
        self.assertEqual(82.4, result.score_summary.adjusted_score)
        self.assertEqual("L19", result.highlighted_lesson["lesson_id"])
        self.assertEqual(RAW, result.highlighted_lesson["raw_text"])
        self.assertEqual(
            {"target_paper", "lesson_summaries", "profile_snapshot", "selected_materials", "advisor_note"},
            set(call.call_args.args[2]),
        )
        self.assertEqual("reasoning", call.call_args.kwargs["tier"])
        self.assertTrue(call.call_args.kwargs["strict"])

    def test_subject_normalization(self):
        self.assertEqual(normalize_subject_name("数学"), normalize_subject_name("高中数学"))
        self.assertEqual(normalize_subject_name("物理"), normalize_subject_name("初三物理"))

    def test_coarse_lesson_topic_matches_detailed_paper_chapter(self):
        lesson = event(
            "ELLIPSE",
            "2026-12-19",
            {
                **deepcopy(EXTRACT),
                "teaching_events": [
                    {
                        "chapter": "椭圆参数方程与常见考法",
                        "teaching_stage": "reviewed_consolidated",
                        "evidence_quote": "复习椭圆参数方程与常见考法",
                    }
                ],
            },
            subject="数学",
        )
        lessons = context.filter_lesson_summaries([lesson], "数学", "2026-12-20")
        states = context.aggregate_chapter_states(lessons)
        group, state = context.resolve_question_stage(
            "选择性必修第一册 · 圆锥曲线的方程", states
        )
        self.assertEqual("reviewed", group)
        self.assertEqual("ELLIPSE", state["lesson_id"])

    def test_renderer_layout_highlights_and_parent_purity(self):
        from student_learning_system.services import exam_alignment_renderer

        body = ExamAlignmentGenerateInput(
            subject="物理",
            exam_date="2026-12-20",
            questions=questions(),
            total_score=100,
            got_score=61,
        )
        with patch.object(
            service.llm_gateway, "call_json", return_value=(None, "mock_fallback")
        ):
            out = service.generate(
                body,
                student_name="林子航",
                grade="初三",
                feedback_events=[
                    {
                        "kind": "feedback",
                        "lesson_id": "L19",
                        "occurred_at": "2026-12-19",
                        "subject": "物理",
                        "raw_note": RAW + "<script>alert(1)</script>",
                        "lesson_extract": deepcopy(EXTRACT),
                    }
                ],
                target_paper={"archived_data": {"subject": "物理", "total_score": 100}},
            )
        out = out.model_copy(
            update={
                "staff_wechat_copy": "内部专属微信话术XYZ",
                "staff_verify_checklist": ["内部核对清单ABC"],
            }
        )
        parent_html = exam_alignment_renderer.render_exam_alignment(out, include_staff=False)
        self.assertNotIn("内部专属微信话术XYZ", parent_html)
        self.assertNotIn("内部核对清单ABC", parent_html)
        self.assertNotIn("staff-box", parent_html)
        self.assertNotIn("<script>alert(1)</script>", parent_html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", parent_html)
        self.assertIn("给家长的一句先看结论", parent_html)
        self.assertIn("老师想对家长说", parent_html)
        self.assertIn("剔除未授 · 折算分", parent_html)
        self.assertIn("82.4 / 100", parent_html)
        # Verify two-column chapter SVG maintains a non-overlapping gutter (col0 width 168, col1 x=192)
        self.assertIn('width="168"', parent_html)
        self.assertIn('x="192"', parent_html)
        self.assertIn('<span class="hl-ok">', parent_html)

        staff_html = exam_alignment_renderer.render_exam_alignment(out, include_staff=True)
        self.assertIn("内部专属微信话术XYZ", staff_html)
        self.assertIn("内部核对清单ABC", staff_html)

    def test_new_schema_previous_homework_and_highlight_selection(self):
        long_raw = (
            "一、上课内容\n"
            "1、上半节课先对上节课布置的《内能的利用》课后练习进行了批改和讲评，巩固了热机效率。\n"
            "2、下半节课开始学习《电流和电路》专题教案，讲解了电路状态与电流表读数方法。\n"
            "二、课堂表现\n"
            "1、学生对热学掌握扎实，值得表扬。\n"
            "2、刚学电学碰到开关较多时熟练度还不够，偶尔会漏看条件。\n"
            "三、课后作业\n"
            "1、独立完成《电流和电路》教案最后的综合练习题，下节课一起批改讲评。"
        )
        events = [
            {
                "kind": "feedback",
                "lesson_id": "L-1205",
                "occurred_at": "2026-12-05",
                "subject": "物理",
                "raw_note": "讲解《内能》分子热运动。",
                "lesson_extract": {
                    "teaching_events": [
                        {
                            "chapter": "内能",
                            "kp_names": ["分子热运动"],
                            "teaching_stage": "reviewed_consolidated",
                            "evidence_quote": "讲解《内能》分子热运动",
                        }
                    ],
                    "student_risk_signals": [],
                    "homework_status": "reviewed_in_class",
                    "homework_related_chapters": [],
                    "next_planned_chapters": [],
                },
            },
            {
                "kind": "feedback",
                "lesson_id": "L-1219",
                "occurred_at": "2026-12-19",
                "subject": "物理",
                "raw_note": long_raw,
                "lesson_extract": {
                    "meta": {"topic_label": "内能的利用 & 电流和电路"},
                    "one_line_summary": "热学巩固与电学入门",
                    "knowledge_mastery": {
                        "mastered_or_improved": [],
                        "understood_basic": [],
                        "weak_or_unstable": [
                            {
                                "point": "电流和电路",
                                "gap": "2、刚学电学碰到开关较多时熟练度还不够，偶尔会漏看条件",
                                "trigger": "开关较多",
                            }
                        ],
                        "taught_unverified": [
                            {"point": "电流和电路", "note": "已讲，待独立练习验收"}
                        ],
                    },
                    "learning_signals": {"habit_risks": []},
                    "loop_tracking": {
                        "previous_homework_status": "not_mentioned",
                        "previous_homework_note": "1、上半节课先对上节课布置的《内能的利用》课后练习进行了批改和讲评，巩固了热机效率；1、学生对热学掌握扎实，值得表扬",
                        "assigned_homework": [
                            "1、独立完成《电流和电路》教案最后的综合练习题，下节课一起批改讲评"
                        ],
                        "next_lesson_checkpoints": [],
                    },
                },
            },
        ]
        lessons = context.filter_lesson_summaries(events, "物理", "2026-12-21")
        states = context.aggregate_chapter_states(lessons)
        group, state = context.resolve_question_stage("内能的利用", states)
        self.assertEqual("reviewed", group)
        self.assertEqual("L-1219", state["lesson_id"])
        # taught_unverified synthetic note must NOT leak as a classroom quote
        l19 = next(item for item in lessons if item["lesson_id"] == "L-1219")
        quotes = [ev["evidence_quote"] for ev in l19["extract"]["teaching_events"]]
        self.assertNotIn("已讲，待独立练习验收", quotes)

        from student_learning_system.services import exam_alignment_renderer

        body = ExamAlignmentGenerateInput(
            subject="物理",
            exam_date="2026-12-21",
            questions=[
                TargetQuestionInput(q_no="1", chapter="内能", kp_name="内能", max_score=12, got_score=12),
                TargetQuestionInput(q_no="2", chapter="内能的利用", kp_name="热机效率", max_score=25, got_score=21),
                TargetQuestionInput(q_no="3", chapter="电流和电路", kp_name="开关与电流表", max_score=31, got_score=23),
                TargetQuestionInput(q_no="4", chapter="欧姆定律", kp_name="欧姆定律", max_score=32, got_score=5),
            ],
            total_score=100,
            got_score=61,
        )
        with patch.object(
            service.llm_gateway, "call_json", return_value=(None, "mock_fallback")
        ):
            out = service.generate(
                body,
                student_name="林子航",
                grade="初三",
                feedback_events=events,
                target_paper={"archived_data": {"subject": "物理", "total_score": 100}},
            )
        self.assertEqual("L-1219", out.highlighted_lesson_id)
        html = exam_alignment_renderer.render_exam_alignment(out, include_staff=False)
        self.assertIn('<span class="hl-ok">', html)
        self.assertIn('<span class="hl-jt">', html)
        self.assertIn('<span class="hl-hw">', html)


if __name__ == "__main__":
    unittest.main()
