from sqlalchemy import Column, Integer
from sqlalchemy.dialects.postgresql import JSONB

from app.models.db.base import Base


class RawTimelineComment(Base):
    __tablename__ = "raw_timeline_comments"

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer)
    data = Column(JSONB)