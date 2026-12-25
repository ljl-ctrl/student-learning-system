"""Explicit, atomic import of the three fictional cases. Never run on API startup."""

import os
from datetime import date

from student_learning_system.config import load_environment
from student_learning_system.examples.cases import CASES
from student_learning_system.models import entities as db
from student_learning_system.repositories import domain_store as store
from student_learning_system.repositories.domain_store import encode
from student_learning_system.repositories.orm_helpers import add, lock_or_create
from student_learning_system.services import meeting_renewal_service as meetings
from student_learning_system.services.assessment_service import (
    TITLES,
    BaselineSnapshot,
    Reports,
    StudentProfile,
    normalize_reports,
)
from student_learning_system.services.plan_service import LearningPlan

SCHOOL = "云溪实验中学（演示）"
MONTHLY = "EX-XQ-DEMO-OCT"
MIDTERM = "EX-2026-T1-MID"


def stamp(day, hour=16):
    return f"2026-{day}T{hour:02d}:00:00+08:00"


def add_profile(connection, case):
    student_id, subject = case["id"], case["subject"]
    profile = StudentProfile(
        id=student_id,
        name=case["name"] + "（演示）",
        gender=case["gender"],
        subjects=[subject],
        owner="周班主任",
        consultant="王顾问",
        guardian_name=case["guardian"],
        guardian_phone="000-0000-" + student_id[1:].zfill(4),
        campus=case["campus"],
        grade="初二",
        school=SCHOOL,
        status="consulting",
        created_at=stamp("09-03", 9),
    )
    fields = profile.model_dump(mode="json", exclude={"status"})
    fields["stage_at"] = fields["created_at"]
    add(connection, db.Student, id=student_id, profile=encode(fields), status="enrolled")
    data = dict(
        questionnaire={"学习经历与自述": case["history"]},
        subject_ability={subject: {"入学表现": case["diagnosis"], "需巩固": case["weakness"]}},
        habits_personality={"课堂观察": case["before"]},
        parent_goals={"阶段诉求": case["goal"]},
    )
    goals = [stage[1] for stage in case["stages"]]
    checks = [stage[2] for stage in case["stages"]]
    summaries = [
        (case["diagnosis"], [case["history"], case["before"]]),
        (case["weakness"], goals),
        ("先" + goals[0] + "，再" + goals[1] + "。", checks),
        (case["goal"], ["期中后结合课堂原稿和试卷复盘，再确定下一阶段安排。"]),
    ]
    reports = normalize_reports(
        Reports.model_validate(
            {
                key: dict(title=title, summary=summary, key_points=points)
                for (key, title), (summary, points) in zip(TITLES.items(), summaries, strict=True)
            }
        )
    )
    snapshot = dict(
        student=profile.model_dump(mode="json"),
        assessment=data,
        reports=reports.model_dump(mode="json"),
        frozen_at=stamp("09-03"),
        frozen_by="H1",
    )
    snapshot["snapshot_hash"] = store.digest(snapshot)
    BaselineSnapshot.model_validate(snapshot)
    store.freeze(connection, student_id, snapshot, data)
    store.put_habits(connection, student_id, {"课堂观察": case["after"]}, stamp("11-14", 18))
    add(
        connection,
        db.Consultation,
        student_id=student_id,
        course_recommendations_json=encode(goals),
        open_questions_json=encode(["请家长确认期中复盘后的练习时间。"]),
        notes=case["goal"],
        updated_by="C1",
        updated_at=stamp("09-04"),
    )
    stages = [
        dict(
            id=f"{student_id}-{index}",
            name=title,
            goal=goal,
            acceptance_method=check,
            planned_lessons=count,
        )
        for index, (title, goal, check, count) in enumerate(case["stages"], 1)
    ]
    plan = LearningPlan(
        id="PLAN-" + student_id,
        student_id=student_id,
        version=1,
        subject=subject,
        title=subject + " · " + "与".join(stage["name"] for stage in stages),
        status="confirmed",
        stages=stages,
        created_from="assessment",
        created_by="T1",
        created_at=stamp("09-05"),
        confirmed_at=stamp("09-06"),
        confirmed_by="T1",
    )
    add(
        connection,
        db.LearningPlan,
        id=plan.id,
        student_id=student_id,
        version=1,
        subject=subject,
        title=plan.title,
        status="confirmed",
        stages_json=encode(stages),
        created_from="assessment",
        adjustment_reason="",
        created_by="T1",
        created_at=stamp("09-05"),
        confirmed_at=stamp("09-06"),
        confirmed_by="T1",
    )
    add(
        connection,
        db.StudentPackage,
        id="PKG-" + student_id,
        student_id=student_id,
        subjects_json=encode([subject]),
        remaining_lessons=case["balance"],
        weekly_rate=case["rate"],
        unit="课时",
        as_of="2026-11-16",
        source="demo_seed",
        goal_reached=0,
    )


def add_lessons(connection, case):
    student_id = case["id"]
    for index, (day, (performance, homework, todo)) in enumerate(
        zip(["10-09", "10-16", "11-04", "11-14"], case["lessons"], strict=True)
    ):
        topic = case["stages"][index // 2][0]
        source = f"FB-{student_id}-{index + 1}"
        raw = f"{case['subject']} · {topic}。{performance}课后练习：{homework}"
        event = dict(
            kind="feedback",
            source_id=source,
            occurred_at=stamp(day),
            revision=1,
            subject=case["subject"],
            topic=topic,
            text=raw,
            raw_note=raw,
            observations=[],
            summary=topic + " · " + performance,
            next_action=todo,
            internal_evidence=dict(
                classroom_performance=performance,
                homework_assigned=homework,
                next_lesson_todo=todo,
                risk_flags=[],
            ),
            parent_wechat_final=f"{case['guardian']}，您好！今天练习了{topic}。{performance}回家后请孩子{homework}",
        )
        add(
            connection,
            db.StudentEvent,
            source_id=source,
            student_id=student_id,
            occurred_at=stamp(day),
            event=encode(event),
        )
        add(
            connection,
            db.LessonAttendance,
            lesson_id=source,
            student_id=student_id,
            occurred_on=stamp(day)[:10],
            attendance="present",
        )


def add_papers(connection, case):
    student_id, subject = case["id"], case["subject"]
    for exam_id, day, scores in zip(
        (MONTHLY, MIDTERM), ("10-22", "11-12"), case["papers"], strict=True
    ):
        questions = []
        for index, ((score, stem, note), maximum) in enumerate(
            zip(scores, (20, 20, 30, 30), strict=True), 1
        ):
            questions.append(
                dict(
                    q_no=str(index),
                    score=score,
                    full_score=maximum,
                    stem=stem,
                    item_type="basic" if index < 3 else "application",
                    observation_note=note,
                    approved_for_parent=True,
                    error_reason=None
                    if score == maximum
                    else "审题或计算过程错误"
                    if index < 3
                    else "基础掌握但综合应用不足",
                )
            )
        total = sum(item["score"] for item in questions)
        exam = store.exam(connection, exam_id)
        if subject not in exam["subjects"] or exam["exam_date"] != stamp(day)[:10]:
            raise ValueError("考试信息不一致，已中止导入")
        key = (exam_id, student_id, subject)
        store.save_exam_paper(
            connection,
            key,
            total,
            100,
            "manual",
            exam["title"] + subject + "（模拟卷）",
            questions,
            timestamp=stamp(day),
        )
        paper = connection.get(db.ExamPaper, key)
        paper.parent_report_approved, paper.approved_by = 1, "T1"
        paper.approved_at = paper.updated_at = stamp(day, 18)
        store.sync_paper_submission(connection, key, "communicated", total, 100, stamp(day, 18))


def add_communication(connection, case, prior, briefing=None):
    student_id = case["id"]
    question, action = case["first" if prior else "follow"]
    mid = f"MTG-{student_id}-" + ("OCT" if prior else "NOV")
    day, due = ("10-25", "2026-10-28") if prior else ("11-15", "2026-11-23")
    commitment = dict(content=action, owner="陈老师", due_on=due)
    adjustment = case["lessons"][1 if prior else 3][2]
    notes = dict(
        new_parent_needs=[question],
        commitments=[commitment],
        teaching_adjustments=[adjustment],
        next_followup_date=due,
    )
    reply = case["lessons"][1][0] if prior else case["takeaway"]
    text = f"{case['guardian']}问：“{question}” 周班主任反馈，{reply}陈老师将在{due}前{action}"
    add(
        connection,
        db.Meeting,
        id=mid,
        student_id=student_id,
        meeting_date=stamp(day)[:10],
        date_from="2026-09-03" if briefing else None,
        date_to="2026-11-15" if briefing else None,
        briefing_json=encode(briefing) if briefing else None,
        transcript=text,
        extracted_json=encode(notes),
        mode="mock_fallback",
        created_by="H1",
        created_at=stamp(day),
    )
    add(
        connection,
        db.Promise,
        id="PRM-" + mid,
        student_id=student_id,
        meeting_id=mid,
        content=action,
        owner="陈老师",
        due_on=due,
        status="done" if prior else "in_progress",
        created_at=stamp(day),
        updated_at=stamp("10-28" if prior else "11-16"),
    )


def add_reports(connection, case):
    student_id = case["id"]
    profile = store.student(connection, student_id)
    add_communication(connection, case, True)
    start, end = meetings.month_bounds("2026-10")
    october = meetings.StudentEvidence(connection, profile, None, None, end)
    report = meetings.build_monthly_report(october, start, end)
    add(
        connection,
        db.MonthlyReport,
        student_id=student_id,
        month="2026-10",
        report_json=report.model_dump_json(),
        mode="mock_fallback",
        created_at=stamp("10-31"),
    )
    day = date(2026, 11, 15)
    data = meetings.StudentEvidence(connection, profile, None, None, day)
    report, _ = meetings.generate_briefing(data, date(2026, 9, 3), day)
    report.exam_changes.conclusion = case["takeaway"]
    report.suggestions = [case["lessons"][-1][2], case["home"], case["follow"][1]]
    for question in report.predicted_questions:
        sources = {item.source for item in question.evidence_chain}
        if "baseline" in sources:
            question.reference_answer = report.baseline_comparison
        if "exam_paper" in sources:
            question.reference_answer = (
                case["takeaway"] + "两次试卷难度未统一，需结合答题过程判断。"
            )
    add_communication(connection, case, False, report.model_dump(mode="json"))


def seed(database):
    if os.getenv("LLM_API_KEY"):
        raise RuntimeError("示例生成仅限离线运行")
    with store.connect(database, write=True) as connection:
        state = lock_or_create(connection, db.SeedState, "examples", completed=0)
        existing = [store.student(connection, case["id"]) for case in CASES]
        if any(existing):
            if all(
                profile
                and profile["name"] == case["name"] + "（演示）"
                and profile["school"] == SCHOOL
                for profile, case in zip(existing, CASES, strict=True)
            ):
                state.completed = 1
                return 0
            raise ValueError("示例编号已被占用，未覆盖任何资料")
        if not store.add_exam(
            connection,
            dict(
                id=MONTHLY,
                title="云溪十月月考",
                exam_type="monthly",
                exam_date="2026-10-22",
                academic_year="2026-2027",
                region="广州",
                school=SCHOOL,
                grade="初二",
                subjects=[case["subject"] for case in CASES],
                status="completed",
            ),
        ):
            raise ValueError("月考编号已被占用，未覆盖任何资料")
        for case in CASES:
            add_profile(connection, case)
            add_lessons(connection, case)
            add_papers(connection, case)
            add_reports(connection, case)
        state.completed = 1
        return len(CASES)


def main():
    load_environment()
    os.environ["LLM_API_KEY"] = ""
    print("新增演示学生", seed(store.database_name()))


if __name__ == "__main__":
    main()
