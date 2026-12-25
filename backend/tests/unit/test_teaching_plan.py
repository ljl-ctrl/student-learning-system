import os
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pymupdf
from openpyxl import Workbook
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from student_learning_system.agents.teaching_plan import linker, parser, service, validator
from student_learning_system.agents.teaching_plan.schemas import (
    ConfirmPlan,
    PlanItem,
    SyncRequest,
    TeachingPlanExtractOutput,
)
from student_learning_system.models import entities as db
from student_learning_system.repositories import teaching_plan_store as store
from student_learning_system.repositories.domain_store import add_lesson_summary

RAW = """上半节课：批改讲评《内能的利用》课后练习（内燃机冲程、热值、热机效率）。
下半节课：开始学习《电流和电路》（摩擦起电、电荷相互作用、电流方向、短路、串并联识别、开关控制、电流表读数及电流规律）。
课堂表现末尾预告：“后面学电压、电阻和欧姆定律会轻松不少。”"""
EVENTS = [
    dict(chapter=title, kp_names=[kp], teaching_stage=stage, evidence_quote=quote)
    for title, kp, stage, quote in [
        ("内能的利用", "热值", "reviewed_consolidated", "批改讲评《内能的利用》"),
        ("电流和电路", "串并联识别", "first_taught", "开始学习《电流和电路》"),
        ("电压与电阻", "电阻", "preview_mentioned", "后面学电压、电阻"),
        ("欧姆定律", "欧姆定律", "preview_mentioned", "欧姆定律会轻松不少"),
    ]
]
SAMPLE = Path(os.getenv("TEACHING_PLAN_DOCX", "问学1V1初三物理辅导计划表(1).docx"))


def example():
    return validator.validate_plan(
        TeachingPlanExtractOutput(
            title="学员辅导计划表",
            subject="初中物理",
            grade="初三",
            items=[
                PlanItem(topic=topic, planned_hours=2, status="completed" if idx < 2 else "pending")
                for idx, topic in enumerate(
                    ["内能", "内能的利用", "电流和电路", "电压与电阻", "欧姆定律"]
                )
            ],
        )
    )


def check_match(test, plan):
    for extract in ({}, {"teaching_events": EVENTS}):
        hits = linker.match(plan, dict(raw_note=RAW, lesson_extract=extract))
        test.assertEqual(
            [(h["seq"], h["relation_type"], h["suggested_status"]) for h in hits],
            [(2, "review_consolidate", None), (3, "new_lesson", "completed")],
        )


class TestTeachingPlan(unittest.TestCase):
    @unittest.skipUnless(SAMPLE.is_file(), "Set TEACHING_PLAN_DOCX to the original private sample")
    def test_real_docx(self):
        source = parser.parse(SAMPLE.name, SAMPLE.read_bytes())
        self.assertLess(source.markdown.index("所授科目"), source.markdown.index("课时安排建议"))
        self.assertIn("| 序号 | 授课主题 | 重点内容 | 课时 | 备注 |", source.markdown)
        with patch.object(
            service.llm_gateway, "call_json", return_value=(example(), "llm")
        ) as llm:
            plan, mode = service.extract(source)
        self.assertEqual(mode, "fast_text")
        self.assertEqual(llm.call_args.args[0], "teaching_plan")
        self.assertEqual(llm.call_args.kwargs["tier"], "fast_text")
        self.assertIn("| 序号 | 授课主题 | 重点内容 | 课时 | 备注 |", llm.call_args.args[2]["source"])
        self.assertEqual(plan.subject, "物理")
        check_match(self, plan)

    def test_match_and_preview(self):
        plan = example()
        check_match(self, plan)
        self.assertEqual(
            linker.match(plan, dict(raw_note=RAW, lesson_extract={"teaching_events": EVENTS[2:]})),
            [],
        )
        self.assertEqual(
            linker.match(plan, dict(raw_note="后面学电压、电阻和欧姆定律会轻松不少。")), []
        )
        self.assertEqual(linker.suggested_status("in_progress", "review_consolidate"), "completed")
        self.assertEqual(linker.suggested_status("pending", "review_consolidate"), "completed")
        self.assertEqual(
            linker.match(plan, {"raw_note": "还没开始学习《电流和电路》。"}, confirmed_only=True),
            [],
        )

    def test_totals_and_missing(self):
        plan = example()
        self.assertEqual(plan.subject, "物理")
        plan.items[1].planned_hours = None
        plan.items[:0] = [
            PlanItem(topic=t) for t in ("合计", "总计", "汇总", "完整辅导计划", "说明：动态调整")
        ]
        plan.declared_total_sessions = 10
        plan.declared_total_hours = 20
        checked = validator.validate_plan(plan)
        self.assertEqual([i.seq for i in checked.items], [1, 2, 3, 4, 5])
        self.assertEqual(len(checked.extraction_warnings), 3)
        self.assertIn("课时总数不一致", "".join(checked.extraction_warnings))

    def test_extract_preserves_teacher_key_points_and_fills_missing_points(self):
        original = example()
        original.items[0].key_points = ["用两杯水做对比，说明温度与内能的区别"]
        with patch.object(service.llm_gateway, "call_json", return_value=(original, "llm")):
            extracted, _ = service.extract(parser.parse(text="初三物理辅导计划"), "物理", "初三")

        self.assertEqual(extracted.items[0].key_points, original.items[0].key_points)
        self.assertEqual(original.items[1].key_points, [])
        self.assertIn("内能的利用", extracted.items[1].key_points[0])
        self.assertEqual(extracted.stages[0].items[1].key_points, extracted.items[1].key_points)

    def test_numbered_plan_retries_a_partial_extraction(self):
        source = parser.Source()
        source.table([["序号", "授课主题", "课时"], *[[i, f"数学专题 {i}", 2] for i in range(1, 21)]])
        complete = TeachingPlanExtractOutput(
            title="数学计划", subject="数学",
            items=[PlanItem(topic=f"数学专题 {i}", planned_hours=2) for i in range(1, 21)],
        )
        partial = complete.model_copy(update={"items": complete.items[:10]})
        with patch.object(service.llm_gateway, "call_json", side_effect=[(partial, "llm"), (complete, "llm")]):
            plan, _ = service.extract(source)
        self.assertEqual(list(range(1, 21)), [item.seq for item in plan.items])
        self.assertEqual("数学专题 20", plan.items[-1].topic)

        with patch.object(service.llm_gateway, "call_json", return_value=(partial, "llm")):
            with self.assertRaisesRegex(ValueError, "20 条编号课次，目前只提取到 10 条"):
                service.extract(source)

    def test_sheet_pdf_picture_and_gateway(self):
        book = Workbook()
        book.active.append(["第一列", None, "第三列"])
        book.create_sheet("第二表").append(["主题", "课时"])
        stream = BytesIO()
        book.save(stream)
        sheet = parser.parse("a.xlsx", stream.getvalue())
        self.assertIn("| 第一列 |  | 第三列 |", sheet.markdown)
        self.assertIn("## 第二表", sheet.markdown)
        stream = BytesIO()
        Image.new("RGB", (100, 100), "white").save(stream, "PNG")
        img = parser.parse("a.png", stream.getvalue())
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((30, 60), "Teaching Plan")
            pdf = parser.parse("a.pdf", doc.tobytes())
            self.assertIn("Teaching Plan", pdf.markdown)
            page = doc.new_page()
            page.insert_image(page.rect, stream=stream.getvalue())
            scanned = parser.parse("b.pdf", doc.tobytes())
        for source, tier in [
            (parser.parse(text="辅导计划"), "fast_text"),
            (sheet, "fast_text"),
            (pdf, "fast_text"),
            (img, "vision"),
            (scanned, "vision"),
        ]:
            with patch.object(
                service.llm_gateway, "call_json", return_value=(example(), "llm")
            ) as llm:
                service.extract(source)
                self.assertEqual(llm.call_args.kwargs["tier"], tier)
                self.assertEqual(bool(llm.call_args.kwargs["images"]), tier == "vision")
        with self.assertRaisesRegex(ValueError, "无法解析"):
            parser.parse("a.docx", b"broken")


class TestVersions(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        db.Base.metadata.create_all(
            engine,
            tables=[
                t
                for t in db.Base.metadata.sorted_tables
                if t.name.startswith("teaching_plan") or t.name in {"students", "student_events"}
            ],
        )
        self.session = self.enterContext(Session(engine, info={"write": True}))
        self.session.add(db.Student(id="S001", status="consulting", profile="{}"))
        self.session.flush()
        self.initial = self.publish(example(), 0)

    def publish(self, plan, base):
        return store.confirm(
            self.session,
            "S001",
            ConfirmPlan(plan=plan, base_version=base, reason="导入", plan_id=self.initial["plan_id"] if base else None),
            "teacher",
        )

    def summary(self, raw):
        data = dict(
            lesson_date="2026-12-19",
            subject="物理",
            raw_text=raw,
            extract={"parent_card": {"headline": "物理小结"}},
        )
        return add_lesson_summary(self.session, "S001", data, False)

    def test_reupload(self):
        new = example()
        new.items[2].planned_hours = 3
        new.items[2].status = "completed"
        new.items.pop()
        self.publish(new, 1)
        history = store.list_plans(self.session, "S001")
        new, old = history["versions"]
        self.assertEqual((new["version"], old["version"]), (2, 1))
        self.assertFalse(old["is_active"])
        self.assertEqual(old["plan"]["items"][2]["planned_hours"], 2)
        diff = history["adjustments"][0]["diff_summary"]
        for part in ["删除 1 项", "5 次 / 10 课时 → 4 次 / 9 课时", "pending → completed"]:
            self.assertIn(part, diff)
        with self.assertRaises(store.PlanConflictError):
            self.publish(example(), 1)

    def test_split_hours_and_unplanned(self):
        event = self.summary("竞赛讲评")
        self.assertEqual(
            store.suggestions(self.session, "S001", event)["message"], "计划外加课 / 专题讲评"
        )
        for n in range(2):
            ev = self.summary(RAW)
            suggestion = store.suggestions(self.session, "S001", ev)
            self.assertEqual(len(suggestion["candidates"]), 2)
            payload = SyncRequest(
                base_version=1,
                links=[
                    dict(
                        plan_item_id=suggestion["candidates"][0]["plan_item_id"],
                        actual_hours=1.5,
                        relation_type="review_consolidate",
                    )
                ],
                record_adjustment=True,
            )
            result = store.sync(self.session, "S001", ev["source_id"], payload, "teacher")
            self.assertEqual(result["version"], 1)
            self.assertEqual(bool(result["warnings"]), bool(n))
        self.assertIn(
            "实际已授 3 课时 > 计划 2 课时，是否顺便记录一条教学调整？", result["warnings"][0]
        )
        self.assertEqual(len(store.list_plans(self.session, "S001")["links"]), 2)
