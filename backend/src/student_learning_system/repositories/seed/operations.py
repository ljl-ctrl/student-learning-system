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


def _seed_operations(connection):
    add_many(
        connection,
        db.LessonAttendance,
        ("lesson_id", "student_id", "occurred_on", "attendance"),
        [
            ("L001", student_id, "2026-11-16", status)
            for student_id, status in [("S001", "present"), ("S002", "present"), ("S003", "absent")]
        ],
    )
    if get_student(connection, "S008")["status"] == "enrolled":
        add(
            connection,
            db.StudentClosure,
            student_id="S008",
            final_outcome="达成阶段目标",
            reason="正常结课",
            parent_feedback="",
            referral_info="",
            closed_at="2026-11-12T16:00:00+08:00",
            closed_by="H1",
        )

__repo_exports__ = ['_seed_operations']

_register(globals(), __repo_exports__)
