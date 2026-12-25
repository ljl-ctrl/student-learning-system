"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base


class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    data: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'archived')"),
        UniqueConstraint("student_id", "status"),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class BaselineSnapshot(Base):
    __tablename__ = "baseline_snapshots"
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    snapshot: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class DiagnosticReport(Base):
    __tablename__ = "diagnostic_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    subject_labels: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    summary_excerpt: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    personality_color: Mapped[str | None] = mapped_column(String(16))
    radar_scores: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    report_html: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    input_snapshot: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    is_baseline: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str | None] = mapped_column(String(20), default="draft")
    report_json: Mapped[str | None] = mapped_column(LONG_TEXT)
    pdf_path: Mapped[str | None] = mapped_column(String(512))
    preview_images: Mapped[str | None] = mapped_column(LONG_TEXT)
    template_version: Mapped[str | None] = mapped_column(String(16))
    confirmed_at: Mapped[str | None] = mapped_column(String(40))
    confirmed_by: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("diagnostic_report_order", "student_id", "created_at", "id"),
        Base.__table_args__,
    )

class EnrollmentReport(Base):
    __tablename__ = "enrollment_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    html_content: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["id"], ["diagnostic_reports.id"], ondelete="CASCADE"),
        Base.__table_args__,
    )

class Consultation(Base):
    __tablename__ = "consultations"
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    course_recommendations_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    open_questions_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    notes: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    advice_text: Mapped[str | None] = mapped_column(LONG_TEXT)
    advice_scenario: Mapped[str | None] = mapped_column(String(40))
    advice_mode: Mapped[str | None] = mapped_column(String(40))
    advice_generated_at: Mapped[str | None] = mapped_column(String(40))
    enrollment_status: Mapped[str | None] = mapped_column(String(40))
    updated_by: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )
