from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.models.db.base import Base


class AmoTask(Base):
    __tablename__ = "amo_tasks"

    amo_id = Column(BigInteger, primary_key=True, autoincrement=False)

    text = Column(Text, nullable=True)
    complete_till = Column(BigInteger, nullable=True)
    responsible_id = Column(BigInteger, nullable=True)

    entity_type = Column(Text, nullable=True)  # contacts|companies|leads|customers (amo returns plural)
    entity_id = Column(BigInteger, nullable=True)

    is_completed = Column(Boolean, nullable=True)
    raw = Column(JSONB, nullable=False, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

