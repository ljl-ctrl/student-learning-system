"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    JSON,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import Base
from student_learning_system.schemas.feedback import (  # noqa: F401
    ArchivedEvidence,
    ArchivedPoint,
    FeedbackDraft,
    InternalEvidence,
    Model,
    ParseInput,
    ParseResponse,
    RawNote,
)


class Feedback(Base):
    __tablename__ = "demo_feedback"
    sid: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    idem: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)