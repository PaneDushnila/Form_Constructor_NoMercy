from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base, new_uuid, utc_now

if TYPE_CHECKING:
    from .forms import Form


class Author(Base):
    """Owner of forms, either an anonymous browser identity or an account."""

    __tablename__ = "authors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    # Kept for backwards compatibility with the original anonymous-browser session.
    session_token_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    session_expires_at: Mapped[str] = mapped_column(String(27), nullable=False)
    session_revoked_at: Mapped[str | None] = mapped_column(String(27), nullable=True)
    username: Mapped[str | None] = mapped_column(String(32), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[str] = mapped_column(String(27), nullable=False, default=utc_now)

    forms: Mapped[list[Form]] = relationship(back_populates="owner")
    sessions: Mapped[list[AuthorSession]] = relationship(
        back_populates="author",
        cascade="all, delete-orphan",
    )


class AuthorSession(Base):
    """Revocable server-side session for a registered author account."""

    __tablename__ = "author_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    author_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("authors.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[str] = mapped_column(String(27), nullable=False, default=utc_now)
    expires_at: Mapped[str] = mapped_column(String(27), nullable=False)
    revoked_at: Mapped[str | None] = mapped_column(String(27), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    author: Mapped[Author] = relationship(back_populates="sessions")


Index("uq_authors_username", Author.username, unique=True)
Index(
    "ix_author_sessions_author_created",
    AuthorSession.author_id,
    AuthorSession.created_at,
)
Index("ix_author_sessions_expires", AuthorSession.expires_at)
