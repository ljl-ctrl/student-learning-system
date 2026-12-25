"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import Base


class LLMCallLog(Base):
    __tablename__ = "llm_call_logs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    agent_name: Mapped[str] = mapped_column(String(64))
    tier: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    base_url_host: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32))
    mode: Mapped[str] = mapped_column(String(32))
    latency_ms: Mapped[int] = mapped_column(Integer)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    tokens_estimated: Mapped[int] = mapped_column(Integer, default=0)
    error_type: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (
        Index("llm_call_created_at", "created_at"),
        Index("llm_call_agent_status", "agent_name", "status"),
        Base.__table_args__,
    )

class SchemaRevision(Base):
    __tablename__ = "schema_revisions"
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)

class SeedState(Base):
    __tablename__ = "seed_state"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
