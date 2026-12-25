import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import pymupdf
from fastapi.testclient import TestClient

from student_learning_system import main
from student_learning_system.repositories import domain_store as domain
from tests.support.mysql_database import isolated_database
from tests.support.paper_report import sample_extraction, sample_report

BASE = "/api/v1/students/S001"
EXAM = BASE + "/exams/EX-2026-T1-MID"
BASELINE = BASE + "/assessments"


def pdf_input():
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((32, 32), "Test paper - 19 questions")
        return base64.b64encode(doc.tobytes()).decode()


class TestPaperReports(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                REPORT_STORAGE_DIR=self.temp,
                LLM_VISION_API_KEY="test",
                LLM_FAST_API_KEY="test",
                LLM_DISABLE_DB_LOG="1",
            )
        )
        self.client = self.enterContext(TestClient(main.app))

    def stream(self, path, notes, finish="stop"):
        body = {"subject": "高中数学", "wrong_notes": notes, "pdf_base64": pdf_input()}
        raw = (sample_extraction() if path == BASELINE else sample_report()).model_dump_json()
        chunks = [
            "\x60\x60\x60json\n",
            *[raw[i : i + 11] for i in range(0, len(raw), 11)],
            "\n\x60\x60\x60",
        ]

        def respond(request):
            payload = json.loads(request.content)
            self.assertTrue(payload["stream"])
            self.assertNotIn("max_tokens", payload)
            content = payload["messages"][1]["content"]
            self.assertIn("19 questions", content[0]["text"])
            self.assertIn("data:image/jpeg;base64,", content[1]["image_url"]["url"])
            frames = (
                [{"delta": {"reasoning_content": "正在读取图像"}}]
                + [{"delta": {"content": s}} for s in chunks]
                + [{"delta": {}, "finish_reason": finish}]
            )
            return httpx.Response(
                200,
                text="".join("data: " + json.dumps({"choices": [f]}) + "\n\n" for f in frames)
                + "data: [DONE]\n\n",
            )

        original = httpx.AsyncClient

        def mock_client(**kw):
            return original(transport=httpx.MockTransport(respond), **kw)

        with patch.object(httpx, "AsyncClient", mock_client):
            r = self.client.post(
                path + "/paper-analysis", headers={"Accept": "text/event-stream"}, json=body
            )
        self.assertEqual(200, r.status_code, r.text[:200])
        events = [
            (part.splitlines()[0][7:], json.loads(part.splitlines()[1][6:]))
            for part in r.text.split("\n\n")
            if part.startswith("event:")
        ]
        if finish == "length":
            self.assertEqual("error", events[-1][0])
            self.assertIn("截断", events[-1][1])
            return
        self.assertEqual("done", events[-1][0], str(events[-1])[:200])
        self.assertEqual(0 if path == BASELINE else 6, len([x for x in events if x[0] == "progress"]))
        self.assertIn("reasoning", [x[0] for x in events])
        return events[-1][1]

    def check_assets(self, report):
        response = self.client.get(report["pdf_download_url"])
        self.assertEqual(200, response.status_code)
        self.assertIn(
            "attachment; filename*=utf-8''", response.headers["content-disposition"].lower()
        )
        self.assertIn("inline", self.client.get(report["pdf_url"]).headers["content-disposition"])
        with pymupdf.open(stream=response.content, filetype="pdf") as doc:
            self.assertEqual(len(doc), len(report["preview_images"]))
            self.assertGreater(len(doc), 1)
            text = "".join(p.get_text() for p in doc)
            self.assertNotIn("$", text)
            self.assertNotIn("ARCHIVE_ONLY", text)
            self.assertIn("≤", text)
        for page in report["preview_images"]:
            res = self.client.get(page["url"])
            self.assertTrue(res.content.startswith(b"\x89PNG"))
            self.assertGreater(page["width"], 1200)
        return text

    def test_scored_exam_and_blank_baseline(self):
        self.stream(EXAM, "110/150", "length")
        self.assertEqual([], self.client.get(EXAM + "/paper-analyses").json()["items"])
        scored = self.stream(EXAM, "110/150，错题 8、18、19")
        self.assertEqual(
            [110, 150, 40], [scored[k] for k in ("got_score", "total_score", "lost_score")]
        )
        self.assertEqual("数学", scored["subject"])
        self.assertEqual("ongoing", scored["stage"])
        self.assertEqual(110, scored["archived_data"]["got_score"])
        self.assertEqual(3, len(scored["report_json"]["error_focus"]))
        url = EXAM + "/paper-analyses"
        self.assertEqual(200, self.client.post(url + "/" + scored["id"] + "/confirm").status_code)
        refreshed = self.client.get(url).json()["items"][0]
        self.assertEqual("confirmed", refreshed["status"])
        html_response = self.client.get(refreshed["html_url"])
        self.assertEqual(200, html_response.status_code)
        self.assertIn("text/html", html_response.headers["content-type"])
        self.assertIn("全卷实得 110 分，失分 40 分", html_response.text)
        self.assertIn("错题深度聚焦", html_response.text)
        with domain.connect(self.database) as session:
            row = domain.paper_asset(session, "S001", scored["id"])
            self.assertEqual((110, 150, 40), (row.got_score, row.total_score, row.lost_score))
            self.assertTrue(Path(row.pdf_path).is_file())
            html = Path(row.pdf_path).with_name("report.html").read_text(encoding="utf-8")
            self.assertIn("<msub><mi>F</mi><mn>2</mn></msub>", html)
            self.assertIn("<mo>≤</mo>", html)
            self.assertEqual(1, html.count("<h1>"))
            self.assertIn("全卷实得 110 分，失分 40 分", html)
            self.assertNotIn("ARCHIVE_ONLY", html)
            Path(row.pdf_path).with_name("page_2.png").unlink()
        self.assertIn("错题深度聚焦", self.check_assets(refreshed))
        plain = self.stream(BASELINE, "")
        self.assertIsNone(plain["got_score"])
        self.assertIsNone(plain["archived_data"]["lost_score"])
        self.assertEqual("baseline", plain["stage"])
        parsed = self.client.get(BASELINE + "/paper-analyses").json()["items"][0]
        self.assertIsNone(parsed["report_json"])
        self.assertFalse(parsed["pdf_available"])
        self.assertEqual([], parsed["preview_images"])
        self.assertEqual(19, parsed["analysis_json"]["paper_meta"]["question_count"])
        self.assertEqual(150, sum(row["score"] for row in parsed["analysis_json"]["question_type_rows"]))
        self.assertEqual(4, len(parsed["analysis_json"]["focus_items"]))
        self.assertFalse(any(item["is_wrong_marked"] for item in parsed["analysis_json"]["focus_items"]))
        rows = self.client.get(BASE + "/exam-matrix").json()["rows"]
        cell = next(r for r in rows if r["exam_id"] == scored["exam_id"])["cells"]["数学"]
        self.assertEqual(
            (110, 150, 3.6, ["双曲线"]),
            (cell["score"], cell["full_score"], cell["difficulty"], cell["weak_points"]),
        )
        scores = self.client.get(BASE + "/score-overview").json()["items"]
        self.assertEqual([110], [x["latest_score"] for x in scores if x["subject"] == "数学"])
        with patch.dict(os.environ, LLM_FAST_API_KEY="", LLM_REASONING_API_KEY="", LLM_API_KEY=""):
            for action in ("/consultation/advice", "/meetings/briefing"):
                res = self.client.post(
                    BASE + action, json={}, headers={"Idempotency-Key": "paper-check-2026"}
                )
                self.assertEqual(200, res.status_code, res.text[:250])
        again = self.stream(EXAM, "总分150，实得110分，第8题错")
        self.assertEqual(["8"], [x["q_no"] for x in again["report_json"]["error_focus"]])
        self.assertEqual(
            [again["id"], scored["id"]], [r["id"] for r in self.client.get(url).json()["items"]]
        )
        self.assertEqual(
            404, self.client.get(scored["pdf_url"].replace("S001", "S002")).status_code
        )
        self.assertEqual(
            404, self.client.get(scored["html_url"].replace("S001", "S002")).status_code
        )

        directory = Path(self.temp) / "S001" / again["id"]
        (directory / "report.html").unlink()
        self.assertIn("错题深度聚焦", self.client.get(again["html_url"]).text)
        with domain.connect(self.database, write=True) as session:
            row = domain.paper_asset(session, "S001", again["id"])
            row.report_json = row.pdf_path = None
        legacy = self.client.get(again["html_url"])
        self.assertEqual(200, legacy.status_code)
        self.assertIn("知识点分值分布", legacy.text)
        self.assertIn("得分 110 / 150", legacy.text)

        self.assertEqual(204, self.client.delete(url + "/" + again["id"]).status_code)
        self.assertEqual([scored["id"]], [r["id"] for r in self.client.get(url).json()["items"]])
        self.assertEqual(404, self.client.get(again["html_url"]).status_code)
        self.assertNotIn(again["id"], self.client.get(BASE + "/timeline").text)
        self.assertIn(110, [r["latest_score"] for r in self.client.get(BASE + "/score-overview").json()["items"]])
        self.assertEqual(204, self.client.delete(url + "/" + scored["id"]).status_code)
        self.assertEqual([], self.client.get(url).json()["items"])
        self.assertEqual(404, self.client.get(scored["pdf_download_url"]).status_code)
