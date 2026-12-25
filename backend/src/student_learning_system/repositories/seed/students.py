# ruff: noqa: F401
"""Fictional initial data split by business domain."""

from student_learning_system.models import entities as db
from student_learning_system.repositories.base_repo import add, add_many
from student_learning_system.repositories.domain_store import (
    SEEDS,
    encode,
    put_draft,
    save_exam_paper,
)
from student_learning_system.repositories.domain_store import student as get_student
from student_learning_system.services.feedback_parser import POINTS, SUBJECT

from .._repo_registry import register as _register
from .catalog_exams import _seed_catalog_exams


def _seed(connection):
    created_at = "2026-09-02T09:00:00+08:00"
    seeded_s005 = False
    for student_id, name, subjects in SEEDS:
        pending = student_id == "S004"
        profile = dict(
            id=student_id,
            name=name,
            subjects=subjects,
            campus="演示校区",
            owner="周班主任",
            grade="初一" if pending else "初二",
            school="实验中学（演示）" if pending else "示例中学",
            guardian_name=None,
            guardian_phone=None,
            consultant=None,
            gender=None,
            created_at=created_at,
            stage_at=created_at,
        )
        if student_id == "S005":
            profile.update(campus="西城分校", school="示例二中（演示）")
        add(
            connection,
            db.Student,
            id=student_id,
            profile=encode(profile),
            status="consulting" if pending else "enrolled",
        )
        if student_id == "S005":
            seeded_s005 = True
        if pending:
            put_draft(
                connection,
                student_id,
                dict(
                    questionnaire={"学习经历": "近期开始学习有理数"},
                    subject_ability={"数学": {"初始水平": "能比较整数大小，负数运算需复核"}},
                    habits_personality={"观察": "尝试独立完成例题后再提问"},
                    parent_goals={"核心诉求": "先巩固有理数运算"},
                ),
                created_at,
            )
    for student_id, recommendations, questions, notes in (
        ("S001", ["一次函数图像、增减性与应用专项"], ["确认每周可安排的课次"], "首轮谈单记录"),
        ("S004", ["先复核有理数运算，再确定课程安排"], ["确认家长的阶段目标"], "待谈单"),
    ):
        add(
            connection,
            db.Consultation,
            student_id=student_id,
            course_recommendations_json=encode(recommendations),
            open_questions_json=encode(questions),
            notes=notes,
            updated_by="C1",
            updated_at=created_at,
        )
    stages = [
        dict(
            id=code,
            name=name,
            goal=f"独立完成{name}基础题",
            kp_codes=[code],
            planned_lessons=lessons,
            acceptance_method="独立短测，正确率至少 60%",
            note="",
        )
        for (code, name), lessons in zip(POINTS.items(), (2, 2, 3), strict=True)
    ]
    add(
        connection,
        db.LearningPlan,
        id="PLAN-S001-V1",
        student_id="S001",
        version=1,
        subject=SUBJECT,
        title="一次函数教学计划",
        status="confirmed",
        stages_json=encode(stages),
        created_from="manual",
        adjustment_reason="",
        created_by="T1",
        created_at=created_at,
        confirmed_at=created_at,
        confirmed_by="T1",
    )
    _seed_catalog_exams(connection, seeded_s005=seeded_s005)

__repo_exports__ = ['_seed']

_register(globals(), __repo_exports__)
