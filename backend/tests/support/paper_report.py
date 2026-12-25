from student_learning_system.agents.paper_analysis.report import PaperReport
from student_learning_system.agents.paper_analysis.schemas import PaperExtraction


def sample_report():
    questions = []
    topics = [
        "集合与逻辑",
        "函数与导数",
        "立体几何",
        "三角函数",
        "解析几何",
        "概率统计",
        "数列与新定义",
    ]
    for i, score in enumerate([5] * 8 + [6] * 3 + [5] * 3 + [13, 15, 15, 17, 17], 1):
        questions.append(
            dict(
                q_no=str(i),
                module=topics[i % 7],
                sub_topic="性质与运算",
                kp_name=r"$|AF_2|$、$a \leq 0$、$\sin \theta$"
                if i == 8
                else "根据条件求参数取值范围",
                difficulty="基础" if i < 9 else "中档" if i < 18 else "压轴",
                question_type="单选"
                if i <= 8
                else "多选"
                if i <= 11
                else "填空"
                if i <= 14
                else "解答",
                score=score,
                ratio_pct=None,
                status=None,
            )
        )
    actions = [
        dict(title=t, method="从标准方程确定焦点位置，画图后独立完成两道变式并回代检验。")
        for t in topics[:5]
    ]
    return PaperReport.model_validate(
        dict(
            paper_kpi=dict(
                title="高三数学三模",
                subject="高中数学",
                applicable_grade="高三",
                actual_grade="高二",
                exam_type="模拟考",
                total_score=150,
                got_score=130,
                lost_score=20,
                score_rate=86.7,
                duration_minutes=120,
                question_structure="19题",
                difficulty=3.64,
                difficulty_ratio=None,
                discrimination="中高区分度",
                calibration="本卷以高三阶段要求命题，提前实做时应区分未学内容和已学知识的迁移困难。",
            ),
            knowledge_distribution=dict(
                module_breakdown=[], question_types=[], difficulty_ratio=None, items=questions
            ),
            paper_evaluation=[
                dict(
                    dimension=d,
                    content="选择题考查基础概念，末两道解答题要求在多个条件之间转换，适合检验综合运用能力。",
                )
                for d in [
                    "命题质量",
                    "结构平衡性",
                    "课标符合度",
                    "区分度表现",
                    "年级适配性",
                    "上下年级衔接",
                ]
            ],
            error_focus=[
                dict(
                    q_no=str(i),
                    question_type="解答",
                    difficulty="压轴",
                    kp_name="双曲线几何性质与距离和最值",
                    loss_reason="先利用双曲线的定义将 |AF₂| 换成同一焦点的距离，再用三角不等式确定最小值，最后检查等号条件。",
                    missing_prereq=["圆的直径式方程", "双曲线的定义", "三角不等式"],
                )
                for i in [8, 18, 19]
            ],
            teaching_suggestions=dict(
                top5_points=actions,
                next_3_lessons=actions[:3],
                practice_list=["完成三道同类变式，标注使用每个条件的步骤。"],
            ),
            archive_meta=dict(
                subject="数学",
                grade="高二",
                exam_type="模拟考",
                total_score=150,
                got_score=None,
                difficulty=3.6,
                weak_points=["双曲线"],
                summary="ARCHIVE_ONLY",
                advice="练习几何转化",
            ),
        )
    )


def sample_extraction():
    report = sample_report()
    return PaperExtraction(
        total_score=150, duration_minutes=120, difficulty=3.6,
        discrimination="高", discrimination_note="中高档题检验综合迁移能力",
        questions=[q.model_dump(exclude={"ratio_pct", "status"}) for q in report.knowledge_distribution.items],
        focus_items=[dict(q_no=str(i), kp_name="双曲线几何性质与距离和最值",
                          loss_reason="可能卡在几何转化", missing_prereq="双曲线的定义",
                          is_wrong_marked=False, tested_content="动点距离最值",
                          core_attribution="建立几何转化步骤") for i in (8, 17, 18, 19)],
    )


def mock_paper_model(test, full_score=150):
    """Provide deterministic structure to workflow tests without external calls."""
    import os
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    from student_learning_system.integrations import llm_gateway

    storage = test.enterContext(TemporaryDirectory())
    test.enterContext(patch.dict(os.environ, REPORT_STORAGE_DIR=storage))
    output = sample_report()
    if full_score == 100:
        output.paper_kpi.total_score = 100
        for row in output.knowledge_distribution.items:
            row.score = 5
        output.knowledge_distribution.items[-1].score = 10
    test.enterContext(
        patch.object(
            llm_gateway,
            "call_json",
            side_effect=lambda *a, **kw: (output.model_copy(deep=True), "llm"),
        )
    )
