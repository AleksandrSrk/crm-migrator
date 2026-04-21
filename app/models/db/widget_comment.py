from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.sql import func

from app.models.db.base import Base


class WidgetComment(Base):
    __tablename__ = "widget_comments"

    id = Column(Integer, primary_key=True)

    task_id = Column(Integer, ForeignKey("widget_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(BigInteger, nullable=True)

    text = Column(Text, nullable=False)

    is_deleted = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

