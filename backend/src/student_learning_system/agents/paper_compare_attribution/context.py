import json
import re

from student_learning_system.services.student_context_service import build_student_context


def clean(value):
    if isinstance(value, dict):
        return {
            key: clean(item)
            for key, item in value.items()
            if key.lower() not in ("image", "images", "image_url", "data_url", "base64")
        }
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"data:[^\s\"'<>]+", "[图片省略]", value, flags=re.IGNORECASE)
        return re.sub(r"[A-Za-z0-9+/]{256,}={0,2}", "[图片省略]", value)
    return value


def build(connection, student_id, body):
    if len(set(body.analysis_ids)) < 2 or len(set(body.analysis_ids)) != len(body.analysis_ids):
        raise ValueError("请选择至少两份不同的试卷分析")
    context = build_student_context(connection, student_id, subject=body.subject)
    reports = {
        row["id"]: row
        for group in context["exams"].values()
        for row in group
        if row.get("id") and row.get("archived_data") and row["subject"] == body.subject
    }
    if not set(body.analysis_ids) <= reports.keys():
        raise ValueError("试卷必须已解析且属于该学生同一科目")
    selected = sorted(
        (reports[id_] for id_ in body.analysis_ids),
        key=lambda row: (row.get("exam_date") or "", row["id"]),
    )
    exams = [
        dict(
            analysis_id=row["id"],
            exam_id=row["exam_id"],
            title=row.get("exam_title") or row.get("source_name") or "入学试卷",
            exam_date=row.get("exam_date"),
            score=row["score"],
            full_score=row["full_score"],
            difficulty=row["archived_data"].get("difficulty"),
        )
        for row in selected
    ]
    dated = [exam["exam_date"] for exam in exams if exam["exam_date"]]
    start, end = (dated[0], dated[-1]) if len(dated) >= 2 else (None, None)
    evidence = []
    for row in selected:
        source = row.get("analysis_json") or row["archived_data"]
        quote = json.dumps(clean(source | {"review_status": row.get("status")}), ensure_ascii=False)
        evidence.append(
            dict(
                source_kind="paper_analysis",
                source_id=row["id"],
                occurred_on=row.get("exam_date"),
                subject=body.subject,
                quote=quote,
            )
        )
    for event in context["feedback_events"]:
        day = event["occurred_at"][:10]
        if not (start and end and start < day < end):
            continue
        source = event.get("structured_tags") or event.get("ai_analysis") or event.get("raw_note")
        if source and event["subject"] == body.subject:
            quote = clean(source)
            if event.get("status"):
                quote = (quote if isinstance(quote, dict) else {"note": quote}) | {
                    "review_status": event["status"]
                }
            evidence.append(
                dict(
                    source_kind=event["kind"],
                    source_id=event["source_id"],
                    occurred_on=day,
                    subject=body.subject,
                    quote=quote
                    if isinstance(quote, str)
                    else json.dumps(quote, ensure_ascii=False),
                )
            )
    plans = context["plans"]["pre_exam_plans"]
    seen_plans = set()
    for plan in plans:
        day = plan["confirmed_at"][:10]
        if (
            start
            and end
            and day < end
            and plan["id"] not in seen_plans
            and plan.get("exam_id") in {row["exam_id"] for row in selected}
        ):
            seen_plans.add(plan["id"])
            evidence.append(
                dict(
                    source_kind="plan",
                    source_id=plan["id"],
                    occurred_on=day,
                    subject=body.subject,
                    quote=json.dumps(clean(plan), ensure_ascii=False),
                )
            )
    return clean(dict(subject=body.subject, compared_exams=exams, evidence_refs=evidence))
