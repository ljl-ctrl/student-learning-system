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


def _seed_exam_reviews(connection):
    from student_learning_system.services.exam_review_service import DEFAULT_SCHEDULE, retest_todos

    exam_id = "EX-2026-T1-MID"
    day = "2026-11-16"
    timestamp = f"{day}T10:00:00+08:00"
    add_many(
        connection,
        db.ReviewEvidence,
        ("id", "student_id", "kp_code", "occurred_at", "evidence_json"),
        (
            (
                "DEMO-K3-BASICS",
                "S001",
                "K3",
                "2026-11-10T10:00:00+08:00",
                encode(
                    dict(
                        source_kind="practice",
                        source_id="DEMO-K3-BASICS",
                        taught=True,
                        teacher_judgment="mastered",
                        check_correct=2,
                        check_total=2,
                        note="独立完成两道基础题",
                    )
                ),
            ),
            (
                "DEMO-L001-ATTENDANCE",
                "S003",
                "K1",
                "2026-11-02T10:00:00+08:00",
                encode(
                    dict(
                        source_kind="attendance",
                        source_id="L001",
                        attendance="absent",
                        note="考前演示出勤快照：学生请假，未参加该知识点教学。",
                    )
                ),
            ),
        ),
    )
    question = dict(
        q_no="1",
        kp_code="K1",
        stem="根据两点画出一次函数的图像。",
        score=2,
        full_score=8,
        approved_for_parent=True,
    )
    sample = [
        question,
        dict(q_no="2", kp_code="K2", stem="判断函数的增减性并说明依据。", score=2, full_score=8),
        dict(
            q_no="3",
            kp_code="K3",
            stem="比较两个计费方案并说明选择条件。",
            score=2,
            full_score=10,
            item_type="application",
        ),
        dict(
            q_no="4",
            kp_code="M-04",
            stem="解方程组并验算。",
            score=0,
            full_score=6,
            observed_error="calculation",
            observation_note="答卷第二行移项后未改变符号。",
        ),
    ]
    for student_id, score, questions in (
        ("S001", 74, sample),
        ("S003", 92, [dict(question, score=0)]),
    ):
        save_exam_paper(
            connection,
            (exam_id, student_id, SUBJECT),
            score,
            100,
            "manual",
            "期中数学演示卷.pdf",
            questions,
            timestamp=timestamp,
        )
    add(
        connection,
        db.Remediation,
        id="REM-SEED-1",
        student_id="S001",
        exam_id=exam_id,
        subject=SUBJECT,
        q_no="2",
        kp_code="K2",
        kp_label=POINTS["K2"],
        error_reason="已讲但掌握不足",
        assigned_teacher="T1",
        status="pending",
        schedule_days_json=encode(DEFAULT_SCHEDULE),
        retest_todos_json=encode(retest_todos(day, DEFAULT_SCHEDULE)),
        variation_note="",
        created_at=timestamp,
        updated_at=timestamp,
    )

__repo_exports__ = ['_seed_exam_reviews']

_register(globals(), __repo_exports__)
