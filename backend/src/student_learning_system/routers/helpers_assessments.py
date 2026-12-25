# Domain-specific route helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403


def _ensure_report_asset(connection, student_id, report_id, role):
    require_student(connection, student_id, role)
    record = domain.diagnostic_report_asset(connection, student_id, report_id)
    if record is None:
        raise BusinessError(404, "DIAGNOSTIC_REPORT_NOT_FOUND", "没有该学情诊断报告")
    directory = report_pdf_service.asset_directory(student_id, report_id)
    pdf_path = directory / "report.pdf"
    if pdf_path.resolve().parent != directory:
        raise BusinessError(404, "REPORT_NOT_FOUND", "报告路径无效")
    record["pdf_path"] = str(pdf_path)
    try:
        previews = json.loads(record.get("preview_images") or "[]")
    except (TypeError, ValueError):
        previews = []
    if (
        not pdf_path.is_file()
        or not previews
        or any(not (directory / f"page_{n}.png").is_file() for n in range(1, len(previews) + 1))
    ):
        if not record.get("report_html"):
            raise BusinessError(
                404, "DIAGNOSTIC_REPORT_PDF_NOT_FOUND", "该报告缺少可渲染的 HTML 内容"
            )
        assets = report_pdf_service.ensure_report_assets(
            record["report_html"], student_id, report_id
        )
        record.update(assets)
        record["template_version"] = record.get("template_version") or "v3"
        domain.update_diagnostic_assets(connection, student_id, report_id, assets)
    return record


def consultation_context(connection, student_id):
    snapshot = domain.baseline(connection, student_id)
    if snapshot is not None:
        return snapshot["assessment"], snapshot, "baseline"
    draft = domain.assessment(connection, student_id, "draft")
    return domain.merge_dimensions(draft, {}), None, "draft" if draft is not None else "none"


def diagnostic_profile(profile):
    return {
        key: profile[key]
        for key in ("id", "name", "grade", "school", "subjects", "core_needs")
        if key in profile
    }
