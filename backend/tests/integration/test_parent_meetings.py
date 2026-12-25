import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from student_learning_system import main
from student_learning_system.models import entities as db
from student_learning_system.repositories import schema
from student_learning_system.repositories.mysql_store import get_engine
from student_learning_system.repositories.orm_helpers import add
from student_learning_system.services import parent_meeting_service
from tests.support.mysql_database import isolated_database

STUDENTS = main.API_PREFIX + "/students"
HOMEROOM = {"X-Demo-Role": "homeroom"}


def _valid_public_report():
    return parent_meeting_service.ParentReport(
        stage_summary="孩子已能按课堂步骤完成基础练习，接下来会继续巩固专题方法。",
        progress="本阶段记录了已选课堂与学习计划。",
        highlights=["课堂中能独立说明解题步骤。"],
        progress_evidence=[parent_meeting_service.ProgressEvidence(
            date="2026-11-10", title="独立复述题目条件", evidence="课堂练习中能先标出已知条件。",
            learning_value="为后续列式减少了遗漏。",
        )],
        topic_mastery=[parent_meeting_service.TopicMastery(
            topic="一次函数", role="中档核心提分点", status="下阶段重点突破", level=3,
            parent_explanation="先找清题目中的变化关系，再把条件写成式子。",
        )],
        challenge="继续练习一次函数应用题中的条件转化。",
        family_actions=["每周回顾一道典型题，让孩子复述关键步骤。"],
        roadmap=[
            parent_meeting_service.RoadmapNode(
                title="巩固已学方法", detail="用课堂已练专题完成一组基础题。",
                focus_items=["一次函数"], training_action="先圈条件，再独立列式。",
                stage_goal="能完整复述条件与列式过程。",
            ),
            parent_meeting_service.RoadmapNode(
                title="练稳关键转化", detail="通过同类变式复核关键步骤。",
                focus_items=["应用题条件转化"], training_action="完成一题后口头说明每步依据。",
                stage_goal="独立完成条件转化。",
            ),
            parent_meeting_service.RoadmapNode(
                title="提升综合运用", detail="在综合练习中检查方法迁移。",
                focus_items=["综合应用"], training_action="先判断关系，再核对结果。",
                stage_goal="能在综合题中选用已学方法。",
            ),
        ],
        parent_message="谢谢您持续关注孩子的学习过程。课堂记录显示，孩子正在逐步把已学方法用得更清楚。接下来我们会继续围绕具体专题练习，并及时和您同步新的变化。",
    )


def _valid_teacher_brief():
    return parent_meeting_service.TeacherBrief(
        strategy_title="本场策略定调",
        strategy="先呈现已选课堂和考试中的可核对变化，再围绕真实专题确认一项短周期练习。",
        taboo_phrases=["避免使用带有评价性的标签。"],
        check_items=["会前核对已选考试的评分口径。"],
        translations=[
            parent_meeting_service.Translation(
                learning_issue="一次函数条件转化",
                parent_facing_phrase="孩子读到应用题时，先把变化关系圈出来，再把题目条件一步步写成式子，这样可以减少中间步骤的遗漏。",
            ),
            parent_meeting_service.Translation(
                learning_issue="一次函数图像信息提取",
                parent_facing_phrase="看图时先确认横纵轴分别表示什么，再结合题目条件找到对应位置，练习中会更容易把图上的信息转成计算步骤。",
            ),
        ],
        conversation_script=[
            parent_meeting_service.TalkStep(title=f"第 {index + 1} 步", dialogue="我们先一起回看已记录的课堂变化，再商量下一步练习安排。", duration_minutes=3)
            for index in range(4)
        ],
        objections=[
            parent_meeting_service.Objection(question=f"家长异议 {index + 1}", response="我们可以先对照具体记录，再确定接下来最合适的练习步骤。")
            for index in range(3)
        ],
    )


def _mock_meeting_llm(agent_name, prompt, payload, schema_model, **kwargs):
    if agent_name == "parent_meeting_public_report":
        result = _valid_public_report()
        if not payload.get("exam_scores") and not payload.get("lessons") and not payload.get("plans"):
            result = result.model_copy(update={
                "progress": None,
                "highlights": [],
                "progress_evidence": [],
                "topic_mastery": [],
                "challenge": None,
                "family_actions": [],
                "focus_topics": [],
            })
        if payload.get("previous_agreed_actions"):
            result = result.model_copy(update={"prior_review": "上次约定事项：" + "；".join(payload["previous_agreed_actions"])})
        return result, "llm"
    if agent_name == "parent_meeting_teacher_brief":
        teacher = _valid_teacher_brief()
        internal = payload["internal"]
        packages = internal["packages"]
        package_overview = internal["packages_status"] if not packages else "；".join(
            f"剩余 {item['remaining_lessons']} {item['unit']}，数据日期 {item['as_of']}"
            for item in packages
        )
        return teacher.model_copy(update={"package_overview": package_overview}), "llm"
    if agent_name == "parent_meeting_wechat_draft":
        actions = str(payload.get("agreed_actions") or "安排一次短时回顾").strip().rstrip("。；;")
        text = (
            "各位家长好，今天和您一起回顾了学生甲近期的数学学习情况。课堂中孩子能够根据题目条件逐步整理思路，"
            "并尝试把已学方法完整表达出来。接下来我们会继续围绕已选专题安排练习，通过同类题和适度变式检查关键步骤是否稳定。"
            f"会后我们约定{actions}。老师也会在后续课堂中继续观察孩子的学习过程，并及时与您沟通新的变化。"
            "欢迎您把孩子在家复述时遇到的困难告诉我们，帮助下一阶段的课堂练习更好地贴近实际需要。感谢您的配合。"
        )
        return parent_meeting_service.WechatDraft(text=text), "llm"
    raise AssertionError(f"Unexpected parent meeting model call {agent_name}")


class TestParentMeetings(unittest.TestCase):
    def setUp(self):
        self.database = self.enterContext(isolated_database())
        self.client = self.enterContext(TestClient(main.app))
        self.llm_patcher = patch(
            "student_learning_system.services.parent_meeting_service.llm_gateway.call_json",
            side_effect=_mock_meeting_llm,
        )
        self.llm_patcher.start()
        self.addCleanup(self.llm_patcher.stop)

    def _default_material_ids(self, student_id, subject):
        response = self.client.get(
            f"{STUDENTS}/{student_id}/parent-meetings/options?subject={subject}", headers=HOMEROOM
        )
        self.assertEqual(200, response.status_code, response.text)
        values = response.json()
        return {
            "selected_assessment_ids": [row["id"] for row in values["assessments"] if row["selected_by_default"]],
            "selected_plan_ids": [row["id"] for row in values["selectable_plans"] if row["selected_by_default"]],
            "selected_summary_ids": [row["id"] for row in values["summaries"] if row["selected_by_default"]],
            "selected_exam_ids": [row["id"] for row in values["exams"] if row["selected_by_default"]],
        }

    def test_additive_upgrade_creates_report_table_without_touching_other_tables(self):
        engine = get_engine(self.database)
        db.ParentMeetingReport.__table__.drop(engine)
        with Session(engine) as session, session.begin():
            session.delete(session.get(db.SchemaRevision, schema.PARENT_MEETING_REPORTS_REVISION))
        self.assertTrue(schema.migrate_schema(engine))
        self.assertFalse(schema.migrate_schema(engine))
        self.assertTrue(inspect(engine).has_table("parent_meeting_reports"))
        with Session(engine) as session:
            self.assertIsNotNone(
                session.get(db.SchemaRevision, schema.PARENT_MEETING_REPORTS_REVISION)
            )

    def test_subject_filtered_dual_report_and_followup_cycle(self):
        selected_math = self._default_material_ids("S001", "数学")
        response = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "meeting_date": "2026-11-14",
                "date_range": "all",
                "meeting_goal": "renewal_prep",
                "internal_note": "家长近期关注阶段衔接安排。",
                **selected_math,
            },
        )
        self.assertEqual(200, response.status_code, response.text)
        report = response.json()["report"]
        public = str(report["parent_report"])
        self.assertNotIn("家长近期关注阶段衔接安排", public)
        self.assertNotIn("剩余课时", public)
        self.assertNotIn("续费", public)
        self.assertEqual(report["subject"], "数学")
        self.assertIn("家长近期关注阶段衔接安排", str(report["request"]))
        self.assertNotIn("36", report["teacher_brief"]["package_overview"])
        self.assertIn("12", report["teacher_brief"]["package_overview"])
        self.assertTrue(report["source_summary"]["plans"]["available"])
        self.assertTrue(report["source_summary"]["packages"]["available"])

        english_response = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "英语",
                "meeting_date": "2026-11-15",
                "date_range": "all",
                "meeting_goal": "routine_care",
                **self._default_material_ids("S001", "英语"),
            },
        )
        self.assertEqual(200, english_response.status_code, english_response.text)
        english_report = english_response.json()["report"]
        self.assertEqual(0, english_report["source_summary"]["plans"]["count"])
        self.assertEqual(1, english_report["source_summary"]["packages"]["count"])
        self.assertIn("36", english_report["teacher_brief"]["package_overview"])
        self.assertNotIn("12", english_report["teacher_brief"]["package_overview"])

        path = f'{STUDENTS}/S001/parent-meetings/{report["id"]}/minutes'
        saved = self.client.put(
            path,
            headers=HOMEROOM,
            json={
                "expected_updated_at": report["minutes_updated_at"],
                "parent_sentiment": "neutral",
                "parent_feedback": "家长希望了解每周练习安排。",
                "agreed_actions": "每周完成两次错题回顾。",
                "next_follow_up_date": "2026-12-01",
                "wechat_sync_text": "",
            },
        )
        self.assertEqual(200, saved.status_code, saved.text)
        stale = self.client.put(
            path,
            headers=HOMEROOM,
            json={
                "expected_updated_at": report["minutes_updated_at"],
                "parent_sentiment": "positive",
            },
        )
        self.assertEqual(409, stale.status_code, stale.text)

        # Minimalist minutes update preserves legacy agreed_actions & next_follow_up_date
        minimal = self.client.put(
            path,
            headers=HOMEROOM,
            json={
                "expected_updated_at": saved.json()["minutes_updated_at"],
                "parent_sentiment": "anxious",
                "parent_feedback": "家长希望加强考前节奏演练。",
            },
        )
        self.assertEqual(200, minimal.status_code, minimal.text)
        self.assertEqual("anxious", minimal.json()["parent_sentiment"])
        self.assertEqual("家长希望加强考前节奏演练。", minimal.json()["parent_feedback"])
        self.assertEqual("每周完成两次错题回顾。", minimal.json()["agreed_actions"])
        self.assertEqual("2026-12-01", minimal.json()["next_follow_up_date"])

        followup_report = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "meeting_date": "2026-11-16",
                "date_range": "since_last_meeting",
                "meeting_goal": "routine_care",
            },
        )
        self.assertEqual(200, followup_report.status_code, followup_report.text)
        self.assertIn(
            "每周完成两次错题回顾",
            followup_report.json()["report"]["parent_report"]["prior_review"],
        )

        draft = self.client.post(
            f'{STUDENTS}/S001/parent-meetings/{report["id"]}/wechat-draft',
            headers=HOMEROOM,
            json={"agreed_actions": "每周完成两次错题回顾。"},
        )
        self.assertEqual(200, draft.status_code, draft.text)
        self.assertGreaterEqual(len(draft.json()["text"]), 140)
        self.assertLessEqual(len(draft.json()["text"]), 220)
        self.assertIn("错题回顾", draft.json()["text"])

        history = self.client.get(STUDENTS + "/S001/parent-meetings", headers=HOMEROOM)
        self.assertEqual(200, history.status_code, history.text)
        original = next(item for item in history.json() if item["id"] == report["id"])
        self.assertEqual("每周完成两次错题回顾。", original["agreed_actions"])

    def test_same_day_regeneration_overwrites_and_html_and_delete(self):
        first = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "meeting_date": "2026-11-16",
                "date_range": "all",
                "meeting_goal": "routine_care",
            },
        )
        self.assertEqual(200, first.status_code, first.text)
        first_report = first.json()["report"]

        saved_minutes = self.client.put(
            f'{STUDENTS}/S001/parent-meetings/{first_report["id"]}/minutes',
            headers=HOMEROOM,
            json={
                "expected_updated_at": first_report["minutes_updated_at"],
                "parent_sentiment": "positive",
                "parent_feedback": "家长认可当前学习节奏。",
            },
        )
        self.assertEqual(200, saved_minutes.status_code, saved_minutes.text)

        second = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "meeting_date": "2026-11-16",
                "date_range": "all",
                "meeting_goal": "post_exam_recovery",
            },
        )
        self.assertEqual(200, second.status_code, second.text)
        second_report = second.json()["report"]
        self.assertEqual(first_report["id"], second_report["id"])
        self.assertEqual("post_exam_recovery", second_report["meeting_goal"])
        self.assertEqual("positive", second_report["parent_sentiment"])
        self.assertEqual("家长认可当前学习节奏。", second_report["parent_feedback"])

        listing = self.client.get(STUDENTS + "/S001/parent-meetings", headers=HOMEROOM)
        self.assertEqual(200, listing.status_code)
        self.assertEqual(1, len(listing.json()))

        # HTML endpoint renders continuous numbering (01, 02, 03...) and orphan-safe title
        parent_html = self.client.get(
            f'{STUDENTS}/S001/parent-meetings/{second_report["id"]}/html?variant=parent',
            headers=HOMEROOM,
        )
        self.assertEqual(200, parent_html.status_code, parent_html.text)
        import re
        nums = re.findall(r'<div class="block-heading"><span>(\d+)</span>', parent_html.text)
        self.assertEqual([f"{i + 1:02d}" for i in range(len(nums))], nums)
        self.assertIn('class="title-phrase"', parent_html.text)

        teacher_html = self.client.get(
            f'{STUDENTS}/S001/parent-meetings/{second_report["id"]}/html?variant=teacher',
            headers=HOMEROOM,
        )
        self.assertEqual(200, teacher_html.status_code, teacher_html.text)
        self.assertIn("内部控场资料", teacher_html.text)

        deleted = self.client.delete(
            f'{STUDENTS}/S001/parent-meetings/{second_report["id"]}',
            headers=HOMEROOM,
        )
        self.assertEqual(204, deleted.status_code, deleted.text)
        self.assertEqual([], self.client.get(STUDENTS + "/S001/parent-meetings", headers=HOMEROOM).json())

    def test_empty_multi_subject_student_is_explicitly_missing_data(self):
        profile = {
            "id": "X009",
            "name": "空档案学生",
            "subjects": ["数学", "物理"],
            "campus": "演示校区",
            "owner": "周班主任",
            "grade": "初二",
            "school": "示例中学",
            "created_at": "2026-09-02T09:00:00+08:00",
            "stage_at": "2026-09-02T09:00:00+08:00",
        }
        with main.domain.connect(main.DATABASE_NAME, write=True) as connection:
            add(connection, db.Student, id="X009", profile=main.domain.encode(profile), status="enrolled")

        response = self.client.post(
            STUDENTS + "/X009/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "date_range": "all",
                "meeting_goal": "routine_care",
                "internal_note": "先核实新的家校联系方式。",
            },
        )
        self.assertEqual(200, response.status_code, response.text)
        report = response.json()["report"]
        self.assertEqual(0, report["source_summary"]["exams"]["count"])
        self.assertEqual(0, report["source_summary"]["lessons"]["count"])
        self.assertEqual(0, report["source_summary"]["packages"]["count"])
        self.assertIn("暂无", report["teacher_brief"]["package_overview"])
        self.assertIn("课包记录", report["teacher_brief"]["package_overview"])
        self.assertIsNone(report["parent_report"]["progress"])
        self.assertEqual([], report["parent_report"]["highlights"])
        self.assertNotIn("先核实新的家校联系方式", str(report["parent_report"]))
        self.assertIn("考试与试卷", report["source_summary"]["missing_sources"])
        self.assertIn("往期家长会", report["source_summary"]["missing_sources"])

    def test_selected_material_ids_persist_and_bound_public_context(self):
        options = self.client.get(
            STUDENTS + "/S001/parent-meetings/options?subject=数学", headers=HOMEROOM
        )
        self.assertEqual(200, options.status_code, options.text)
        self.assertIn("selectable_plans", options.json())
        self.assertIn("summaries", options.json())
        response = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "date_range": "all",
                "meeting_goal": "routine_care",
            },
        )
        self.assertEqual(200, response.status_code, response.text)
        report = response.json()["report"]
        self.assertEqual([], report["request"]["selected_assessment_ids"])
        self.assertEqual(0, report["source_summary"]["selected_materials"]["assessment_count"])
        self.assertEqual(0, report["source_summary"]["selected_materials"]["exam_count"])

    def test_persisted_long_roadmap_detail_does_not_break_list_api(self):
        created = self.client.post(
            STUDENTS + "/S001/parent-meetings",
            headers=HOMEROOM,
            json={
                "subject": "数学",
                "date_range": "all",
                "meeting_goal": "routine_care",
            },
        )
        self.assertEqual(200, created.status_code, created.text)
        report_id = created.json()["report"]["id"]
        long_detail = "围绕课堂与试卷中的真实问题分步骤巩固练习，确保每次转化有据可查。" * 7
        self.assertGreater(len(long_detail), 180)
        with main.domain.connect(main.DATABASE_NAME, write=True) as connection:
            row = connection.get(db.ParentMeetingReport, report_id)
            import json
            payload = json.loads(row.parent_report_json)
            payload["roadmap"][1]["detail"] = long_detail
            row.parent_report_json = json.dumps(payload, ensure_ascii=False)
        history = self.client.get(STUDENTS + "/S001/parent-meetings", headers=HOMEROOM)
        self.assertEqual(200, history.status_code, history.text)
        matched = next(item for item in history.json() if item["id"] == report_id)
        self.assertEqual(long_detail, matched["parent_report"]["roadmap"][1]["detail"])

    def test_public_and_internal_llm_calls_receive_separate_payloads(self):
        with patch(
            "student_learning_system.services.parent_meeting_service.llm_gateway.call_json",
            side_effect=_mock_meeting_llm,
        ) as provider:
            response = self.client.post(
                STUDENTS + "/S001/parent-meetings",
                headers=HOMEROOM,
                json={
                    "subject": "数学",
                    "date_range": "all",
                    "meeting_goal": "renewal_prep",
                    "internal_note": "本次重点讨论课程衔接。",
                },
            )
        self.assertEqual(200, response.status_code, response.text)
        public_input = str(provider.call_args_list[0].args[2])
        internal_input = str(provider.call_args_list[1].args[2])
        self.assertNotIn("本次重点讨论课程衔接", public_input)
        self.assertNotIn("packages", public_input)
        self.assertIn("本次重点讨论课程衔接", internal_input)
        self.assertIn("packages", internal_input)
        self.assertNotIn("续费", str(response.json()["report"]["parent_report"]))


if __name__ == "__main__":
    unittest.main()
