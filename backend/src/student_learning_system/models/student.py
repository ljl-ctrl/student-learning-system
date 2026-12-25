"""SQLAlchemy ORM mappings for the domain."""

import hashlib
import json
import re

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base, normalized_phone


class Student(Base):
    __tablename__ = "students"
    student_number: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    profile: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    current_habits: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    habits_updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    phone_digest: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('consulting','assessed','planned','trial','enrolled','studying','completed','lost','pending_assessment','active','archived','analyzed','renewing')"
        ),
        Base.__table_args__,
    )

class StudentEvent(Base):
    __tablename__ = "student_events"
    source_id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    event: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("student_event_order", "student_id", "occurred_at"),
        Base.__table_args__,
    )

class StudentAISummary(Base):
    __tablename__ = "student_ai_summaries"
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    summary_text: Mapped[str] = mapped_column(LONG_TEXT)
    mode: Mapped[str] = mapped_column(String(32))
    generated_at: Mapped[str] = mapped_column(String(40))
    generated_by: Mapped[str] = mapped_column(String(100))
    source_record_count: Mapped[int] = mapped_column(Integer)
    source_latest_at: Mapped[str | None] = mapped_column(String(40))
    source_report_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    __table_args__ = (ForeignKeyConstraint(["student_id"], ["students.id"]), Base.__table_args__)

class EnrollmentPhone(Base):
    """One row per normalized phone, to serialize duplicate checks for that phone."""

    __tablename__ = "enrollment_phones"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)

class TeacherHandover(Base):
    __tablename__ = "teacher_handovers"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    from_teacher: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    to_teacher: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    reason: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    report_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_by: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("handovers_student", "student_id", "created_at"),
        Base.__table_args__,
    )

class StudentClosure(Base):
    __tablename__ = "student_closures"
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    final_outcome: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    reason: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    parent_feedback: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    referral_info: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    closed_at: Mapped[str] = mapped_column(String(40), nullable=False)
    closed_by: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    reopened_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reopened_by: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class ClosureHistory(Base):
    __tablename__ = "student_closure_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, nullable=False, autoincrement=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    record_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    digest: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    response: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)


@event.listens_for(Student, "before_insert")
@event.listens_for(Student, "before_update")
def synchronize_student_keys(mapper, connection, student):
    profile = json.loads(student.profile)
    phone = normalized_phone(profile.get("guardian_phone"))
    student.phone_digest = hashlib.sha256(phone.encode("utf8")).hexdigest() if phone else None
    if student.student_number is None and re.fullmatch(r"S[0-9]+", student.id):
        number = int(student.id[1:])
        if number > 0 and student.id == f"S{number:03d}":
            student.student_number = number
