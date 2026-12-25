from student_learning_system.resources.report_config import SCORE_RULES
from student_learning_system.services import diagnostic_service as diagnostic


def compact_papers(papers):
    return [
        {
            **{
                key: paper.get(key)
                for key in ("id", "subject", "subject_id", "archived_data", "status")
            },
            "analysis_json": {
                key: diagnostic.mapping(paper.get("analysis_json")).get(key)
                for key in (
                    "paper_meta",
                    "question_type_rows",
                    "questions",
                    "difficulty_ratio",
                    "knowledge_distribution",
                    "focus_items",
                    "archived_data",
                )
            },
            "filename": paper.get("filename") or paper.get("source_name"),
            "text": None if paper.get("analysis_json") else paper.get("text") or paper.get("paper_text"),
        }
        for paper in papers
        if isinstance(paper, dict)
        and (paper.get("analysis_json") or paper.get("archived_data") or paper.get("text"))
    ]


def _legacy_extraction(paper):
    """Adapt earlier baseline records that already hold a standalone paper JSON."""
    analysis = dict(paper.get("analysis_json") or {})
    report = paper.get("report_json") or {}
    if report and not analysis.get("question_type_rows"):
        from student_learning_system.agents.paper_analysis.scoring import pct

        distribution = report.get("knowledge_distribution") or {}
        items = distribution.get("items") or []
        total = (report.get("paper_kpi") or {}).get("total_score")
        if total:
            analysis["question_type_rows"] = [
                dict(type_name=row["question_type"], count=row["count"], score=row["score"],
                     ratio_pct=pct(row["score"], total),
                     modules_and_features="、".join(dict.fromkeys(q["kp_name"] for q in items
                                                                 if q["question_type"] == row["question_type"])))
                for row in distribution.get("question_types") or []
            ]
        gradient = distribution.get("difficulty_ratio") or {}
        analysis["difficulty_ratio"] = {label: gradient[key] for label, key in
                                        (("基础", "basic"), ("中档", "middle"), ("压轴", "hard")) if key in gradient}
    return {**paper, "analysis_json": analysis}


def baseline_papers(connection, student_id):
    from student_learning_system.repositories import domain_store

    return compact_papers([_legacy_extraction(paper) for paper in domain_store.paper_analysis_reports(connection, student_id)
                           if paper.get("stage") == "baseline" and paper.get("exam_id") is None])


def _sheet_data(ability, subjects):
    top_level = ability.get("sheet_data")
    if isinstance(top_level, dict):
        top_ctrl = top_level.get("ctrl", top_level.get("sheet_ctrl", {}))
        top_train = top_level.get("train", top_level.get("sheet_train", {}))
        top_note = top_level.get("note", top_level.get("sheet_note"))
    else:
        top_ctrl, top_train, top_note = {}, {}, None
    result = []
    for row in subjects:
        result.append(
            {
                "subject": row.get("display_subject") or row.get("label"),
                "sheet_ctrl": row.get("sheet_ctrl") or top_ctrl or {},
                "sheet_train": row.get("sheet_train") or top_train or {},
                "sheet_note": row.get("sheet_note") or top_note,
            }
        )
    return result


def _personality_answers(answers):
    result = []
    for question in diagnostic.CATALOG.get("personality", []):
        number = str(question.get("id"))
        result.append(
            {
                "question_no": question.get("id"),
                "question": question.get("title") or question.get("question"),
                "selected": answers.get(number),
                "options": [
                    {
                        "label": item.get("label"),
                        "text": item.get("text"),
                        "color": item.get("type"),
                    }
                    for item in question.get("choices", [])
                ],
            }
        )
    return result


def _rank_percent(rank):
    if isinstance(rank, str) and "/" in rank:
        try:
            current, total = (float(item.strip()) for item in rank.split("/", 1))
            if total > 0 and 0 <= current <= total:
                return round(current / total * 100, 1)
        except ValueError:
            pass
    if isinstance(rank, (int, float)) and rank > 0:
        return round(float(rank), 1)
    return None


def _deterministic_metrics(rows, scores, answers, habits):
    normalized = []
    for row in rows:
        current = diagnostic.score(row, "recent")
        usual = diagnostic.score(row, "usual")
        target = diagnostic.score(row, "target")
        rank_pct = _rank_percent(row.get("rank"))
        current_score = diagnostic.number(row.get("recent_score"))
        target_score = diagnostic.number(row.get("target_score"))
        normalized.append(
            {
                "subject": row.get("label"),
                "current_rate": current,
                "usual_rate": usual,
                "target_rate": target,
                "rank_percent": rank_pct,
                "rank_label": f"? {rank_pct:.1f}%" if rank_pct is not None else None,
                "target_gap": round(target_score - current_score, 1)
                if target_score is not None and current_score is not None
                else None,
                "usual_fluctuation": round(
                    abs(current_score - diagnostic.number(row.get("usual_score"))), 1
                )
                if current_score is not None
                and diagnostic.number(row.get("usual_score")) is not None
                else None,
            }
        )
    dominant, counts, hint = diagnostic.personality_summary(answers)
    return {
        "personality_color": dominant,
        "personality_counts": counts,
        "personality_hint": hint,
        "radar_scores": scores,
        "score_rates": normalized,
        "sheet_data": _sheet_data({}, rows),
    }


def build(profile, assessment, papers):
    habits, answers = diagnostic.habits_answers(assessment)
    color, counts, hint = diagnostic.personality_summary(answers)
    ability = diagnostic.mapping(assessment.get("subject_ability"))
    rows = diagnostic.subject_rows(profile, ability)
    personality = diagnostic.mapping(assessment.get("habits_personality"))
    if not personality:
        personality = diagnostic.mapping(assessment.get("personality"))
    nested_personality = diagnostic.mapping(personality.get("personality"))
    if nested_personality:
        personality = personality | nested_personality
    goals = diagnostic.mapping(assessment.get("parent_goals"))
    sheet_rows = _sheet_data(ability, rows)
    assessment_copy = assessment | {
        "subject_ability": {
            **{
                key: value
                for key, value in ability.items()
                if key not in ("subjects", "entrance_papers")
            },
            "subjects": [
                {
                    **{key: value for key, value in row.items() if key != "mastery_points"},
                    **next(
                        (
                            item
                            for item in sheet_rows
                            if item["subject"] == row.get("display_subject")
                        ),
                        {},
                    ),
                }
                for row in rows
            ],
        },
        "habits_personality": personality
        | {
            "habits": habits,
            "answers": answers,
            "personality_answers": _personality_answers(answers),
        },
        "parent_goals": goals | {"core_needs": diagnostic.parent_needs(profile, assessment)},
        "sheet_data": sheet_rows,
    }
    scores = diagnostic.radar_scores(answers, habits)
    metrics = _deterministic_metrics(rows, scores, answers, habits)
    metrics["sheet_data"] = sheet_rows
    return dict(
        regional_score_rules=SCORE_RULES,
        profile=profile,
        assessment=assessment_copy,
        baseline_papers=compact_papers(papers),
        habits=habits,
        mastery_points=[(row.get("knowledge_self_assessment") or row.get("mastery") or {}) for row in rows],
        personality_answers=_personality_answers(answers),
        sheet_data=sheet_rows,
        metrics=metrics,
    )
