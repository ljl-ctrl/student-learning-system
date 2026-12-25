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


def _seed_catalog_exams(connection, *, seeded_s005):
    points = [
        (code, SUBJECT, "初二", "一次函数", label, f"掌握{label}的基本方法")
        for code, label in POINTS.items()
    ]
    points += [
        ("M-04", "数学", "初一", "方程", "二元一次方程组", "用代入法或加减法求解"),
        ("M-05", "数学", "初二", "几何", "全等三角形判定", "选择判定条件并证明三角形全等"),
        ("M-06", "数学", "初二", "几何", "勾股定理应用", "利用直角三角形边长关系解决问题"),
        ("M-07", "数学", "初二", "代数", "因式分解", "提公因式或用公式分解多项式"),
        ("M-08", "数学", "初三", "方程", "一元二次方程解法", "选择配方法、公式法或因式分解法求解"),
        ("P-01", "物理", "初二", "运动", "速度与平均速度", "用路程和时间计算速度"),
        ("P-02", "物理", "初二", "力学", "牛顿第一定律与惯性", "解释物体保持运动状态的现象"),
        ("P-03", "物理", "初三", "电学", "欧姆定律基础", "分析电压、电流与电阻的关系"),
        ("P-04", "物理", "初二", "光学", "凸透镜成像规律", "根据物距判断像的性质"),
        ("E-01", "英语", "初二", "语法", "一般过去时与现在完成时", "根据语境辨析并使用两种时态"),
        ("E-02", "英语", "初三", "语法", "定语从句基础", "识别先行词并选择关系词"),
        ("E-03", "英语", "初二", "阅读", "阅读理解主旨题", "提炼段落和篇章的中心意思"),
        ("E-04", "英语", "初二", "阅读", "完形填空语境推断", "结合上下文线索确定词义"),
    ]
    add_many(
        connection,
        db.KnowledgePoint,
        ("code", "subject", "grade", "module", "label", "description", "sort_order"),
        [(*point, order) for order, point in enumerate(points, 1)],
    )
    history = (
        (
            "S001",
            "K1",
            "2026-11-02",
            "feedback",
            "understood",
            "unrated",
            None,
            None,
            "我听懂了",
            "未做独立检测",
        ),
        ("S001", "K2", "2026-11-09", "practice", "unexpressed", "weak", 0, 2, "", "零分≠未检测"),
        (
            "S001",
            "M-04",
            "2026-10-19",
            "assessment",
            "unexpressed",
            "partial",
            2,
            3,
            "",
            "基础题仍有错漏",
        ),
        (
            "S001",
            "M-04",
            "2026-11-09",
            "practice",
            "understood",
            "mastered",
            3,
            3,
            "",
            "独立完成复测",
        ),
        (
            "S002",
            "K1",
            "2026-11-02",
            "practice",
            "understood",
            "mastered",
            3,
            3,
            "",
            "独立完成图像题",
        ),
        (
            "S002",
            "K1",
            "2026-11-10",
            "practice",
            "understood",
            "mastered",
            3,
            3,
            "",
            "变式复测通过",
        ),
    )
    for index, (
        student,
        code,
        day,
        kind,
        report,
        judgment,
        correct,
        total,
        quote,
        note,
    ) in enumerate(history, 1):
        add(
            connection,
            db.KnowledgeHistory,
            id=f"KH-{index}",
            student_id=student,
            kp_code=code,
            occurred_at=f"{day}T10:00:00+08:00",
            source_kind=kind,
            source_id=f"DEMO-KH-{index}",
            taught=1,
            self_report=report,
            teacher_judgment=judgment,
            check_correct=correct,
            check_total=total,
            quote=quote,
            note=note,
        )
    exams = (
        ("EX-2026-T1-MID", "上学期期中", "midterm_1", "2026-11-12", "completed"),
        ("EX-2027-T1-FIN", "上学期期末", "final_1", "2027-01-18", "upcoming"),
        ("EX-2027-T2-MID", "下学期期中", "midterm_2", "2027-04-22", "upcoming"),
        ("EX-2027-T2-FIN", "下学期期末", "final_2", "2027-06-28", "upcoming"),
    )
    add_many(
        connection,
        db.Exam,
        (
            "id",
            "title",
            "exam_type",
            "exam_date",
            "academic_year",
            "region",
            "school",
            "grade",
            "subjects_json",
            "status",
        ),
        [
            (
                exam_id,
                f"2026-2027 {title}",
                kind,
                day,
                "2026-2027",
                "",
                "",
                "初二",
                encode(["数学", "物理", "英语"]),
                status,
            )
            for exam_id, title, kind, day, status in exams
        ],
    )
    rules = (
        ("pre_14_progress", "考前 14 天进度检查", -14),
        ("pre_7_review", "考前 7 天复习清单", -7),
        ("exam_day_create", "考试当天建档", 0),
        ("post_3_collect", "考后 3 天催收试卷", 3),
        ("post_7_collect", "考后 7 天二次催收试卷", 7),
    )
    add_many(
        connection,
        db.ReminderRule,
        ("id", "code", "label", "offset_days", "enabled"),
        [
            (values[0], values[1], values[2], values[3], 1)
            for values in [(code, code, label, offset) for code, label, offset in rules]
        ],
    )
    # F3A's collection reminder intentionally starts with S001 math missing.
    submissions = (
        ("S001", "数学", "missing", None),
        ("S001", "英语", "uploaded", None),
        ("S002", "数学", "analyzed", 86),
        ("S003", "数学", "analyzed", 92),
    )
    if seeded_s005:
        submissions += (("S005", "数学", "missing", None), ("S005", "物理", "missing", None))
    add_many(
        connection,
        db.ExamSubmission,
        ("exam_id", "student_id", "subject", "status", "score", "full_score", "updated_at", "note"),
        [
            (
                "EX-2026-T1-MID",
                student,
                subject,
                status,
                score,
                100 if score is not None else None,
                "2026-11-15T10:00:00+08:00",
                "",
            )
            for student, subject, status, score in submissions
        ],
    )

__repo_exports__ = ['_seed_catalog_exams']

_register(globals(), __repo_exports__)
