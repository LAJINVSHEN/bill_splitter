"""Splitwise: a user's one-time connection, who their people are on Splitwise, and the short-lived
OAuth states. The token is stored encrypted and never leaves the server."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SplitwiseConnection(Base):
    __tablename__ = "splitwise_connections"

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    sw_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sw_name: Mapped[str] = mapped_column(Text, nullable=False)
    sw_email: Mapped[str | None] = mapped_column(Text)
    token_enc: Mapped[str] = mapped_column(Text, nullable=False)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # Splitwise refused the token (401): the user has to connect again; nothing else changes.
    needs_reconnect_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SplitwisePerson(Base):
    """One of the owner's people ↔ a Splitwise user, remembered so later bills need no matching."""

    __tablename__ = "splitwise_people"

    person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    sw_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sw_name: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(),
                                                 onupdate=func.now())

    __table_args__ = (Index("ix_splitwise_people_owner_id", "owner_id"),)


class SplitwiseOAuthState(Base):
    """A single-use ``state`` for one connect attempt (10 minutes)."""

    __tablename__ = "splitwise_oauth_states"

    nonce: Mapped[str] = mapped_column(Text, primary_key=True)
    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    next: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
