"""Schema creation and resumable migration from the original MySQL schema.

DDL and trigger definitions are the intentional non-ORM SQL boundary. MySQL DDL
implicitly commits: run migrations with the application stopped and a backup.
Business rows are copied/updated through ORM mappings, never through SQL strings.
"""

import hashlib
import json
import re
from collections import defaultdict
from importlib.resources import files
from uuid import uuid4

from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.orm import Session, registry

from student_learning_system.models.entities import (
    Base,
    DiagnosticReport,
    EnrollmentReport,
    SchemaRevision,
    TeachingPlan,
    TeachingPlanAdjustment,
    TeachingPlanGroup,
    normalized_phone,
)

ORM_REVISION = "0001_sqlalchemy"
PACKAGE_REVISION = "0002_profile_packages"
PHASE_A_REVISION = "0003_profile_4tab_phase_a"
PREVIOUS_REVISION = "0004_profile_4tab_phase_b"
PHASE_C_REVISION = "0005_profile_4tab_phase_c"
STUDENT_STAGES_REVISION = "0006_student_stages"
LLM_GATEWAY_REVISION = "0007_llm_gateway"
FOUR_AGENTS_REVISION = "0008_four_agents"
REPORT_PDF_ASSETS_REVISION = "0009_report_pdf_assets"
PAPER_REPORTS_REVISION = "0010_paper_reports"
# Keep the gateway revision export for existing callers. Schema readiness requires
# the new revision as well.
REVISION = LLM_GATEWAY_REVISION
ALIGNMENT_REVISION = "0011_alignment_workflow"
TEACHING_PLANS_REVISION = "0012_teaching_plans"
CURRENT_REVISION = "0013_enrollment_reports"
ALIGNMENT_MATERIALS_REVISION = "0014_alignment_materials"
PLAN_GROUPS_REVISION = "0015_teaching_plan_groups"
STUDENT_LIFECYCLE_STAGES_REVISION = "0016_student_lifecycle_stages"
PARENT_MEETING_REPORTS_REVISION = "0017_parent_meeting_reports"
AI_COACH_REVISION = "0018_ai_coach"
PARENT_MEETING_DEDUP_REVISION = "0019_parent_meeting_dedup"
REVISIONS = (
    ORM_REVISION,
    PACKAGE_REVISION,
    PHASE_A_REVISION,
    PREVIOUS_REVISION,
    PHASE_C_REVISION,
    STUDENT_STAGES_REVISION,
    REVISION,
    FOUR_AGENTS_REVISION,
    REPORT_PDF_ASSETS_REVISION,
    PAPER_REPORTS_REVISION,
    ALIGNMENT_REVISION,
    TEACHING_PLANS_REVISION,
    CURRENT_REVISION,
    ALIGNMENT_MATERIALS_REVISION,
    PLAN_GROUPS_REVISION,
    STUDENT_LIFECYCLE_STAGES_REVISION,
    PARENT_MEETING_REPORTS_REVISION,
    AI_COACH_REVISION,
    PARENT_MEETING_DEDUP_REVISION,
)
SUMMARY_COLUMNS = {
    "source_report_id": "VARCHAR(64)",
    "source_kind": "VARCHAR(32)",
}
PAPER_COLUMNS = {
    "analysis_json": "LONGTEXT",
    "stage": "VARCHAR(20)",
    "report_json": "LONGTEXT",
    "pdf_path": "VARCHAR(512)",
    "preview_images": "LONGTEXT",
    "got_score": "DOUBLE",
    "total_score": "DOUBLE",
    "lost_score": "DOUBLE",
}
ALIGNMENT_COLUMNS = {
    "materials_snapshot": "LONGTEXT",
    "advisor_note": "LONGTEXT",
    "parent_report_text": "LONGTEXT",
}

TRIGGERS = tuple(
    statement.strip()
    for statement in files("student_learning_system.resources")
    .joinpath("mysql_triggers.sql")
    .read_text(encoding="utf8")
    .split(";")
    if statement.strip()
)


def _migrate_student_stages(session):
    from student_learning_system.models import entities as db
    from student_learning_system.models.student_stage import STAGES
    from student_learning_system.repositories import domain_store as domain

    # Resolve using the same evidence as reads. Do not touch assessment snapshots.
    for row, frozen, registration, package in session.execute(
        select(db.Student, *domain._stage_evidence()).where(db.Student.status.not_in(STAGES))
    ):
        resolved = domain._profile(row, frozen, registration, package)
        if not resolved["stage"]:
            print(f"{row.id} 待确认：{resolved['stage_review']}")
            continue
        data = json.loads(row.profile)
        row.status = resolved["stage"]
        data.pop("stage", None)
        data["stage_at"] = resolved["stage_at"] or data.get("created_at")
        data["next_followup_date"] = resolved["next_followup_date"]
        row.profile = domain.encode(data)
        if registration is not None:
            session.get(db.Consultation, row.id).enrollment_status = None


def _backfill_enrollment_reports(session):
    reports = session.scalars(
        select(DiagnosticReport).where(
            DiagnosticReport.report_html != "",
            ~select(EnrollmentReport.id).where(
                EnrollmentReport.id == DiagnosticReport.id
            ).exists(),
        )
    )
    for report in reports:
        session.add(EnrollmentReport(
            id=report.id, student_id=report.student_id,
            html_content=report.report_html, created_at=report.created_at,
        ))


def _finish(engine):
    Base.metadata.create_all(engine)
    _migrate_plan_groups(engine)
    with engine.begin() as connection:
        for statement in TRIGGERS:
            connection.exec_driver_sql(statement)
    with Session(engine) as session, session.begin():
        _migrate_student_stages(session)
        _backfill_enrollment_reports(session)
        for revision in REVISIONS:
            if session.get(SchemaRevision, revision) is None:
                session.add(SchemaRevision(revision=revision))


def _registered(engine, revision):
    if not inspect(engine).has_table("schema_revisions"):
        return False
    with Session(engine) as session:
        return session.get(SchemaRevision, revision) is not None


def is_current(engine):
    return _registered(engine, CURRENT_REVISION) and _registered(engine, REVISION)


def initialize_schema(engine):
    if is_current(engine):
        if not _registered(engine, ALIGNMENT_MATERIALS_REVISION):
            Base.metadata.create_all(engine)
            if inspect(engine).has_table("exam_alignment_reports"):
                _add_columns(engine, "exam_alignment_reports", ALIGNMENT_COLUMNS)
            with Session(engine) as session, session.begin():
                session.add(SchemaRevision(revision=ALIGNMENT_MATERIALS_REVISION))
        if not _registered(engine, PLAN_GROUPS_REVISION):
            Base.metadata.create_all(engine)
            _migrate_plan_groups(engine)
            with Session(engine) as session, session.begin():
                session.add(SchemaRevision(revision=PLAN_GROUPS_REVISION))
        if not _registered(engine, STUDENT_LIFECYCLE_STAGES_REVISION):
            _migrate_student_lifecycle_stages(engine)
        if not _registered(engine, PARENT_MEETING_REPORTS_REVISION):
            Base.metadata.create_all(engine)
            if inspect(engine).has_table("parent_meeting_reports"):
                _add_columns(engine, "parent_meeting_reports", {"wechat_sync_draft": "LONGTEXT"})
            with Session(engine) as session, session.begin():
                session.add(SchemaRevision(revision=PARENT_MEETING_REPORTS_REVISION))
        if not _registered(engine, AI_COACH_REVISION):
            Base.metadata.create_all(engine)
            with Session(engine) as session, session.begin():
                session.add(SchemaRevision(revision=AI_COACH_REVISION))
        if not _registered(engine, PARENT_MEETING_DEDUP_REVISION):
            _migrate_parent_meeting_dedup(engine)
        return
    if inspect(engine).has_table("students"):
        raise RuntimeError(
            "检测到旧版或尚未迁移完成的数据库。请先备份并停止应用，"
            "然后执行 migrate-learning-database。"
        )
    if inspect(engine).has_table("student_ai_summaries"):
        _add_columns(engine, "student_ai_summaries", SUMMARY_COLUMNS)
    _finish(engine)


def _ddl(engine, statement):
    with engine.begin() as connection:
        connection.exec_driver_sql(statement)


def _extend_student_stage_check(engine):
    quote = engine.dialect.identifier_preparer.quote_identifier
    for check in inspect(engine).get_check_constraints("students"):
        expression = check["sqltext"] or ""
        if "status" not in expression or "planned" not in expression:
            continue
        if "studying" in expression and "completed" in expression:
            return
        name = check["name"]
        if not name:
            continue
        _ddl(
            engine,
            f"ALTER TABLE students DROP CHECK {quote(name)}, "
            "ADD CONSTRAINT student_stage CHECK "
            "(status IN ('consulting','assessed','planned','trial','enrolled','studying','completed','lost',"
            "'pending_assessment','active','archived','analyzed','renewing'))",
        )
        return


def _migrate_parent_meeting_dedup(engine):
    """Deduplicate parent_meeting_reports by (student_id, meeting_date) and extend sentiment check."""
    from student_learning_system.models.entities import ParentMeetingReport

    inspector = inspect(engine)
    if not inspector.has_table("parent_meeting_reports"):
        Base.metadata.create_all(engine)
        with Session(engine) as session, session.begin():
            if session.get(SchemaRevision, PARENT_MEETING_DEDUP_REVISION) is None:
                session.add(SchemaRevision(revision=PARENT_MEETING_DEDUP_REVISION))
        return

    with Session(engine) as session, session.begin():
        rows = list(
            session.scalars(
                select(ParentMeetingReport).order_by(
                    ParentMeetingReport.student_id.asc(),
                    ParentMeetingReport.meeting_date.asc(),
                    ParentMeetingReport.created_at.desc(),
                    ParentMeetingReport.id.desc(),
                )
            )
        )
        groups = defaultdict(list)
        for row in rows:
            groups[(row.student_id, row.meeting_date)].append(row)
        minutes_fields = (
            "parent_sentiment",
            "parent_feedback",
            "agreed_actions",
            "next_follow_up_date",
            "wechat_sync_text",
        )
        for group in groups.values():
            if len(group) <= 1:
                continue
            keeper = group[0]
            extras = group[1:]
            for field in minutes_fields:
                if getattr(keeper, field) in (None, ""):
                    for extra in extras:
                        value = getattr(extra, field)
                        if value not in (None, ""):
                            setattr(keeper, field, value)
                            break
            for extra in extras:
                session.delete(extra)
        if session.get(SchemaRevision, PARENT_MEETING_DEDUP_REVISION) is None:
            session.add(SchemaRevision(revision=PARENT_MEETING_DEDUP_REVISION))

    if engine.dialect.name == "mysql":
        quote = engine.dialect.identifier_preparer.quote_identifier
        inspector = inspect(engine)
        for check in inspector.get_check_constraints("parent_meeting_reports"):
            expression = check["sqltext"] or ""
            if "parent_sentiment" not in expression or "anxious" in expression:
                continue
            name = check["name"]
            if name:
                _ddl(
                    engine,
                    f"ALTER TABLE parent_meeting_reports DROP CHECK {quote(name)}, "
                    "ADD CONSTRAINT parent_meeting_sentiment_chk CHECK "
                    "(parent_sentiment IS NULL OR parent_sentiment IN ('positive', 'neutral', 'anxious', 'risk'))",
                )
                break
        existing_uniques = {
            tuple(item["column_names"])
            for item in inspector.get_unique_constraints("parent_meeting_reports")
        }
        existing_indexes = {
            item["name"] for item in inspector.get_indexes("parent_meeting_reports")
        }
        if ("student_id", "meeting_date") not in existing_uniques and "uq_parent_meeting_student_date" not in existing_indexes:
            _ddl(
                engine,
                "ALTER TABLE parent_meeting_reports "
                "ADD CONSTRAINT uq_parent_meeting_student_date UNIQUE (student_id, meeting_date)",
            )


def _migrate_student_lifecycle_stages(engine):
    _extend_student_stage_check(engine)
    with Session(engine) as session, session.begin():
        _migrate_student_stages(session)
        if session.get(SchemaRevision, STUDENT_LIFECYCLE_STAGES_REVISION) is None:
            session.add(SchemaRevision(revision=STUDENT_LIFECYCLE_STAGES_REVISION))


def _legacy_mapping(engine):
    mapping = registry()
    table = Table("students", MetaData(), autoload_with=engine)

    class LegacyStudent:
        pass

    mapping.map_imperatively(LegacyStudent, table)
    return mapping, LegacyStudent


def _canonical_number(student_id):
    if re.fullmatch(r"S[0-9]+", student_id):
        number = int(student_id[1:])
        if 0 < number < 9223372036854775807 and student_id == f"S{number:03d}":
            return number
    return None


def migrate_schema(engine):
    """Upgrade in place without changing any public id, FK or archived snapshot.

    Every DDL step checks the actual schema, allowing an interrupted upgrade to
    resume. Version registration is last. Only one migration process may run.
    """
    required_tables = {
        "teaching_plan_groups",
        "teaching_plans",
        "teaching_plan_items",
        "teaching_plan_adjustments",
        "teaching_plan_sources",
        "teaching_plan_summary_links",
        "exam_alignment_reports",
        "exam_alignment_uploads",
        "ai_coach_sessions",
        "ai_coach_cases",
    }
    if (
        is_current(engine)
        and _registered(engine, PLAN_GROUPS_REVISION)
        and _registered(engine, STUDENT_LIFECYCLE_STAGES_REVISION)
        and _registered(engine, PARENT_MEETING_REPORTS_REVISION)
        and _registered(engine, AI_COACH_REVISION)
        and _registered(engine, PARENT_MEETING_DEDUP_REVISION)
        and required_tables <= set(inspect(engine).get_table_names())
    ):
        _add_columns(engine, "parent_meeting_reports", {"wechat_sync_draft": "LONGTEXT"})
        return False
    inspector = inspect(engine)
    if not inspector.has_table("students"):
        initialize_schema(engine)
        return True
    if (
        is_current(engine)
        and _registered(engine, PLAN_GROUPS_REVISION)
        and _registered(engine, STUDENT_LIFECYCLE_STAGES_REVISION)
    ):
        Base.metadata.create_all(engine)
        if inspector.has_table("parent_meeting_reports"):
            _add_columns(engine, "parent_meeting_reports", {"wechat_sync_draft": "LONGTEXT"})
        with Session(engine) as session, session.begin():
            for rev in (PARENT_MEETING_REPORTS_REVISION, AI_COACH_REVISION):
                if session.get(SchemaRevision, rev) is None:
                    session.add(SchemaRevision(revision=rev))
        _migrate_parent_meeting_dedup(engine)
        return True
    if _registered(engine, PAPER_REPORTS_REVISION) and _registered(engine, REVISION):
        if inspect(engine).has_table("student_ai_summaries"):
            _add_columns(engine, "student_ai_summaries", SUMMARY_COLUMNS)
        Base.metadata.create_all(engine)
        if inspect(engine).has_table("parent_meeting_reports"):
            _add_columns(engine, "parent_meeting_reports", {"wechat_sync_draft": "LONGTEXT"})
        _migrate_plan_groups(engine)
        if inspect(engine).has_table("exam_alignment_reports"):
            _add_columns(engine, "exam_alignment_reports", ALIGNMENT_COLUMNS)
        with Session(engine) as session, session.begin():
            _backfill_enrollment_reports(session)
            for rev in (ALIGNMENT_REVISION, TEACHING_PLANS_REVISION, CURRENT_REVISION, ALIGNMENT_MATERIALS_REVISION, PLAN_GROUPS_REVISION, PARENT_MEETING_REPORTS_REVISION, AI_COACH_REVISION):
                if session.get(SchemaRevision, rev) is None:
                    session.add(SchemaRevision(revision=rev))
        _migrate_student_lifecycle_stages(engine)
        _migrate_parent_meeting_dedup(engine)
        return True
    if _registered(engine, REPORT_PDF_ASSETS_REVISION) and _registered(engine, REVISION):
        # Purely additive migration for installations already on the PDF schema.
        _add_columns(engine, "paper_analysis_reports", PAPER_COLUMNS)
        if inspect(engine).has_table("student_ai_summaries"):
            _add_columns(engine, "student_ai_summaries", SUMMARY_COLUMNS)
        Base.metadata.create_all(engine)
        _migrate_plan_groups(engine)
        if inspect(engine).has_table("exam_alignment_reports"):
            _add_columns(engine, "exam_alignment_reports", ALIGNMENT_COLUMNS)
        with Session(engine) as session, session.begin():
            _backfill_enrollment_reports(session)
            for rev in (PAPER_REPORTS_REVISION, ALIGNMENT_REVISION, TEACHING_PLANS_REVISION, CURRENT_REVISION, ALIGNMENT_MATERIALS_REVISION, PLAN_GROUPS_REVISION, PARENT_MEETING_REPORTS_REVISION, AI_COACH_REVISION):
                if session.get(SchemaRevision, rev) is None:
                    session.add(SchemaRevision(revision=rev))
        _migrate_student_lifecycle_stages(engine)
        _migrate_parent_meeting_dedup(engine)
        return True
    if not any(_registered(engine, rev) for rev in REVISIONS[:-1]):
        _upgrade_legacy(engine, inspector)
    _add_columns(
        engine,
        "student_packages",
        {
            "total_lessons": "DOUBLE",
            "used_lessons": "DOUBLE",
            "expires_on": "VARCHAR(40)",
            "external_system": "VARCHAR(64)",
            "external_id": "VARCHAR(128)",
            "last_synced_at": "VARCHAR(40)",
        },
    )
    _add_columns(
        engine,
        "consultations",
        {
            "advice_text": "LONGTEXT",
            "advice_scenario": "VARCHAR(40)",
            "advice_mode": "VARCHAR(40)",
            "advice_generated_at": "VARCHAR(40)",
            "enrollment_status": "VARCHAR(40)",
        },
    )
    # Keep old values valid for unresolved imports and upgrade the constraint atomically.
    for check in inspect(engine).get_check_constraints("students"):
        if "pending_assessment" in check["sqltext"] and "consulting" not in check["sqltext"]:
            name = engine.dialect.identifier_preparer.quote_identifier(check["name"])
            _ddl(
                engine,
                f"ALTER TABLE students DROP CHECK {name}, ADD CONSTRAINT student_stage CHECK "
                "(status IN ('consulting','assessed','planned','trial','enrolled','lost',"
                "'pending_assessment','active','archived','analyzed','renewing'))",
            )
    _extend_check(engine, "exam_calendar", "exam_type", "unit", "phase_b_exam_type")
    _extend_check(engine, "exam_submissions", "status", "not_taken", "phase_b_submission_status")
    for table, fields in (
        (
            "diagnostic_reports",
            {
                "report_json": "LONGTEXT",
                "pdf_path": "VARCHAR(512)",
                "preview_images": "LONGTEXT",
                "template_version": "VARCHAR(16)",
            },
        ),
        ("paper_analysis_reports", PAPER_COLUMNS),
    ):
        if inspect(engine).has_table(table):
            _add_columns(
                engine,
                table,
                fields
                | {
                    "status": "VARCHAR(20)",
                    "confirmed_at": "VARCHAR(40)",
                    "confirmed_by": "VARCHAR(64)",
                },
            )
    if inspect(engine).has_table("paper_analysis_reports"):
        columns = inspect(engine).get_columns("paper_analysis_reports")
        if any(col["name"] == "exam_id" and not col["nullable"] for col in columns):
            _ddl(
                engine, "ALTER TABLE paper_analysis_reports MODIFY COLUMN exam_id VARCHAR(128) NULL"
            )
    if inspect(engine).has_table("student_ai_summaries"):
        _add_columns(engine, "student_ai_summaries", SUMMARY_COLUMNS)
    if inspect(engine).has_table("exam_alignment_reports"):
        _add_columns(engine, "exam_alignment_reports", ALIGNMENT_COLUMNS)
    _finish(engine)
    return True


def _extend_check(engine, table, column, value, new_name):
    inspector = inspect(engine)
    if not inspector.has_table(table):
        return
    quote = engine.dialect.identifier_preparer.quote_identifier
    for check in inspector.get_check_constraints(table):
        expression = check["sqltext"]
        if re.search(rf"\b{column}\b\s*`?\s+in\s*\(", expression, re.IGNORECASE):
            if f"'{value}'" in expression:
                continue
            extended = re.sub(r"\)\s*\)*$", lambda match: f", '{value}'" + match[0], expression)
            _ddl(
                engine,
                f"ALTER TABLE {quote(table)} DROP CHECK {quote(check['name'])}, "
                f"ADD CONSTRAINT {quote(new_name)} CHECK ({extended})",
            )


def _add_columns(engine, table, columns):
    existing = {column["name"] for column in inspect(engine).get_columns(table)}
    for name, sql_type in columns.items():
        if name not in existing:
            _ddl(engine, f"ALTER TABLE {table} ADD COLUMN {name} {sql_type} NULL")


def _migrate_plan_groups(engine):
    table = "teaching_plans"
    _add_columns(engine, table, {"plan_group_id": "VARCHAR(32)", "change_token": "VARCHAR(32)"})
    if "current_group" not in {c["name"] for c in inspect(engine).get_columns(table)}:
        _ddl(
            engine,
            "ALTER TABLE teaching_plans ADD COLUMN current_group VARCHAR(32) "
            "GENERATED ALWAYS AS (CASE WHEN is_active THEN plan_group_id END)",
        )
    with Session(engine) as session, session.begin():
        chains = defaultdict(list)
        for row in session.scalars(
            select(TeachingPlan).where(TeachingPlan.plan_group_id.is_(None))
            .order_by(TeachingPlan.student_id, TeachingPlan.subject, TeachingPlan.version)
        ):
            chains[row.student_id, row.subject].append(row)
        for (student_id, _), rows in chains.items():
            first_adjustment = session.scalar(
                select(TeachingPlanAdjustment.adjusted_at)
                .where(TeachingPlanAdjustment.plan_id.in_([row.id for row in rows]))
                .order_by(TeachingPlanAdjustment.adjusted_at).limit(1)
            )
            group = TeachingPlanGroup(
                id=uuid4().hex, student_id=student_id,
                plan_status="active", created_at=first_adjustment or "",
            )
            session.add(group)
            session.flush()
            if not any(row.is_active for row in rows):
                rows[-1].is_active = True
            for row in rows:
                row.plan_group_id = group.id

    inspector = inspect(engine)
    indexes = inspector.get_indexes(table)
    names = {index["name"] for index in indexes}
    for name, expression in (
        ("teaching_plan_student_subject", "INDEX teaching_plan_student_subject (student_id, subject)"),
        ("teaching_plan_group_version", "UNIQUE INDEX teaching_plan_group_version (plan_group_id, version)"),
        ("teaching_plan_current_group", "UNIQUE INDEX teaching_plan_current_group (current_group)"),
    ):
        if name not in names:
            _ddl(engine, f"ALTER TABLE teaching_plans ADD {expression}")
    if any(c["name"] == "plan_group_id" and c["nullable"] for c in inspector.get_columns(table)):
        _ddl(engine, "ALTER TABLE teaching_plans MODIFY plan_group_id VARCHAR(32) NOT NULL")
    if not any(fk["constrained_columns"] == ["plan_group_id"] for fk in inspector.get_foreign_keys(table)):
        _ddl(
            engine, "ALTER TABLE teaching_plans ADD CONSTRAINT teaching_plan_group_fk "
            "FOREIGN KEY (plan_group_id) REFERENCES teaching_plan_groups(id)",
        )
    quote = engine.dialect.identifier_preparer.quote_identifier
    for index in indexes:
        if index.get("unique") and tuple(index["column_names"]) in {
            ("student_id", "subject", "version"), ("student_id", "active_subject"),
        }:
            _ddl(engine, f"ALTER TABLE teaching_plans DROP INDEX {quote(index['name'])}")
    if "active_subject" in {c["name"] for c in inspector.get_columns(table)}:
        _ddl(engine, "ALTER TABLE teaching_plans DROP COLUMN active_subject")


def _upgrade_legacy(engine, inspector):
    legacy_tables = set(Base.metadata.tables) - {
        "schema_revisions",
        "seed_state",
        "enrollment_phones",
        "diagnostic_reports",
        "enrollment_reports",
        "paper_analysis_reports",
        "student_ai_summaries",
        "renewal_reports",
        "renewal_records",
        "llm_call_logs",
        "paper_comparisons",
        "exam_alignment_reports",
        "exam_alignment_uploads",
        "teaching_plans",
        "teaching_plan_groups",
        "teaching_plan_items",
        "teaching_plan_adjustments",
        "teaching_plan_sources",
        "teaching_plan_summary_links",
        "parent_meeting_reports",
        "ai_coach_sessions",
        "ai_coach_cases",
    }
    missing = legacy_tables - set(inspector.get_table_names())
    if missing:
        raise RuntimeError(f"旧库缺少表，未执行迁移：{', '.join(sorted(missing))}")

    # Validate profile payloads before any DDL. Immutable baseline content is untouched.
    mapping, legacy = _legacy_mapping(engine)
    try:
        with Session(engine) as session:
            for row in session.scalars(select(legacy)):
                profile = json.loads(row.profile)
                if not isinstance(profile, dict):
                    raise ValueError(f"学生 {row.id} 的 profile 不是 JSON 对象")
    finally:
        mapping.dispose()

    columns = {column["name"] for column in inspect(engine).get_columns("students")}
    if "student_number" not in columns:
        _ddl(engine, "ALTER TABLE students ADD COLUMN student_number BIGINT NULL")
    if "phone_digest" not in columns:
        _ddl(engine, "ALTER TABLE students ADD COLUMN phone_digest VARCHAR(64) NULL")

    mapping, legacy = _legacy_mapping(engine)
    try:
        with Session(engine) as session, session.begin():
            rows = list(session.scalars(select(legacy)))
            reserved = {row.student_number for row in rows if row.student_number is not None}
            canonical = {_canonical_number(row.id) for row in rows} - {None}
            next_number = max(reserved | canonical, default=0) + 1
            for row in rows:
                if row.student_number is None:
                    number = _canonical_number(row.id)
                    if number is None or number in reserved:
                        number, next_number = next_number, next_number + 1
                    row.student_number = number
                    reserved.add(number)
                phone = normalized_phone(json.loads(row.profile).get("guardian_phone"))
                row.phone_digest = (
                    hashlib.sha256(phone.encode("utf8")).hexdigest() if phone else None
                )
    finally:
        mapping.dispose()

    indexes = {index["name"] for index in inspect(engine).get_indexes("students")}
    # Retain a unique public-id index before replacing the PK referenced by FKs.
    if "uq_students_public_id" not in indexes:
        _ddl(engine, "ALTER TABLE students ADD UNIQUE KEY uq_students_public_id (id)")
    if inspect(engine).get_pk_constraint("students")["constrained_columns"] != ["student_number"]:
        _ddl(
            engine,
            "ALTER TABLE students DROP PRIMARY KEY, "
            "MODIFY student_number BIGINT NOT NULL AUTO_INCREMENT, "
            "ADD PRIMARY KEY (student_number)",
        )
    if "ix_students_phone_digest" not in indexes:
        _ddl(engine, "CREATE INDEX ix_students_phone_digest ON students (phone_digest)")

    response = next(
        c for c in inspect(engine).get_columns("idempotency_keys") if c["name"] == "response"
    )
    if not response["nullable"]:
        _ddl(engine, "ALTER TABLE idempotency_keys MODIFY response LONGTEXT NULL")

    plan_columns = {c["name"] for c in inspect(engine).get_columns("learning_plans")}
    if "active_status" not in plan_columns:
        _ddl(
            engine,
            "ALTER TABLE learning_plans ADD COLUMN active_status VARCHAR(40) "
            "GENERATED ALWAYS AS (CASE WHEN status IN ('draft', 'confirmed') THEN status END) VIRTUAL",
        )
    # A named generated column replaces the equivalent old functional index.
    indexes = {index["name"]: index for index in inspect(engine).get_indexes("learning_plans")}
    current = indexes.get("one_current_plan")
    if current is None:
        _ddl(
            engine,
            "CREATE UNIQUE INDEX one_current_plan ON learning_plans (student_id, active_status)",
        )
    elif current["column_names"] != ["student_id", "active_status"]:
        _ddl(
            engine,
            "ALTER TABLE learning_plans DROP INDEX one_current_plan, "
            "ADD UNIQUE INDEX one_current_plan (student_id, active_status)",
        )
