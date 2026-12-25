import json
import unittest
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.orm import Session

from student_learning_system import main
from student_learning_system.agents.lesson_summary.schemas import StructuredLessonSummary
from student_learning_system.agents.teaching_plan import service
from student_learning_system.models import entities as db
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from tests.support.mysql_database import isolated_database
from tests.unit.test_teaching_plan import RAW, SAMPLE, example

STUDENT = "/api/v1/students/S005"
PLANS = STUDENT + "/teaching-plans"


class TestTeachingPlanAPI(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))

    def result(self, response):
        self.assertEqual(response.status_code, 200, response.text[:500])
        return response.json()

    def history(self):
        return self.result(self.client.get(PLANS))

    def confirm(self, review, files=None):
        return self.client.post(
            PLANS + "/confirm", data={"review": json.dumps(review, ensure_ascii=False)}, files=files
        )

    def test_corrected_lesson_supplies_full_extract_only_when_selected(self):
        plan = self.result(self.confirm(dict(
            plan=example().model_dump(), warnings_acknowledged=True,
        )))
        path = STUDENT + "/lesson-summaries"
        raw = "📚2026年12月19日课堂小结\n⚖️授课科目：物理\n" + RAW
        legacy = self.result(self.client.post(STUDENT + "/feedback", json={
            "raw_note": raw, "occurred_on": "2026-11-16", "subject": "数学",
        }))
        summary_id = legacy["source_id"]
        model_extract = StructuredLessonSummary.model_validate({
            "meta": {"topic_label": "电流和电路"},
            "one_line_summary": "讲评内能的利用，开始学习电流和电路",
            "knowledge_mastery": {"taught_unverified": [{"point": "串并联识别"}]},
            "learning_signals": {"focus": "high", "prerequisite_notes": ["复习电路基本组成"]},
            "loop_tracking": {"next_lesson_checkpoints": ["电流表读数"]},
        })
        with patch.object(main.llm_gateway, "call_json", return_value=(model_extract, "llm")):
            revised = self.result(self.client.patch(path + "/" + summary_id, json={
                "expected_revision": 1,
            }))
        self.assertEqual(len(revised["lesson_extract"]["meta"]["meta_conflicts"]), 2)
        self.assertEqual(self.history()["links"], [])

        correction = {"expected_revision": 2, "correct_metadata": True}
        corrected = self.result(self.client.patch(path + "/" + summary_id, json=correction))
        self.assertEqual(self.client.patch(path + "/" + summary_id, json=correction).status_code, 409)
        self.assertEqual((corrected["source_id"], corrected["revision"]), (summary_id, 3))
        self.assertEqual((corrected["occurred_at"][:10], corrected["subject"]), ("2026-12-19", "物理"))
        self.assertEqual(corrected["raw_note"], raw)
        extract = corrected["lesson_extract"]
        self.assertEqual(extract["meta"]["meta_conflicts"], [])
        links = extract["plan_linkage"]["matched_items"]
        self.assertEqual([(item["plan_id"], item["lesson_no"]) for item in links],
                         [(plan["plan_id"], 2), (plan["plan_id"], 3)])
        with Session(get_engine(self.database)) as session:
            event = session.get(db.StudentEvent, summary_id)
            attendance = session.get(db.LessonAttendance, (summary_id, "S005"))
            self.assertEqual(event.occurred_at[:10], "2026-12-19")
            self.assertEqual(attendance.occurred_on, "2026-12-19")
            self.assertEqual(json.loads(event.event)["lesson_extract"], extract)

        def archive(day):
            return self.result(self.client.post(path + "/confirm", json={
                "lesson_date": day, "subject": "物理", "raw_text": "另一节物理课",
                "extract": {"meta": {}, "one_line_summary": "其他课堂"},
            }))["source_id"]

        archive("2026-12-18")
        future = archive("2026-12-22")
        alignment = STUDENT + "/exam-alignments/generate"
        paper = {
            "exam_date": "2026-12-21", "exam_title": "物理测试", "subject": "物理",
            "score_mode": "wrong_ids_only", "total_score": 100, "got_score": 85,
            "questions": [{"q_no": "1", "chapter": "电流和电路", "kp_name": "串并联识别", "max_score": 100}],
        }
        for selected_ids, expected in [([summary_id, future], [summary_id]), ([], [])]:
            with (
                patch.object(main.report_pdf_service, "generate_report_assets", return_value={}),
                patch.object(main.llm_gateway, "call_json", return_value=(None, "mock_fallback")) as call,
            ):
                self.result(self.client.post(alignment, json={**paper, "selected_materials": {
                    "lessonSummaryIds": selected_ids, "lesson_summaries": [{"source_id": "client-json"}],
                }}))
            payload = call.call_args.args[2]
            self.assertEqual([item["lesson_id"] for item in payload["lesson_summaries"]], expected)
            self.assertNotIn("lesson_summaries", payload["selected_materials"])
            if expected:
                self.assertEqual(payload["lesson_summaries"][0]["extract"], extract)

        self.assertEqual(self.client.delete(path + "/" + summary_id).status_code, 204)
        self.assertEqual(self.history()["links"], [])

    def test_multi_plan_lifecycle_and_reference_cleanup(self):
        def create(title, teacher, term):
            return self.result(self.confirm(dict(
                plan={**example().model_dump(), "title": title, "teacher_name": teacher, "term": term},
                warnings_acknowledged=True,
            )))

        fall = create("秋季同步", "王老师", "2026秋")
        spring = create("春季专题", "李老师", "2027春")
        self.assertEqual((fall["version"], spring["version"]), (1, 1))
        self.assertNotEqual(fall["plan_id"], spring["plan_id"])
        self.assertEqual(len([row for row in self.history()["versions"] if row["is_active"]]), 2)
        fall_path = PLANS + "/" + fall["plan_id"]
        spring_path = PLANS + "/" + spring["plan_id"]
        summary = self.result(self.client.post(STUDENT + "/lesson-summaries/confirm", json={
            "raw_text": "授课老师：王老师\n开始学习《电流和电路》。",
            "lesson_date": "2026-12-19", "subject": "物理",
            "extract": {"meta": {}, "one_line_summary": "学习电流和电路"},
        }))
        matched = summary["lesson_extract"]["plan_linkage"]["matched_items"]
        self.assertEqual([(item["plan_id"], item["plan_title"]) for item in matched], [(fall["plan_id"], "秋季同步")])
        rows = {row["plan_id"]: row for row in self.history()["versions"]}
        self.assertEqual(rows[fall["plan_id"]]["plan"]["items"][2]["status"], "completed")
        self.assertEqual(rows[spring["plan_id"]]["plan"]["items"][2]["status"], "pending")
        spring_row = rows[spring["plan_id"]]
        retained = [0, 1, 2]
        updated = self.result(self.confirm(dict(
            plan={**spring_row["plan"], "title": "春季复习", "teacher_name": "陈老师", "term": "春季班",
                  "items": [spring_row["plan"]["items"][i] for i in retained]},
            plan_id=spring["plan_id"], base_version=1, change_token=spring_row["change_token"],
            previous_item_ids=[spring_row["item_ids"][i] for i in retained],
            reason="取消两次专题课", warnings_acknowledged=True,
        )))
        self.assertEqual(updated["version"], 2)
        history = self.history()
        current = next(row for row in history["versions"] if row["id"] == updated["id"])
        self.assertEqual(current["plan"]["declared_total_sessions"], 3)
        self.assertEqual(current["plan"]["declared_total_hours"], 6)
        self.assertIn("删除 #4 电压与电阻", history["adjustments"][0]["diff_summary"])
        completed = self.result(self.client.patch(spring_path + "/lifecycle", json={
            "plan_status": "completed", "change_token": updated["change_token"],
        }))
        self.result(self.client.patch(spring_path + "/lifecycle", json={
            "plan_status": "active", "change_token": completed["change_token"],
        }))
        row = rows[fall["plan_id"]]
        skipped = self.result(self.client.patch(fall_path + "/statuses", json={
            "change_token": row["change_token"],
            "changes": [{"plan_item_id": row["item_ids"][4], "status": "skipped"}],
        }))
        self.assertEqual(skipped["version"], 1)
        self.result(self.client.post(fall_path + "/terminate", json={
            "change_token": skipped["change_token"], "reason": "原老师离职",
        }))
        history = self.history()
        fall_row = next(row for row in history["versions"] if row["plan_id"] == fall["plan_id"])
        self.assertEqual(fall_row["plan_status"], "terminated")
        self.assertEqual(fall_row["terminated_reason"], "原老师离职")
        self.assertEqual(fall_row["item_ids"], [*row["item_ids"][:3], row["item_ids"][4]])
        self.assertEqual(len(history["links"]), 1)
        self.assertIn("保留 3 节已完成，移除 1 节待授课，保留 1 节已跳过", history["adjustments"][0]["diff_summary"])

        alignment_path = STUDENT + "/exam-alignments"
        with Session(get_engine(self.database)) as session:
            exam_id = session.scalar(select(db.Exam.id).limit(1))
        if exam_id:
            materials = self.result(self.client.get(alignment_path + "/materials", params={"exam_id": exam_id, "subject": "物理"}))
            self.assertEqual({plan["id"] for plan in materials["teaching_plans"]}, {fall["plan_id"], spring["plan_id"]})
        with patch.object(main.report_pdf_service, "generate_report_assets", return_value={}):
            alignment = self.result(self.client.post(alignment_path + "/generate", json={
                "exam_date": "2026-12-21", "exam_title": "物理测试", "subject": "物理",
                "score_mode": "wrong_ids_only", "total_score": 100, "got_score": 85,
                "questions": [{"q_no": "1", "chapter": "电流和电路", "kp_name": "电路", "max_score": 100, "is_wrong": True}],
                "selected_materials": {"teachingPlanIds": [fall["plan_id"], spring["plan_id"]]},
            }))
        report_plans = {plan["id"]: plan for plan in alignment["materials_snapshot"]["teaching_plans"]}
        self.assertEqual(set(report_plans), {fall["plan_id"], spring["plan_id"]})
        self.assertEqual([item["status"] for item in report_plans[fall["plan_id"]]["items"]], ["completed"] * 3)
        impact = self.result(self.client.get(fall_path + "/deletion-impact"))
        self.assertEqual((impact["completed_items"], impact["lesson_summaries"], impact["exam_alignments"]), (3, 1, 1))
        self.assertEqual(self.client.delete(fall_path, params={"change_token": impact["change_token"]}).status_code, 409)
        deleted = self.client.delete(fall_path, params={"change_token": impact["change_token"], "acknowledged": "true"})
        self.assertEqual(deleted.status_code, 204, deleted.text)
        self.assertEqual(self.history()["links"], [])
        with Session(get_engine(self.database)) as session:
            event = json.loads(session.get(db.StudentEvent, summary["source_id"]).event)
        self.assertEqual(event["lesson_extract"]["plan_linkage"]["matched_items"], [])
        saved = self.result(self.client.get(alignment_path + "/" + alignment["id"]))
        self.assertEqual(saved["result_json"], alignment["result_json"])
        self.assertEqual(saved["materials_snapshot"]["teachingPlanIds"], [spring["plan_id"]])
        self.assertEqual(len(saved["materials_snapshot"]["teaching_plans"]), 2)
        self.assertEqual(self.client.delete(spring_path + "/revisions/" + spring["id"]).status_code, 204)
        self.assertEqual([row["version"] for row in self.history()["versions"]], [2])
        self.assertGreaterEqual(len(self.history()["adjustments"]), 2)

    def test_additive_migration(self):
        engine = get_engine(self.database)
        student = self.result(self.client.get(STUDENT))
        tables = [t for t in db.Base.metadata.sorted_tables if t.name.startswith("teaching_plan")]
        db.Base.metadata.drop_all(engine, tables=tables)
        with Session(engine) as session, session.begin():
            for rev in (schema.ALIGNMENT_REVISION, schema.CURRENT_REVISION):
                session.delete(session.get(db.SchemaRevision, rev))
        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        self.assertTrue({t.name for t in tables} <= set(inspect(engine).get_table_names()))
        self.assertEqual(student, self.result(self.client.get(STUDENT)))
        self.assertEqual(self.history(), {"versions": [], "links": [], "adjustments": []})

    def test_legacy_chain_migration(self):
        engine = get_engine(self.database)
        plan = example().model_dump(mode="json")
        with engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE teaching_plans DROP FOREIGN KEY teaching_plan_group_fk")
            connection.exec_driver_sql(
                "ALTER TABLE teaching_plans DROP INDEX teaching_plan_group_version, "
                "DROP INDEX teaching_plan_current_group, DROP COLUMN current_group, "
                "DROP COLUMN plan_group_id, DROP COLUMN change_token"
            )
            connection.exec_driver_sql(
                "ALTER TABLE teaching_plans ADD COLUMN active_subject VARCHAR(128) "
                "GENERATED ALWAYS AS (CASE WHEN is_active THEN subject END), "
                "ADD UNIQUE INDEX student_id (student_id, subject, version), "
                "ADD UNIQUE INDEX student_id_2 (student_id, active_subject)"
            )
            connection.exec_driver_sql("DROP TABLE teaching_plan_groups")
            legacy = Table("teaching_plans", MetaData(), autoload_with=connection)
            keys = [uuid4().hex for _ in plan["items"]]
            versions = [uuid4().hex for _ in range(3)]
            connection.execute(legacy.insert(), [
                dict(id=key, student_id="S005", subject="物理", version=version,
                     is_active=version == 3, snapshot={"item_ids": keys, "plan": plan})
                for version, key in enumerate(versions, 1)
            ])
        with Session(engine) as session, session.begin():
            session.delete(session.get(db.SchemaRevision, schema.PLAN_GROUPS_REVISION))
            session.add_all(db.TeachingPlanAdjustment(
                id=uuid4().hex, plan_id=key, from_version=version - 1, to_version=version,
                adjusted_at="2026-12-19", operator="班主任", reason="旧记录", diff_summary="旧调整内容",
            ) for version, key in enumerate(versions, 1))

        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        history = self.history()
        self.assertEqual([row["id"] for row in history["versions"]], versions[::-1])
        self.assertEqual([row["is_active"] for row in history["versions"]], [True, False, False])
        self.assertTrue(all(row["item_ids"] == keys for row in history["versions"]))
        plan_id = history["versions"][0]["plan_id"]
        self.assertEqual({row["plan_id"] for row in history["versions"]}, {plan_id})
        self.assertEqual({row["plan_group_id"] for row in history["adjustments"]}, {plan_id})
        self.assertEqual(len(history["adjustments"]), 3)
        self.assertEqual(self.result(self.confirm(dict(plan=plan, warnings_acknowledged=True)))["version"], 1)

    def test_termination_can_remove_every_pending_and_skipped_item(self):
        plan = example().model_dump()
        plan["items"] = [{**plan["items"][2], "status": "pending"}, {**plan["items"][3], "status": "skipped"}]
        recorded = self.result(self.confirm(dict(plan=plan, warnings_acknowledged=True)))
        path = f'{PLANS}/{recorded["plan_id"]}'
        result = self.result(self.client.post(path + "/terminate", json={
            "change_token": recorded["change_token"], "remove_skipped": True,
        }))
        self.assertEqual(result["version"], 1)
        row, = self.history()["versions"]
        self.assertEqual(row["plan_status"], "terminated")
        self.assertEqual(row["plan"]["items"], [])
        self.assertEqual(row["item_ids"], [])
        self.assertTrue(row["terminated_at"])
        with Session(get_engine(self.database)) as session:
            self.assertEqual(session.scalars(select(db.TeachingPlanItem.id).where(
                db.TeachingPlanItem.first_plan_id == row["id"],
            )).all(), [])

    def test_upload_review_sync(self):
        if SAMPLE.is_file():
            filename, raw = SAMPLE.name, SAMPLE.read_bytes()
        else:
            buf = BytesIO()
            book = Workbook()
            book.active.append(["授课主题", "课时"])
            book.active.append(["内能", 2])
            book.save(buf)
            filename, raw = "example.xlsx", buf.getvalue()
            self.enterContext(
                patch.object(service.llm_gateway, "call_json", return_value=(example(), "llm"))
            )
        packages = self.result(self.client.get(STUDENT))["packages"]
        files = {"file": (filename, raw)}
        draft = self.result(
            self.client.post(PLANS + "/extract", files=files, data={"subject": "物理"})
        )
        self.assertEqual(self.history()["versions"], [])
        review = dict(
            plan=draft["plan"], source_digest=draft["source_digest"], base_version=0, reason="导入",
            creation_id=uuid4().hex,
        )
        self.assertEqual(self.confirm(review, files).status_code, 422)
        review["warnings_acknowledged"] = True
        v1 = self.result(self.confirm(review, files))
        self.assertEqual(self.result(self.confirm(review, files)), v1)
        source = PLANS + "/" + v1["id"] + "/source"
        self.assertEqual(self.client.get(source).content, raw)
        self.assertEqual(self.client.get(source.replace("S005", "S001")).status_code, 404)
        keys = self.history()["versions"][0]["item_ids"]
        extract = dict(meta={}, one_line_summary="课堂回顾", plan_linkage=dict(matched_items=[
            dict(plan_item_id=keys[1], topic="内能的利用", relation="review_verify"),
            dict(plan_item_id=keys[2], topic="电流和电路", relation="new_taught"),
            dict(plan_item_id=keys[3], topic="电压与电阻", relation="new_taught"),
        ]))
        body = dict(raw_text=RAW, lesson_date="2026-12-19", subject="初中物理", extract=extract)
        saved = self.result(self.client.post(STUDENT + "/lesson-summaries/confirm", json=body))
        self.assertEqual(saved["completed_plan_items"], 1)
        self.assertEqual(packages, self.result(self.client.get(STUDENT))["packages"])
        history = self.history()
        new, = history["versions"]
        self.assertEqual(new["plan"]["items"][2]["status"], "completed")
        self.assertEqual(new["plan"]["items"][3]["status"], "pending")
        self.assertEqual(new["item_ids"], keys)
        self.assertEqual(self.client.get(PLANS + "/" + new["id"] + "/source").content, raw)
        statuses = dict(change_token=new["change_token"], changes=[dict(plan_item_id=keys[2], status="skipped")])
        manual = self.result(self.client.patch(f"{PLANS}/{new['plan_id']}/statuses", json=statuses))
        self.assertEqual(manual["version"], 1)
        self.assertEqual(self.history()["versions"][0]["plan"]["items"][2]["status"], "skipped")
        self.assertEqual(self.history()["adjustments"][0]["reason"], "手动调整课次状态")
        self.assertEqual(
            self.client.patch(f"{PLANS}/{new['plan_id']}/statuses", json=statuses).status_code,
            409,
        )
        saved = self.result(self.client.post(STUDENT + "/lesson-summaries/confirm", json=body))
        self.assertEqual(saved["completed_plan_items"], 0)
        self.assertEqual(self.history()["versions"][0]["version"], 1)

    def test_paste_feedback_and_insert(self):
        with patch.object(service.llm_gateway, "call_json", return_value=(example(), "llm")):
            plan = self.result(self.client.post(PLANS + "/extract", data={"text": "物理计划"}))[
                "plan"
            ]
        for subject in ["物理", "数学"]:
            self.result(
                self.confirm(
                    dict(
                        plan={**plan, "subject": subject},
                        base_version=0,
                        reason="初版",
                        warnings_acknowledged=True,
                    )
                )
            )
        tags = dict(
            covered_kps=[],
            mastery_level="partial",
            highlights=[],
            stuck_points=[],
            homework_and_status="",
            next_lesson_focus="",
        )

        def feedback(raw):
            return self.result(
                self.client.post(
                    STUDENT + "/feedback",
                    json=dict(
                        raw_note=raw, occurred_on="2026-12-19", subject="物理", structured_tags=tags
                    ),
                )
            )

        saved = feedback(RAW)
        self.assertEqual([h["seq"] for h in saved["plan_suggestion"]["candidates"]], [2, 3])
        extra = feedback("竞赛讲评")
        self.assertEqual(extra["plan_suggestion"]["message"], "计划外加课 / 专题讲评")
        path = STUDENT + "/lesson-summaries/" + extra["source_id"] + "/plan/sync"
        self.result(
            self.client.post(
                path, json=dict(base_version=1, insert_item=dict(topic="竞赛讲评", planned_hours=1))
            )
        )
        history = self.history()
        self.assertEqual(len(history["links"]), 1)
        self.assertEqual(
            {v["plan"]["subject"]: v["version"] for v in history["versions"] if v["is_active"]},
            {"物理": 2, "数学": 1},
        )
