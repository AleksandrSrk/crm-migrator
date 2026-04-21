from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.models.db.base import Base


class WidgetTask(Base):
    __tablename__ = "widget_tasks"

    id = Column(Integer, primary_key=True)

    amo_task_id = Column(BigInteger, nullable=False, unique=True, index=True)
    entity_type = Column(Text, nullable=True)  # "contacts" | "companies"
    entity_id = Column(BigInteger, nullable=True)

    title = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    status = Column(Integer, nullable=True)
    responsible_id = Column(BigInteger, nullable=True)
    complete_till = Column(BigInteger, nullable=True)  # unix timestamp in amo

    is_completed = Column(Boolean, nullable=False, default=False)
    is_deleted = Column(Boolean, nullable=False, default=False)

    raw = Column(JSONB, nullable=False, default=dict)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

