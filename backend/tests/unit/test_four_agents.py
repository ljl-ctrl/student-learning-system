import json
import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import httpx
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from student_learning_system.agents.class_feedback import prompt as feedback_prompt
from student_learning_system.agents.class_feedback import service as feedback
from student_learning_system.agents.class_feedback.schemas import FeedbackDraftInput, ParentCard
from student_learning_system.agents.diagnosis import prompt as diagnosis_prompt
from student_learning_system.agents.diagnosis import service as diagnosis
from student_learning_system.agents.diagnosis.schemas import DiagnosisAgentOutput
from student_learning_system.agents.paper_analysis import prompt as paper_prompt
from student_learning_system.agents.paper_analysis import service as paper
from student_learning_system.agents.paper_analysis.scoring import PaperError
from student_learning_system.agents.paper_compare_attribution import context as compare_context
from student_learning_system.agents.paper_compare_attribution import prompt as compare_prompt
from student_learning_system.agents.paper_compare_attribution import service as compare
from student_learning_system.agents.paper_compare_attribution.schemas import PaperCompareInput
from student_learning_system.integrations import llm_gateway
from student_learning_system.models import entities as db
from student_learning_system.models.diagnostic import DiagnosticReportView
from student_learning_system.models.paper_analysis import PaperAnalysis, PaperAnalysisInput
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import schema
from student_learning_system.services import diagnostic_service
from student_learning_system.services.paper_analysis_service import cell
from tests.support.paper_report import sample_report

STAMP = "2026-12-21T09:00:00+08:00"
PROFILE = dict(name="小禾", grade="初二", subjects=["数学"])
ASSESSMENT = dict(
    subject_ability=dict(subjects=[dict(subject="数学", recent_score=72, max_score=100)]),
    habits_personality=dict(answers={"1": "A", "2": "B"}),
)
EXAM = dict(exam_type="monthly", title="月考")
IMAGE = "data:image/png;base64,YQ=="


def compare_payload():
    return dict(
        subject="数学",
        compared_exams=[
            dict(
                analysis_id="A",
                exam_id="E1",
                title="第一次",
                exam_date="2026-10-01",
                score=60,
                full_score=100,
                difficulty=2.0,
            ),
            dict(
                analysis_id="B",
                exam_id="E2",
                title="第二次",
                exam_date="2026-11-01",
                score=70,
                full_score=100,
                difficulty=3.0,
            ),
        ],
        evidence_refs=[],
    )


class TestFourAgents(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"LLM_DISABLE_DB_LOG": "1"}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def test_independent_prompts_and_gateway_only(self):
        modules = [diagnosis_prompt, paper_prompt, feedback_prompt, compare_prompt]
        for module in modules:
            folder = Path(module.__file__).parent
            for name in ("prompt.py", "schemas.py", "context.py", "service.py"):
                self.assertTrue((folder / name).is_file())
                self.assertNotIn("httpx", (folder / name).read_text(encoding="utf-8"))
            for other in modules:
                if other is not module:
                    self.assertNotIn(other.SYSTEM_PROMPT, module.SYSTEM_PROMPT)

    def test_diagnosis_metrics_and_strict_output(self):
        result, personality = diagnosis.generate(PROFILE, ASSESSMENT, STAMP)
        self.assertEqual("mock_fallback", result["mode"])
        self.assertEqual("draft", result["status"])
        self.assertIs(result["is_baseline"], True)
        self.assertIn("72.0%", result["report_html"])
        self.assertEqual(2, result["report_html"].count("<svg"))
        answers = ASSESSMENT["habits_personality"]["answers"]
        self.assertEqual(
            diagnostic_service.personality_summary(answers)[1], personality["personality_counts"]
        )
        self.assertEqual(diagnostic_service.radar_scores(answers, {}), result["radar_scores"])
        self.assertNotIn("teacher_brief", result["report_json"])
        with self.assertRaises(ValidationError):
            DiagnosisAgentOutput.model_validate(result["report_json"] | {"teacher_brief": {}})
        with self.assertRaises(ValidationError):
            DiagnosisAgentOutput.model_validate(
                result["report_json"] | {"report_html": "<script/>"}
            )
        invalid = DiagnosisAgentOutput.model_validate(result["report_json"])
        invalid.module1_cover.report_title = "<script>bad()</script>"
        with patch.object(llm_gateway, "call_json", return_value=(invalid, "llm")):
            safe, _ = diagnosis.generate(PROFILE, ASSESSMENT, STAMP)
        self.assertNotIn("<script>", safe["report_html"])
        self.assertEqual("mock_fallback", safe["mode"])

    def test_paper_images_and_no_vision_fallback(self):
        for images in (
            ["data:image/gif;base64,YQ=="],
            ["data:image/png;base64,invalid!"],
        ):
            with self.assertRaises(ValidationError):
                PaperAnalysisInput(subject="数学", images=images)
        large_img = "data:image/png;base64," + "YWFh" * (4 * 1024**2 // 3 + 1)
        self.assertEqual(9, len(PaperAnalysisInput(subject="数学", images=[IMAGE] * 9).images))
        self.assertEqual(1, len(PaperAnalysisInput(subject="数学", images=[large_img]).images))
        body = PaperAnalysisInput(
            subject="数学", stage="baseline", images=[IMAGE], paper_text="文字"
        )
        with patch.object(llm_gateway, "call_json", return_value=(None, "mock_fallback")) as call:
            with self.assertRaises(PaperError):
                paper.generate(body, EXAM, "初二")
        call.assert_called_once()
        self.assertEqual("vision", call.call_args.kwargs["tier"])
        self.assertEqual([IMAGE], call.call_args.kwargs["images"])
        self.assertNotIn("images", call.call_args.args[2]["paper"])
        with self.assertRaises(ValidationError):
            PaperAnalysisInput(subject="数学", stage="unknown")
        with patch.object(llm_gateway, "call_json", return_value=(sample_report(), "llm")):
            result = paper.generate(body, EXAM, "初二")
        self.assertEqual("数学", result["archived_data"]["subject"])
        self.assertIsNone(result["archived_data"]["got_score"])
        self.assertEqual("", result["report_markdown"])

    def test_feedback_dates_and_privacy(self):
        body = FeedbackDraftInput(
            subject="数学",
            raw_note="主动提问。下次复习函数",
            lesson_date="2026-12-21",
            lesson_type="regular",
        )
        draft = feedback.generate(body)
        self.assertEqual("mock_fallback", draft.mode)
        self.assertEqual("draft", draft.status)
        self.assertEqual("regular", draft.lesson_type)
        self.assertEqual(4, len(draft.parent_card.sections))
        self.assertIn("2026-12-21", draft.parent_card.plain_text)
        output = feedback.fallback(body)
        output.parent_card.plain_text = "1999-01-01"
        with patch.object(llm_gateway, "call_json", return_value=(output, "llm")):
            draft = feedback.generate(body)
        self.assertNotIn("1999-01-01", draft.parent_card.plain_text)
        self.assertIn("2026-12-21", draft.parent_card.plain_text)
        with self.assertRaises(ValidationError):
            ParentCard.model_validate(output.parent_card.model_dump() | {"encourage": "课包余额"})
        output.parent_card.encourage = "课包余额"
        with patch.object(llm_gateway, "call_json", return_value=(output, "llm")):
            self.assertEqual("mock_fallback", feedback.generate(body).mode)
        self.assertEqual(
            "regular", FeedbackDraftInput(subject="数学", raw_note="讲函数").lesson_type
        )

    def test_feedback_draft_recovers_from_invalid_provider_json(self):
        body = FeedbackDraftInput(
            subject="物理",
            raw_note="一、上课内容\n识别串联与并联电路。\n二、课堂表现\n主动提问。\n"
            "三、课后作业 📚\n1、独立完成电流表读数练习。",
        )
        response = httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.invalid/chat/completions"),
            json={"choices": [
                {"finish_reason": "stop", "message": {"content": '{"parent_card": {}}'}}
            ]},
        )
        with (
            patch.object(
                llm_gateway,
                "_settings",
                return_value=(("https://example.invalid", "test-key", "test-model"), False),
            ),
            patch.object(llm_gateway, "_db_log_sink") as log,
            patch.object(llm_gateway.httpx, "post", return_value=response),
        ):
            draft = feedback.generate(body, strict=True, fallback_on_invalid_response=True)
            self.assertEqual("ValidationError", log.call_args.args[0]["error_type"])
            with self.assertRaises(llm_gateway.LLMGatewayError):
                feedback.generate(body, strict=True)

        self.assertEqual(("draft", "mock_fallback"), (draft.status, draft.mode))
        self.assertEqual(["识别串联与并联电路"], draft.structured_tags.covered_kps)
        self.assertEqual(["主动提问"], draft.structured_tags.highlights)
        self.assertIn("电流表读数练习", draft.structured_tags.homework_and_status)

    def test_comparison_context_and_evidence(self):
        with self.assertRaises(ValidationError):
            PaperCompareInput(subject="数学", analysis_ids=["A"])
        rows = [
            dict(
                id=exam["analysis_id"],
                subject="数学",
                exam_title=exam["title"],
                archived_data={"difficulty": exam["difficulty"]},
                analysis_json={"images": [IMAGE]},
                **{k: exam[k] for k in ("exam_id", "exam_date", "score", "full_score")},
            )
            for exam in compare_payload()["compared_exams"]
        ]
        source = dict(
            exams={"ongoing_papers": rows},
            plans={"pre_exam_plans": []},
            feedback_events=[
                dict(
                    kind="feedback",
                    source_id="F",
                    occurred_at="2026-10-15",
                    subject="数学",
                    structured_tags={"covered_kps": ["函数"]},
                    raw_note=IMAGE,
                ),
                dict(
                    kind="feedback",
                    source_id="late",
                    occurred_at="2026-11-02",
                    subject="数学",
                    raw_note="考后",
                ),
            ],
        )
        body = PaperCompareInput(subject="数学", analysis_ids=["B", "A"])
        with patch.object(compare_context, "build_student_context", return_value=source):
            payload = compare_context.build(None, "S001", body)
            with self.assertRaises(ValueError):
                compare_context.build(
                    None, "S001", body.model_copy(update={"analysis_ids": ["A", "X"]})
                )
        self.assertEqual(["A", "B"], [row["analysis_id"] for row in payload["compared_exams"]])
        self.assertNotIn("data:image", json.dumps(payload))
        self.assertEqual(["A", "B", "F"], [row["source_id"] for row in payload["evidence_refs"]])
        with patch.object(llm_gateway, "call_json", return_value=(None, "mock_fallback")) as call:
            result, mode = compare.generate(payload)
        self.assertIsNone(call.call_args.kwargs["images"])
        self.assertEqual("reasoning", call.call_args.kwargs["tier"])
        self.assertEqual("mock_fallback", mode)
        self.assertEqual(10, result.difficulty_calibration.raw_score_delta)
        self.assertEqual(1, result.difficulty_calibration.delta_difficulty)
        self.assertEqual(3, len(result.attribution_buckets.model_dump()))
        self.assertTrue(result.reusable_brief_block.next_steps)
        self.assertIsNone(compare.FORBIDDEN.search(result.neutral_summary))
        result.neutral_summary = "机构无责"
        with patch.object(llm_gateway, "call_json", return_value=(result, "llm")):
            safe, mode = compare.generate(payload)
        self.assertEqual("mock_fallback", mode)
        self.assertIsNone(compare.FORBIDDEN.search(safe.neutral_summary))

    def test_all_agents_gateway_exception_fallback(self):
        with (
            patch.dict(os.environ, {"LLM_API_KEY": "test"}),
            patch.object(httpx, "post", side_effect=httpx.ReadTimeout("test")),
        ):
            self.assertEqual(
                "mock_fallback", diagnosis.generate(PROFILE, ASSESSMENT, STAMP)[0]["mode"]
            )
            with self.assertRaises(llm_gateway.LLMGatewayError):
                paper.generate(PaperAnalysisInput(subject="数学"), EXAM, "初二")
            self.assertEqual(
                "mock_fallback",
                feedback.generate(FeedbackDraftInput(subject="数学", raw_note="课堂记录")).mode,
            )
            self.assertEqual("mock_fallback", compare.generate(compare_payload())[1])

    def test_strict_agents_fail_and_log_instead_of_falling_back(self):
        calls = (
            lambda: diagnosis.generate(PROFILE, ASSESSMENT, STAMP, strict=True),
            lambda: paper.generate(
                PaperAnalysisInput(subject="数学", images=[IMAGE], paper_text="文字"),
                EXAM,
                "初二",
                strict=True,
            ),
            lambda: compare.generate(compare_payload(), strict=True),
            lambda: feedback.generate(
                FeedbackDraftInput(subject="数学", raw_note="课堂记录"), strict=True
            ),
        )
        with (
            patch.dict(os.environ, {"LLM_API_KEY": "test-credential"}),
            patch.object(httpx, "post", side_effect=httpx.ReadTimeout("test-credential")) as post,
            patch.object(llm_gateway, "_db_log_sink") as sink,
        ):
            for call in calls:
                with self.assertRaises(llm_gateway.LLMGatewayError) as caught:
                    call()
                self.assertEqual("ReadTimeout", caught.exception.error_type)
                self.assertIn("未设置客户端超时上限", caught.exception.message)
                self.assertNotIn("test-credential", str(caught.exception))
                self.assertNotIn("max_tokens", post.call_args.kwargs["json"])
                self.assertIsNone(post.call_args.kwargs["timeout"])
                self.assertEqual("ReadTimeout", sink.call_args.args[0]["error_type"])
            self.assertEqual(4, post.call_count)
            self.assertEqual(4, sink.call_count)

    def test_orm_confirmation_and_baseline(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        db.Base.metadata.create_all(
            engine,
            tables=[
                db.Student.__table__,
                db.DiagnosticReport.__table__,
                db.EnrollmentReport.__table__,
                db.Exam.__table__,
                db.PaperAnalysisReport.__table__,
                db.PaperComparison.__table__,
                db.StudentEvent.__table__,
            ],
        )
        with Session(engine, info={"write": True}) as session:
            session.add(db.Student(id="S001", status="consulting", profile=domain.encode(PROFILE)))
            result, personality = diagnosis.generate(PROFILE, ASSESSMENT, STAMP)
            draft = domain.put_diagnostic_report(
                session, "S001", result, {"personality": personality}, "teacher", STAMP
            )
            self.assertTrue(DiagnosticReportView.model_validate(draft).is_baseline)
            self.assertEqual("draft", draft["status"])
            confirmed = domain.confirm_diagnostic_report(session, "S001", draft["id"], "reviewer")
            self.assertEqual("confirmed", confirmed["status"])
            self.assertEqual("reviewer", confirmed["confirmed_by"])
            self.assertEqual(
                confirmed, domain.confirm_diagnostic_report(session, "S001", draft["id"], "another")
            )
            body = PaperAnalysisInput(subject="数学", stage="baseline")
            with patch.object(llm_gateway, "call_json", return_value=(sample_report(), "llm")):
                generated = paper.generate(body, EXAM, "初二")
            report = PaperAnalysis(
                **body.model_dump(exclude={"images"}),
                **generated,
                id="PA",
                student_id="S001",
                exam_id=None,
                created_by="teacher",
                created_at=STAMP,
            )
            domain.save_paper_analysis(session, report.model_dump(mode="json"))
            self.assertEqual("baseline", domain.paper_analysis_reports(session, "S001")[0]["stage"])
            self.assertEqual(
                0, cell("数学", {}, domain.paper_analysis_reports(session, "S001")).analysis_count
            )
            self.assertEqual(
                "confirmed",
                domain.confirm_paper_analysis(session, "S001", None, "PA", "reviewer")["status"],
            )
            events = {event["source_id"]: event for event in domain.events(session, "S001")}
            self.assertEqual("生成试卷分析报告（已确认归档）", events["PA"]["text"])
            self.assertEqual("生成学情诊断报告（已确认基线）", events[draft["id"]]["text"])
            self.assertEqual(draft["summary_excerpt"], events[draft["id"]]["summary"])
            old_event = session.get(db.StudentEvent, draft["id"])
            old_event.event = domain.encode(
                events[draft["id"]]
                | {
                    "text": "生成学情诊断报告（待人工确认）",
                }
            )
            session.flush()
            projected = next(
                event
                for event in domain.events(session, "S001")
                if event["source_id"] == draft["id"]
            )
            self.assertEqual("生成学情诊断报告（已确认基线）", projected["text"])
            self.assertEqual(draft["summary_excerpt"], projected["summary"])
            self.assertIn("待人工确认", old_event.event)
            output, mode = compare.generate(compare_payload())
            comparison = domain.save_paper_comparison(
                session, "S001", output.model_dump(mode="json"), mode, "teacher"
            )
            self.assertEqual("draft", comparison["status"])
            self.assertEqual(
                "confirmed",
                domain.confirm_paper_comparison(session, "S001", comparison["id"], "reviewer")[
                    "status"
                ],
            )
            self.assertIsNone(
                domain.confirm_paper_comparison(session, "S002", comparison["id"], "x")
            )
            self.assertEqual(1, len(domain.paper_comparisons(session, "S001", subject="数学")))
        self.assertIn("0011_alignment_workflow", schema.REVISIONS)
        self.assertEqual("0013_enrollment_reports", schema.CURRENT_REVISION)
        self.assertIn(schema.FOUR_AGENTS_REVISION, schema.REVISIONS)
        self.assertIn(schema.REPORT_PDF_ASSETS_REVISION, schema.REVISIONS)

    def test_feedback_draft_does_not_write_and_save_preserves_structured_fields(self):
        with patch.dict(
            os.environ,
            {"LEARNING_DEMO_SKIP_DOTENV": "1", "MYSQL_USER": "test", "MYSQL_DATABASE": "test"},
        ):
            from student_learning_system import main
            from student_learning_system.models.api import FreeFeedback, TimelineEvent

        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        db.Base.metadata.create_all(
            engine,
            tables=[
                db.Student.__table__,
                db.StudentEvent.__table__,
                db.LessonAttendance.__table__,
            ],
        )
        body = FeedbackDraftInput(
            subject="数学", raw_note="讲解函数。主动提问", lesson_date="2026-12-21"
        )
        with Session(engine, info={"write": True}) as session:
            session.add(db.Student(id="S001", status="consulting", profile=domain.encode(PROFILE)))
            session.flush()

            @contextmanager
            def connect(*args, **kwargs):
                yield session

            with (
                patch.object(domain, "connect", side_effect=connect) as connection,
                patch.object(main, "require_student", return_value=PROFILE),
            ):
                draft = main.draft_feedback("S001", body, "homeroom")
                self.assertNotIn("write", connection.call_args.kwargs)
                self.assertEqual([], domain.events(session, "S001", include_demo=False))
            data = FreeFeedback(
                subject=body.subject,
                occurred_on=body.lesson_date,
                raw_note=body.raw_note,
                parent_card=draft.parent_card,
                structured_tags=draft.structured_tags,
            ).model_dump(mode="json")
            saved = TimelineEvent.model_validate(
                main.save_classroom_feedback(session, "S001", data)
            )
            self.assertEqual("confirmed", saved.status)
            self.assertEqual(draft.structured_tags, saved.structured_tags)
            self.assertEqual(draft.parent_card.plain_text, saved.parent_wechat_final)
            self.assertEqual("regular", saved.lesson_type)
            trial = TimelineEvent.model_validate(
                main.save_followup(
                    session,
                    "S001",
                    dict(
                        kind="trial",
                        occurred_on="2026-12-21",
                        content="体验课堂",
                        parent_card=draft.parent_card.model_dump(mode="json"),
                        structured_tags=draft.structured_tags.model_dump(mode="json"),
                    ),
                )
            )
            self.assertEqual("trial", trial.lesson_type)
            self.assertEqual("confirmed", trial.status)
            self.assertEqual("数学", trial.subject)
            self.assertEqual(draft.structured_tags, trial.structured_tags)
