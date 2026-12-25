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


def _seed_meetings_renewals(connection):
    seeded = set()
    for student_id, name, grade, campus, school, subjects, status in (
        (
            "S006",
            "小宇（演示）",
            "初三",
            "演示校区",
            "示例三中（演示）",
            ["数学", "物理"],
            "enrolled",
        ),
        ("S007", "小知（演示）", "初二", "西城分校", "示例二中（演示）", ["数学"], "enrolled"),
        ("S008", "小满（演示）", "初三", "演示校区", "示例中学", ["数学"], "enrolled"),
    ):
        profile = dict(
            id=student_id,
            name=name,
            grade=grade,
            campus=campus,
            school=school,
            subjects=subjects,
            owner="周班主任",
            guardian_name=None,
            guardian_phone=None,
            consultant=None,
            gender=None,
            created_at="2026-09-02T09:00:00+08:00",
            stage_at="2026-09-02T09:00:00+08:00",
        )
        add(connection, db.Student, id=student_id, profile=encode(profile), status=status)
        if get_student(connection, student_id)["name"] == name:
            seeded.add(student_id)
    for student_id, subject, remaining, rate in (
        ("S001", "数学", 12, 3),
        ("S001", "英语", 36, 2),
        ("S002", "数学", 20, 2),
        ("S003", "数学", 14, 2),
        ("S005", "数学", 6, 2),
        ("S006", "数学", 10, 2),
        ("S007", "数学", 3, 2),
        ("S008", "数学", 0, 2),
    ):
        if student_id >= "S006" and student_id not in seeded:
            continue
        subject_code = "EN" if subject == "英语" else "MATH"
        add(
            connection,
            db.StudentPackage,
            id=f"PKG-SEED-{student_id}-{subject_code}",
            student_id=student_id,
            subjects_json=encode([subject]),
            remaining_lessons=remaining,
            weekly_rate=rate,
            unit="课时",
            as_of="2026-11-16",
            source="demo_seed",
            goal_reached=int(student_id == "S008"),
        )
    for number, student_id, day, owner, due, content, actor in (
        (1, "S001", "2026-11-12", "陈老师", "2026-11-23", "提供一次函数应用题专项练习", "T1"),
        (2, "S006", "2026-11-05", "周班主任", "2026-11-10", "跟进数学练习安排并回复家长", "H1"),
    ):
        if student_id == "S006" and student_id not in seeded:
            continue
        meeting_id = f"MTG-SEED-{number}"
        stamp = day + "T16:00:00+08:00"
        transcript = f"{owner}承诺于{due}前{content}。"
        extracted = dict(
            new_parent_needs=[],
            commitments=[dict(content=content, owner=owner, due_on=due)],
            teaching_adjustments=[],
            next_followup_date=None,
        )
        add(
            connection,
            db.Meeting,
            id=meeting_id,
            student_id=student_id,
            meeting_date=day,
            date_from=None,
            date_to=None,
            briefing_json=None,
            transcript=transcript,
            extracted_json=encode(extracted),
            mode="mock_fallback",
            created_by=actor,
            created_at=stamp,
        )
        add(
            connection,
            db.Promise,
            id=f"PRM-SEED-{number}",
            student_id=student_id,
            meeting_id=meeting_id,
            content=content,
            owner=owner,
            due_on=due,
            status="open",
            created_at=stamp,
            updated_at=stamp,
        )

__repo_exports__ = ['_seed_meetings_renewals']

_register(globals(), __repo_exports__)
