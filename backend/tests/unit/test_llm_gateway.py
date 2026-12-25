import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import httpx
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from student_learning_system.integrations import llm_gateway as gateway
from student_learning_system.models import entities
from student_learning_system.models.feedback import FeedbackDraft, InternalEvidence, ParseInput
from student_learning_system.repositories import domain_store as domain
from student_learning_system.repositories import schema
from student_learning_system.services import feedback_parser, operations_service


class Answer(BaseModel):
    count: int


class TestLLMGateway(unittest.TestCase):
    def setUp(self):
        self.logs = []
        self.env = patch.dict(os.environ, {"LLM_DISABLE_DB_LOG": "1"}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_tier_resolution_partial_overrides_and_redaction(self):
        self.assertEqual("deepseek-flash", gateway.get_llm_status()["model"])
        self.assertFalse(gateway.get_llm_status()["configured"])
        os.environ.update(
            LLM_API_KEY="unit-test-credential",
            LLM_BASE_URL="https://api.deepseek.com/v1",
            LLM_MODEL="shared",
            LLM_FAST_MODEL="fast",
            LLM_REASONING_BASE_URL="https://reason.example.invalid/v1",
            LLM_REASONING_MODEL="reason",
            LLM_REASONING_API_KEY="reason-test-credential",
        )
        statuses = {item["tier"]: item for item in gateway.get_tiers_status()}
        self.assertEqual("fast", statuses["fast_text"]["model"])
        self.assertTrue(statuses["fast_text"]["using_default_fallback"])
        self.assertFalse(statuses["reasoning"]["using_default_fallback"])
        self.assertEqual("reason.example.invalid", statuses["reasoning"]["base_url_host"])
        self.assertEqual("shared", statuses["vision"]["model"])
        self.assertTrue(all(status["configured"] for status in statuses.values()))
        self.assertNotIn("credential", str(statuses))

    def test_unconfigured_records_without_http(self):
        with patch.object(httpx, "post") as post:
            self.assertEqual(
                (None, "mock_fallback"),
                gateway.call_text("agent", "instructions", "materials", log_sink=self.logs.append),
            )
        post.assert_not_called()
        self.assertEqual("unconfigured", self.logs[0]["status"])
        self.assertEqual(1, self.logs[0]["tokens_estimated"])

    def test_text_json_usage_timeout_and_vision(self):
        os.environ["LLM_API_KEY"] = "unit-test-credential"
        os.environ["LLM_VISION_BASE_URL"] = "https://vision.example.invalid/v1"
        with patch.object(httpx, "post") as post:
            response = post.return_value
            response.json.return_value = {
                "choices": [{"message": {"content": '```json\n{"count":2}\n```'}}],
                "usage": {"prompt_tokens": 21, "completion_tokens": 9},
            }
            answer, mode = gateway.call_json(
                "test_agent",
                "instructions",
                {"private": "student note"},
                Answer,
                log_sink=self.logs.append,
            )
            self.assertEqual((Answer(count=2), "llm"), (answer, mode))
            self.assertEqual({"type": "disabled"}, post.call_args.kwargs["json"]["thinking"])
            self.assertEqual(
                (21, 9, 0),
                tuple(
                    self.logs[-1][key]
                    for key in ("prompt_tokens", "completion_tokens", "tokens_estimated")
                ),
            )
            response.json.return_value = {"choices": [{"message": {"content": '{"count":"2"}'}}]}
            self.assertEqual(
                (None, "mock_fallback"),
                gateway.call_json(
                    "test_agent", "instructions", {}, Answer, log_sink=self.logs.append
                ),
            )
            self.assertEqual("error", self.logs[-1]["status"])
            self.assertEqual("ValidationError", self.logs[-1]["error_type"])
            response.json.return_value = {
                "choices": [{"message": {"content": "partial"}, "finish_reason": "length"}]
            }
            self.assertEqual(
                (None, "mock_fallback"),
                gateway.call_text(
                    "test_agent",
                    "instructions",
                    "note",
                    tier="reasoning",
                    log_sink=self.logs.append,
                ),
            )
            self.assertNotIn("thinking", post.call_args.kwargs["json"])
            self.assertEqual("fallback", self.logs[-1]["status"])
            self.assertEqual(1, self.logs[-1]["tokens_estimated"])
            post.side_effect = httpx.ReadTimeout("unit-test-credential student note")
            self.assertEqual(
                (None, "mock_fallback"),
                gateway.call_text(
                    "vision_agent",
                    "instructions",
                    "note",
                    tier="vision",
                    images=["data:image/png;base64,AA=="],
                    log_sink=self.logs.append,
                ),
            )
            self.assertEqual(
                "https://vision.example.invalid/v1/chat/completions", post.call_args.args[0]
            )
            self.assertEqual(
                [
                    {"type": "text", "text": "note"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}},
                ],
                post.call_args.kwargs["json"]["messages"][1]["content"],
            )
            self.assertEqual("error", self.logs[-1]["status"])
            self.assertEqual("ReadTimeout", self.logs[-1]["error_type"])
            post.side_effect = None
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "unsupported image",
                request=httpx.Request("POST", "https://example.invalid"),
                response=httpx.Response(400),
            )
            self.assertEqual(
                (None, "mock_fallback"),
                gateway.call_text(
                    "vision_agent",
                    "instructions",
                    "note",
                    tier="vision",
                    images=["data:image/png;base64,AA=="],
                    log_sink=self.logs.append,
                ),
            )
            self.assertEqual("HTTPStatusError", self.logs[-1]["error_type"])
        self.assertEqual(5, len(self.logs))
        self.assertNotIn("student note", str(self.logs))
        self.assertNotIn("credential", str(self.logs))
        self.assertTrue(all(row["latency_ms"] >= 0 for row in self.logs))

    def test_sink_failure_and_status_db_failure(self):
        with self.assertLogs(gateway.logger, "WARNING") as warnings:
            result = gateway.call_text(
                "agent", "prompt", "note", log_sink=lambda record: self.fail("secret")
            )
        self.assertEqual((None, "mock_fallback"), result)
        self.assertNotIn("secret", str(warnings.output))
        with patch.object(domain, "connect", side_effect=RuntimeError("secret")):
            status = operations_service.integration_status("unavailable").model_dump()
        self.assertEqual(3, len(status["tiers"]))
        self.assertEqual(domain.empty_llm_usage_summary(), status["usage_summary"])
        self.assertEqual("mock_fallback", status["llm_status"]["mode"])

    def test_strict_json_errors_and_default_limits(self):
        os.environ["LLM_API_KEY"] = "unit-test-credential"
        with patch.object(httpx, "post") as post:
            for content, finish, error in (
                ("partial", "length", "truncated"),
                ('{"count":"2"}', "stop", "ValidationError"),
                ('{"count":2}', "stop", "invalid_output"),
            ):
                post.return_value.json.return_value = {
                    "choices": [{"message": {"content": content}, "finish_reason": finish}]
                }
                with self.assertRaises(gateway.LLMGatewayError) as caught:
                    gateway.call_json(
                        "test",
                        "prompt",
                        {},
                        Answer,
                        tier="vision",
                        strict=True,
                        log_sink=self.logs.append,
                        validate_output=lambda _: False,
                    )
                self.assertEqual(error, caught.exception.error_type)
                self.assertEqual(error, self.logs[-1]["error_type"])
                self.assertNotIn("max_tokens", post.call_args.kwargs["json"])
                self.assertIsNone(post.call_args.kwargs["timeout"])
                self.assertEqual({"type": "disabled"}, post.call_args.kwargs["json"]["thinking"])

    def test_optional_env_limits_override_defaults(self):
        os.environ["LLM_API_KEY"] = "unit-test-credential"
        with (
            patch.dict(
                os.environ,
                {
                    "LLM_MAX_TOKENS": "1234",
                    "LLM_VISION_MAX_TOKENS": "4567",
                    "LLM_TIMEOUT_S": "120",
                    "LLM_REASONING_TIMEOUT_S": "240.5",
                },
            ),
            patch.object(httpx, "post") as post,
        ):
            post.return_value.json.return_value = {
                "choices": [{"message": {"content": '{"count":2}'}, "finish_reason": "stop"}]
            }
            gateway.call_json(
                "test", "prompt", {}, Answer, tier="vision", strict=True, log_sink=self.logs.append
            )
            self.assertEqual(4567, post.call_args.kwargs["json"]["max_tokens"])
            self.assertEqual(120.0, post.call_args.kwargs["timeout"])
            gateway.call_json(
                "test",
                "prompt",
                {},
                Answer,
                tier="reasoning",
                strict=True,
                log_sink=self.logs.append,
            )
            self.assertEqual(1234, post.call_args.kwargs["json"]["max_tokens"])
            self.assertEqual(240.5, post.call_args.kwargs["timeout"])

    def test_orm_usage_and_schema_revision(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        entities.LLMCallLog.__table__.create(engine)
        with Session(engine) as session:
            self.assertEqual(domain.empty_llm_usage_summary(), domain.llm_usage_summary(session))
            for status, agent, latency in (
                ("ok", "a", 10),
                ("error", "b", 20),
                ("fallback", "a", 30),
                ("unconfigured", "a", 0),
            ):
                domain.record_llm_call(
                    session,
                    agent_name=agent,
                    tier="fast_text",
                    model="m",
                    base_url_host="host",
                    status=status,
                    mode="llm" if status == "ok" else "mock_fallback",
                    latency_ms=latency,
                    prompt_tokens=2,
                    completion_tokens=3,
                    created_at="2026-12-21T00:00:00+00:00",
                )
            session.commit()
            summary = domain.llm_usage_summary(session)
            self.assertEqual(4, summary["total_calls"])
            self.assertEqual(15.0, summary["avg_latency_ms"])
            self.assertEqual(8, summary["total_prompt_tokens"])
            self.assertEqual(12, summary["total_completion_tokens"])
            for status in ("ok", "error", "fallback", "unconfigured"):
                self.assertEqual(1, summary[status + "_count"])
            self.assertEqual(3, summary["by_agent"]["a"]["total_calls"])
        self.assertEqual("0007_llm_gateway", schema.REVISION)
        self.assertIn("0006_student_stages", schema.REVISIONS)

    def test_default_db_sink_and_disable_switch(self):
        os.environ.update(MYSQL_USER="test", MYSQL_DATABASE="test", LLM_DISABLE_DB_LOG="0")
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        entities.LLMCallLog.__table__.create(engine)

        @contextmanager
        def connect(database, *, write=False):
            with Session(engine) as session:
                yield session
                if write:
                    session.commit()

        with Session(engine) as session, patch.object(domain, "connect", side_effect=connect):
            self.assertEqual((None, "mock_fallback"), gateway.call_text("agent", "prompt", "note"))
            self.assertEqual(1, domain.llm_usage_summary(session)["unconfigured_count"])
            os.environ["LLM_DISABLE_DB_LOG"] = "1"
            gateway.call_text("agent", "prompt", "note")
            self.assertEqual(1, domain.llm_usage_summary(session)["total_calls"])

    def test_feedback_routes_and_privacy_validation(self):
        body = ParseInput(lesson_id="lesson", student_id="student", subject="math", raw_note="note")
        draft = FeedbackDraft(
            internal_evidence=InternalEvidence(
                classroom_performance="", homework_assigned="", next_lesson_todo="", risk_flags=[]
            ),
            parent_wechat_draft="\u8bfe\u5305\u4f59\u989d",
        )
        with patch.object(gateway, "call_json", return_value=(draft, "llm")) as call:
            result = feedback_parser.parse_feedback(body)
        self.assertEqual("mock_fallback", result.mode)
        self.assertEqual("feedback_parser", call.call_args.args[0])
        self.assertEqual("fast_text", call.call_args.kwargs["tier"])
