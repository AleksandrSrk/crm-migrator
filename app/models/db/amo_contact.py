from __future__ import annotations

from sqlalchemy import BigInteger, Column, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.models.db.base import Base


class AmoContact(Base):
    __tablename__ = "amo_contacts"

    amo_id = Column(BigInteger, primary_key=True, autoincrement=False)

    name = Column(Text, nullable=True)
    phones = Column(JSONB, nullable=False, default=list)  # list[str]
    emails = Column(JSONB, nullable=False, default=list)  # list[str]
    messengers = Column(JSONB, nullable=False, default=list)  # list[str]
    address = Column(Text, nullable=True)
    position = Column(Text, nullable=True)

    raw = Column(JSONB, nullable=False, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

