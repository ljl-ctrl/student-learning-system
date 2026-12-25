# ruff: noqa: F403, F405
"""ORM repository functions grouped by business domain."""

from student_learning_system.repositories import domain_store as domain

from ._repo_registry import register as _register
from .common_repo import *


def _student_row(session, student_id, *, lock=None):
    if lock is None:
        lock = session.info.get("write", False)
    return select_one(session, db.Student, db.Student.id == student_id, lock=lock)

def _profile(row, has_baseline, registration=None, has_package=False):
    profile = dict(json.loads(row.profile), status=row.status, has_baseline=bool(has_baseline))
    return with_stage(profile, registration, has_package, date.fromisoformat(DEMO_DAY))

def _stage_evidence():
    return (
        exists().where(db.BaselineSnapshot.student_id == db.Student.id),
        select(db.Consultation.enrollment_status)
        .where(db.Consultation.student_id == db.Student.id)
        .scalar_subquery(),
        exists().where(db.StudentPackage.student_id == db.Student.id),
    )

def roster_names(session, student_ids, campus, *, enrolled_only=False):
    statement = select(db.Student.profile).where(db.Student.id.in_(student_ids))
    if enrolled_only:
        statement = statement.where(db.Student.status.in_(ACTIVE))
    profiles = session.scalars(statement)
    return {
        profile["id"]: profile["name"]
        for profile in map(json.loads, profiles)
        if campus is None or profile["campus"] == campus
    }

def students(session):
    statement = select(db.Student, *_stage_evidence()).order_by(db.Student.id)
    return [_profile(*record) for record in session.execute(statement)]

def student(session, student_id):
    row = _student_row(session, student_id)
    if row is None:
        return None
    evidence = session.execute(
        select(*_stage_evidence()).select_from(db.Student).where(db.Student.id == student_id)
    ).one()
    return _profile(row, *evidence)

def update_student_profile(session, student_id, changes):
    row = _student_row(session, student_id)
    profile = json.loads(row.profile)
    if "next_followup_date" in changes and changes["next_followup_date"] != profile.get(
        "next_followup_date"
    ):
        profile.pop("auto_followup_date", None)
    row.profile = encode(profile | changes)
    session.flush()

def move_student(session, profile, target, actor, *, owner=None):
    """The caller holds the student lock from require_student in this transaction."""
    row = _student_row(session, profile["id"], lock=True)
    stored = json.loads(row.profile)
    stamp = now()
    if profile["stage"] != target:
        stored.pop("stage", None)
        stored.update(transition(profile, target, stamp))
        row.status = target
        legacy = session.get(db.Consultation, row.id)
        if legacy and legacy.enrollment_status is not None:
            legacy.enrollment_status = None
    stored.setdefault("stage_history", []).append(
        dict(
            at=stamp,
            actor=actor,
            previous=profile["stage"],
            target=target,
            previous_owner=profile["owner"],
            owner=owner or profile["owner"],
            previous_followup=profile.get("next_followup_date"),
        )
    )
    if owner:
        stored["owner"] = owner
    row.profile = encode(stored)
    session.flush()

def lock_entry_snapshot(session, profile, actor):
    """Keep the first archived snapshot, or capture available evidence at signing."""
    from student_learning_system.services.assessment_service import StudentProfile, _fallback

    sid = profile["id"]
    if baseline(session, sid):
        return
    report = session.scalar(
        select(db.DiagnosticReport)
        .where(db.DiagnosticReport.student_id == sid)
        .order_by(db.DiagnosticReport.created_at, db.DiagnosticReport.id)
        .limit(1)
    )
    draft = assessment(session, sid, "draft")
    data = merge_dimensions(draft, {})
    if report:
        report.is_baseline = 1
        data = merge_dimensions(data, json.loads(report.input_snapshot)["assessment"])
    snapshot = dict(
        student=StudentProfile(
            **{key: profile[key] for key in StudentProfile.model_fields if key in profile}
        ).model_dump(mode="json"),
        assessment=data,
        reports=_fallback(profile, data).model_dump(mode="json"),
        frozen_at=now(),
        frozen_by=actor,
    )
    snapshot["snapshot_hash"] = digest(snapshot)
    add(session, db.BaselineSnapshot, student_id=sid, snapshot=encode(snapshot))

def recent_records(session, student_ids):
    event = db.StudentEvent
    ranked = (
        select(
            event.student_id,
            event.event,
            event.occurred_at,
            func.row_number()
            .over(
                partition_by=event.student_id,
                order_by=(event.occurred_at.desc(), event.source_id.desc()),
            )
            .label("position"),
        )
        .where(event.student_id.in_(student_ids))
        .subquery()
    )
    return {
        sid: (stamp, json.loads(content)["text"][:45])
        for sid, content, stamp in session.execute(
            select(ranked.c.student_id, ranked.c.event, ranked.c.occurred_at).where(
                ranked.c.position == 1
            )
        )
    }

def phone_digest(phone):
    normalized = normalize_phone(phone)
    return hashlib.sha256(normalized.encode("utf8")).hexdigest() if normalized else None

def lock_enrollment_phone(session, phone):
    key = phone_digest(phone)
    if key:
        lock_or_create(session, db.EnrollmentPhone, key)

def duplicates(session, name="", phone="", *, campus=None):
    name, phone = name.strip().casefold(), normalize_phone(phone)
    statement = select(db.Student, *_stage_evidence())
    # Enrollment uses an indexed phone lookup, not a scan of all student profiles.
    if phone and not name:
        statement = statement.where(db.Student.phone_digest == phone_digest(phone))
    elif not name and not phone:
        return []
    matches = []
    for record in session.execute(statement.order_by(db.Student.id)):
        profile = _profile(*record)
        if campus is not None and profile["campus"] != campus:
            continue
        existing_name = profile["name"].casefold()
        if phone and phone == normalize_phone(profile.get("guardian_phone")):
            match_type = "exact"
        elif name == existing_name or (
            len(name) >= 2
            and name not in {"演示", "学生", "学员", "小小"}
            and name in existing_name
        ):
            match_type = "possible"
        else:
            continue
        matches.append(dict(profile, match_type=match_type))
    return matches

def enroll(session, fields):
    # The temporary unique id is never committed or exposed to callers. flush()
    # obtains MySQL's AUTO_INCREMENT key; the final public id is stored atomically.
    row = add(
        session,
        db.Student,
        id="pending-" + uuid4().hex,
        profile=encode(fields),
        status="consulting",
    )
    row.id = f"S{row.student_number:03d}"
    timestamp = now()
    row.profile = encode(dict(fields, id=row.id, created_at=timestamp, stage_at=timestamp))
    session.flush()
    return _profile(row, False)

def habits(session, student_id):
    data = _student_row(session, student_id, lock=False).current_habits
    return json.loads(data) if data is not None else {}

def habits_updated_at(session, student_id):
    return session.scalar(select(db.Student.habits_updated_at).where(db.Student.id == student_id))

def put_habits(session, student_id, data, timestamp):
    row = _student_row(session, student_id, lock=True)
    row.current_habits, row.habits_updated_at = encode(data), timestamp

def source_stats(session, student_id, watermark=None):
    """Count physical rows (including timeline mirrors) and their source timestamps."""
    timestamps = union_all(
        *(
            select(timestamp.label("source_at")).where(
                table.student_id == student_id,
                *([db.PaperAnalysisReport.exam_id.is_not(None)] if table is db.PaperAnalysisReport else []),
            )
            for table, timestamp in (
                (db.StudentEvent, db.StudentEvent.occurred_at),
                (db.DiagnosticReport, db.DiagnosticReport.created_at),
                (db.PaperAnalysisReport, db.PaperAnalysisReport.created_at),
                (db.Meeting, db.Meeting.created_at),
            )
        )
    ).subquery()
    column = timestamps.c.source_at
    newer = func.count() if watermark is None else func.count(case((column > watermark, 1)))
    return session.execute(select(func.count(), func.max(column), newer)).one()

def summary(session, student_id):
    return as_dict(session.get(db.StudentAISummary, student_id))

def delete_summary(session, student_id):
    row = session.get(db.StudentAISummary, student_id)
    if row is not None:
        session.delete(row)

def save_summary(session, student_id, *, source_report_id=None, source_kind=None, **fields):
    fields.update(source_report_id=source_report_id, source_kind=source_kind)
    row = lock_or_create(session, db.StudentAISummary, student_id, **fields)
    if fields["generated_at"] >= row.generated_at:
        for key, value in fields.items():
            setattr(row, key, value)
    return as_dict(row)

def sync_diagnostic_summary(
    session, student_id, report_id, report_json, *, created_at, actor, mode
):
    """Use the diagnosis creation time to prevent stale confirmations replacing newer summaries."""
    if not isinstance(report_json, dict):
        return None
    from student_learning_system.services import profile_phase_c_service as phase_c

    existing = summary(session, student_id)
    if existing and existing["generated_at"] >= created_at:
        return existing
    structured = phase_c.parse_summary(domain.encode(report_json.get("overview_summary")))
    if not structured:
        evidence = phase_c.report_evidence({"report_json": report_json})
        if not evidence:
            return None
        structured = phase_c.fallback_summary({"最新入学测评报告": evidence})
    text = structured.model_copy(update={"source_label": "基于入学测评报告生成"}).model_dump_json()
    count, latest, _ = source_stats(session, student_id)
    return save_summary(
        session,
        student_id,
        summary_text=text,
        mode=mode,
        generated_at=created_at,
        generated_by=actor,
        source_record_count=count,
        source_latest_at=latest,
        source_report_id=report_id,
        source_kind="diagnosis",
    )

__repo_exports__ = ['_student_row', '_profile', '_stage_evidence', 'roster_names', 'students', 'student', 'update_student_profile', 'move_student', 'lock_entry_snapshot', 'recent_records', 'phone_digest', 'lock_enrollment_phone', 'duplicates', 'enroll', 'habits', 'habits_updated_at', 'put_habits', 'source_stats', 'summary', 'delete_summary', 'save_summary', 'sync_diagnostic_summary']
_register(globals(), __repo_exports__)
