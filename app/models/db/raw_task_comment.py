from sqlalchemy import Column, Integer
from sqlalchemy.dialects.postgresql import JSONB

from app.models.db.base import Base


class RawTaskComment(Base):
    __tablename__ = "raw_task_comments"

    id = Column(Integer, primary_key=True)
    task_id = Column(Integer)
    data = Column(JSONB)