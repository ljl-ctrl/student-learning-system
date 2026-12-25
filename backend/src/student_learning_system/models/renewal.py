"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    CheckConstraint,
    Double,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base


class StudentPackage(Base):
    __tablename__ = "student_packages"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    subjects_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    total_lessons: Mapped[float | None] = mapped_column(Double)
    used_lessons: Mapped[float | None] = mapped_column(Double)
    expires_on: Mapped[str | None] = mapped_column(String(40))
    external_system: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(128))
    last_synced_at: Mapped[str | None] = mapped_column(String(40))
    remaining_lessons: Mapped[float] = mapped_column(Double, nullable=False)
    weekly_rate: Mapped[float] = mapped_column(Double, nullable=False)
    unit: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    as_of: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    source: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    goal_reached: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (
        CheckConstraint("weekly_rate > 0"),
        CheckConstraint("goal_reached IN (0, 1)"),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class LessonAttendance(Base):
    __tablename__ = "lesson_attendance"
    lesson_id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    occurred_on: Mapped[str] = mapped_column(String(40), nullable=False)
    attendance: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint("attendance IN ('present', 'absent')"),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class RenewalReport(Base):
    __tablename__ = "renewal_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    created_by: Mapped[str] = mapped_column(String(100))
    mode: Mapped[str] = mapped_column(String(32))
    summary_excerpt: Mapped[str] = mapped_column(Text)
    sections_json: Mapped[str] = mapped_column(LONG_TEXT)
    report_markdown: Mapped[str] = mapped_column(LONG_TEXT)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("renewal_report_order", "student_id", "created_at", "id"),
        Base.__table_args__,
    )

class RenewalRecord(Base):
    __tablename__ = "renewal_records"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64))
    record_date: Mapped[str] = mapped_column(String(20))
    stage: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(LONG_TEXT)
    outcome: Mapped[str] = mapped_column(String(100))
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("renewal_record_order", "student_id", "record_date", "created_at", "id"),
        Base.__table_args__,
    )
