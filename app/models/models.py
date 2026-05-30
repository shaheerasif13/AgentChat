from __future__ import annotations
import enum
from datetime import datetime
from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ChatRole(str, enum.Enum):
    user = "user"
    agent = "agent"
    system = "system"


class CriteriaVersionSource(str, enum.Enum):
    initial = "initial"
    agent_edit = "agent_edit"
    manual_revert = "manual_revert"


def _pk() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


def _created_at() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = _pk()
    org_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    created_at: Mapped[datetime] = _created_at()


class SearchConfiguration(Base):
    __tablename__ = "search_configurations"

    id: Mapped[int] = _pk()
    org_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    created_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = _created_at()


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = _pk()
    sc_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("search_configurations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[ChatRole] = mapped_column(
        Enum(ChatRole, name="chat_role", native_enum=True), nullable=False
    )
    content: Mapped[str] = mapped_column(String, nullable=False)
    meta: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("ix_chat_messages_sc_id_id", "sc_id", "id"),)


class Criteria(Base):
    __tablename__ = "criterias"

    id: Mapped[int] = _pk()
    sc_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("search_configurations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class CriteriaVersion(Base):
    __tablename__ = "criteria_versions"

    id: Mapped[int] = _pk()
    criteria_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("criterias.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    diff: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    editor_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[CriteriaVersionSource] = mapped_column(
        Enum(CriteriaVersionSource, name="criteria_version_source", native_enum=True),
        nullable=False,
    )
    caused_by_message_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        # Invariant 3: dense, monotonic, no duplicates per criteria
        UniqueConstraint(
            "criteria_id", "version", name="uq_criteria_versions_criteria_version"
        ),
        Index("ix_criteria_versions_criteria_id_version", "criteria_id", "version"),
    )
